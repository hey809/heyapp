"""Group size cap (docs/PROTOCOL.md §2: "one AEAD per device is fine (group cap: 50 members)").

The protocol promises a cap of 50 and the server never enforced one. Without it, nothing fails when the group is
built — it fails later and far worse: every message to a big group carries one envelope per device of every
member, and the 501st envelope is a 422 from schema validation with a list where the app expects a sentence. So
the group quietly becomes impossible to write to. A cap the spec promises, refused up front with a clear sentence,
is better than that.

Most tests lower the cap through the module constant (signing in 51 people would make each test seconds long);
`test_the_cap_is_the_one_the_protocol_promises` pins the real value to the spec.
"""

import pytest
from test_privacy_61 import _connect, _me_id
from test_two_phones import sign_in

from app.routers import groups as groups_mod


@pytest.fixture
def cap3(monkeypatch):
    monkeypatch.setattr(groups_mod, "GROUP_MAX_MEMBERS", 3)
    return 3


def _people(client, prefix: str, n: int):
    return [sign_in(client, f"+9164{prefix}{i:05d}", f"Cap Person{prefix}{i}", f"cap{prefix}{i}x80") for i in range(n)]


def _detail_is_a_sentence(r):
    d = r.json().get("detail")
    assert isinstance(d, str) and d.strip(), f"the app needs a sentence to show, got: {r.text}"
    return d


def test_the_cap_is_the_one_the_protocol_promises():
    assert groups_mod.GROUP_MAX_MEMBERS == 50


def test_creating_a_group_over_the_cap_is_refused_with_a_sentence(client, cap3):
    owner, *others = _people(client, "01", 4)
    for o in others:
        _connect(client, owner, o)
    ids = [_me_id(client, o) for o in others]  # owner + 3 = 4 > 3
    r = client.post("/api/groups", json={"name": "Too many", "members": ids}, headers=owner)
    assert r.status_code == 400, r.text
    assert "3" in _detail_is_a_sentence(r)
    names = [g["name"] for g in client.get("/api/groups", headers=owner).json()]
    assert "Too many" not in names, "a refused group must not be half-created"


def test_creating_a_group_exactly_at_the_cap_works(client, cap3):
    owner, *others = _people(client, "02", 3)
    for o in others:
        _connect(client, owner, o)
    r = client.post("/api/groups", json={"name": "Just right", "members": [_me_id(client, o) for o in others]}, headers=owner)
    assert r.status_code == 201, r.text
    assert len(client.get(f"/api/groups/{r.json()['id']}/members", headers=owner).json()) == 3


def test_adding_past_the_cap_is_refused_and_adds_nobody(client, cap3):
    owner, a, b, c = _people(client, "03", 4)
    for o in (a, b, c):
        _connect(client, owner, o)
    g = client.post("/api/groups", json={"name": "Grows", "members": [_me_id(client, a)]}, headers=owner).json()
    r = client.post(f"/api/groups/{g['id']}/members", json={"members": [_me_id(client, b), _me_id(client, c)]}, headers=owner)
    assert r.status_code == 400, r.text
    _detail_is_a_sentence(r)
    assert len(client.get(f"/api/groups/{g['id']}/members", headers=owner).json()) == 2, \
        "a refused add must be all-or-nothing, not fill the group to the brim and drop the rest"


def test_joining_a_full_group_in_a_community_is_refused(client, cap3, monkeypatch):
    owner, a, b, late = _people(client, "04", 4)
    for o in (a, b, late):
        _connect(client, owner, o)
    comm = client.post("/api/groups", json={"name": "Comm", "kind": "community",
                                            "members": [_me_id(client, a), _me_id(client, b)]}, headers=owner).json()
    grp = client.post("/api/groups", json={"name": "Inside", "parent_id": comm["id"],
                                           "members": [_me_id(client, a), _me_id(client, b)]}, headers=owner).json()
    assert len(client.get(f"/api/groups/{grp['id']}/members", headers=owner).json()) == 3
    # `late` joins the community by being added (the community is now full too), so give it room first
    monkeypatch.setattr(groups_mod, "GROUP_MAX_MEMBERS", 4)
    assert client.post(f"/api/groups/{comm['id']}/members", json={"members": [_me_id(client, late)]}, headers=owner).status_code == 200
    monkeypatch.setattr(groups_mod, "GROUP_MAX_MEMBERS", 3)
    r = client.post(f"/api/groups/{grp['id']}/join", headers=late)
    assert r.status_code == 400, r.text
    _detail_is_a_sentence(r)


def test_two_admins_adding_at_once_cannot_overshoot_the_cap(client, cap3):
    """The check and the insert are separate statements, so two adds that each fit alone could both pass the check
    and together overshoot. The group row is locked for the count on PostgreSQL; SQLite serialises writers."""
    import asyncio

    import httpx

    from app.main import app

    owner, a, b, c = _people(client, "05", 4)
    for o in (a, b, c):
        _connect(client, owner, o)
    g = client.post("/api/groups", json={"name": "Race", "members": [_me_id(client, a)]}, headers=owner).json()
    url = f"/api/groups/{g['id']}/members"
    b_id, c_id = _me_id(client, b), _me_id(client, c)  # outside the loop: these are blocking calls

    async def both():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            return await asyncio.gather(
                ac.post(url, json={"members": [b_id]}, headers=owner),
                ac.post(url, json={"members": [c_id]}, headers=owner),
                return_exceptions=True,
            )

    results = client.portal.call(both)
    for r in results:
        assert not isinstance(r, BaseException), repr(r)
        assert r.status_code in (200, 400), r.text
    assert len(client.get(f"/api/groups/{g['id']}/members", headers=owner).json()) == 3, "two concurrent adds overshot the cap"
