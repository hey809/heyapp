"""Night 5 (24 Dec 2026), B9: the server-side group rules, attacked as a stranger, a member, an admin and an ex-member.

Each test is one attempt with the answer the server must give. The ones marked with a finding id (N5-B9-x) failed
against the tree as it was at the start of the night, for the reason in their docstring, and pass since the fix next
to them in app/routers/groups.py. The others passed from the start: they pin rules that were already right, so the
next change to groups.py cannot quietly drop one.

Phone numbers +9190059xxxxx and the "Qb9 ..." names are used only here, so people search in other tests never
finds them. What the server cannot enforce (it can still ADD a member of its own: membership is not signed) is an
open design item: docs/SECURITY-AUDIT.md, Night 5, "Still open"."""

from datetime import timedelta

import pytest

from e2ee_helpers import dummy_envelope, envelopes_from_bundles, group_send, link_web, my_device_id, register_phone, token_of
from test_two_phones import JPG, sign_in

_n = iter(range(100, 100000))


def _phone() -> str:
    return f"+9190059{next(_n):05d}"


def _person(client, name: str) -> tuple[dict, str]:
    h = sign_in(client, _phone(), f"Qb9 {name}", f"qb9_{name.lower()}_{next(_n)}")
    return h, client.get("/api/me", headers=h).json()["id"]


def _connect(client, a, a_id, b, b_id):
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201
    rid = [r for r in client.get("/api/requests", headers=b).json()["incoming"] if r["person"]["id"] == a_id][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


def _group(client, members: int = 2, name: str = "Qb9 G"):
    """An admin (the creator) and `members` ordinary members, all connected to the admin. Returns
    (admin headers, admin id, [(headers, id), ...], group)."""
    adm, adm_id = _person(client, "Admin")
    people = []
    for i in range(members):
        h, uid = _person(client, f"Member{i}")
        _connect(client, adm, adm_id, h, uid)
        people.append((h, uid))
    g = client.post("/api/groups", json={"name": name, "members": [uid for _, uid in people]}, headers=adm)
    assert g.status_code == 201, g.text
    return adm, adm_id, people, g.json()


def _upload(client, h, gid: str) -> str:
    r = client.post(f"/api/groups/{gid}/attachments?kind=file", files={"file": ("blob", b"sealed-bytes", "application/octet-stream")}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _events(ws) -> list[dict]:
    """Everything the server has queued for this socket so far: a ping is answered in order, so every frame that
    arrives before its pong was sent before it."""
    ws.send_json({"type": "ping"})
    out = []
    while True:
        ev = ws.receive_json()
        if ev.get("type") == "pong":
            return out
        out.append(ev)


def _run(client, coro_fn):
    return client.portal.call(coro_fn)


# ---- a stranger: someone signed in who is in neither the group nor its community ----------------------------------

def test_a_stranger_gets_nothing_from_a_group(client):
    """Every group route that takes an id, called by an account outside the group: all answer as if the group did not
    exist (404), so a guessed or leaked group id is worth nothing, and nothing is written."""
    adm, adm_id, [(mem, mem_id), _], g = _group(client)
    stranger, stranger_id = _person(client, "Stranger")
    gid = g["id"]
    sent = group_send(client, mem, gid).json()
    att = _upload(client, mem, gid)
    assert client.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=adm).status_code == 200

    dev = my_device_id(client, stranger)
    tries = {
        "group": client.get(f"/api/groups/{gid}", headers=stranger),
        "members": client.get(f"/api/groups/{gid}/members", headers=stranger),
        "keys": client.get(f"/api/groups/{gid}/keys", headers=stranger),
        "messages": client.get(f"/api/groups/{gid}/messages", headers=stranger),
        "send": client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": [dummy_envelope(dev, dev)]}, headers=stranger),
        "upload": client.post(f"/api/groups/{gid}/attachments", files={"file": ("blob", b"x", "application/octet-stream")}, headers=stranger),
        "download": client.get(f"/api/groups/{gid}/attachments/{att}", headers=stranger),
        "photo": client.get(f"/api/groups/{gid}/avatar", headers=stranger),
        "set photo": client.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=stranger),
        "rename": client.patch(f"/api/groups/{gid}", json={"name": "Owned"}, headers=stranger),
        "join": client.post(f"/api/groups/{gid}/join", headers=stranger),
        "leave": client.post(f"/api/groups/{gid}/leave", headers=stranger),
        "add": client.post(f"/api/groups/{gid}/members", json={"members": [stranger_id]}, headers=stranger),
        "remove": client.post(f"/api/groups/{gid}/members/{mem_id}/remove", headers=stranger),
        "promote": client.post(f"/api/groups/{gid}/members/{stranger_id}/admin", headers=stranger),
        "dismiss": client.delete(f"/api/groups/{gid}/members/{adm_id}/admin", headers=stranger),
        "read": client.post(f"/api/groups/{gid}/read?up_to={sent['id']}", headers=stranger),
        "delete": client.delete(f"/api/groups/{gid}/messages/{sent['id']}", headers=stranger),
        "pin": client.post(f"/api/groups/{gid}/messages/{sent['id']}/pin", headers=stranger),
        "unpin": client.delete(f"/api/groups/{gid}/messages/{sent['id']}/pin", headers=stranger),
        "send now": client.post(f"/api/groups/{gid}/messages/{sent['id']}/send-now", headers=stranger),
        "room": client.get(f"/api/groups/{gid}/world", headers=stranger),
    }
    wrong = {k: (r.status_code, r.text[:80]) for k, r in tries.items() if r.status_code != 404}
    assert not wrong, f"a stranger got an answer other than 404: {wrong}"
    # ... and nothing changed
    after = client.get(f"/api/groups/{gid}", headers=adm).json()
    assert after["name"] == g["name"] and after["member_count"] == 3 and after["pinned_message_id"] is None
    assert [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=adm).json() if m["kind"] != "system"] == [sent["id"]]
    assert gid not in [x["id"] for x in client.get("/api/groups", headers=stranger).json()]


def test_a_stranger_cannot_fetch_a_members_keys(client):
    """Key bundles are for connections, pending requests and fellow group members (PROTOCOL.md 5.1): knowing a
    member's user id is not enough."""
    _, _, [(_, mem_id), _], _ = _group(client)
    stranger, _ = _person(client, "Keyless")
    assert client.get(f"/api/keys/{mem_id}", headers=stranger).status_code == 403


# ---- an ordinary member ---------------------------------------------------------------------------------------

def test_a_member_cannot_do_what_only_admins_may(client):
    adm, adm_id, [(mem, mem_id), (other, other_id)], g = _group(client)
    outsider, outsider_id = _person(client, "Friend")
    _connect(client, mem, mem_id, outsider, outsider_id)  # the member's own connection: still not theirs to add
    gid = g["id"]
    theirs = group_send(client, other, gid).json()
    tries = {
        "add": (client.post(f"/api/groups/{gid}/members", json={"members": [outsider_id]}, headers=mem), 403),
        "remove": (client.post(f"/api/groups/{gid}/members/{other_id}/remove", headers=mem), 403),
        "promote self": (client.post(f"/api/groups/{gid}/members/{mem_id}/admin", headers=mem), 403),
        "promote other": (client.post(f"/api/groups/{gid}/members/{other_id}/admin", headers=mem), 403),
        "dismiss": (client.delete(f"/api/groups/{gid}/members/{adm_id}/admin", headers=mem), 403),
        "rename": (client.patch(f"/api/groups/{gid}", json={"name": "Mine now"}, headers=mem), 403),
        "timer": (client.patch(f"/api/groups/{gid}", json={"disappearing_seconds": 300}, headers=mem), 403),
        "photo": (client.post(f"/api/groups/{gid}/avatar", files={"file": ("g.jpg", JPG, "image/jpeg")}, headers=mem), 403),
        "delete another's message": (client.delete(f"/api/groups/{gid}/messages/{theirs['id']}", headers=mem), 404),
    }
    wrong = {k: (r.status_code, want, r.text[:80]) for k, (r, want) in tries.items() if r.status_code != want}
    assert not wrong, wrong
    after = client.get(f"/api/groups/{gid}", headers=adm).json()
    assert (after["name"], after["member_count"], after["disappearing_seconds"], after["has_avatar"]) == (g["name"], 3, 0, False)
    roles = {m["id"]: m["role"] for m in client.get(f"/api/groups/{gid}/members", headers=adm).json()}
    assert roles == {adm_id: "admin", mem_id: "member", other_id: "member"}
    assert [m for m in client.get(f"/api/groups/{gid}/messages", headers=adm).json() if m["id"] == theirs["id"]][0]["deleted"] is False


def test_a_member_cannot_leave_one_member_out_or_slip_one_in(client):
    """The envelope set is the server's one cryptographic lever over membership: a message must carry a copy for
    every active device of every current member and for nobody else. A member cannot whisper to part of the group
    under the group's name, and cannot address a device that is not in it."""
    adm, adm_id, [(mem, mem_id), (other, other_id)], g = _group(client)
    stranger, stranger_id = _person(client, "Extra")
    gid = g["id"]
    dev = my_device_id(client, mem)
    full = envelopes_from_bundles(client.get(f"/api/groups/{gid}/keys", headers=mem).json(), dev)
    assert {e["dev"] for e in full} == {adm_id, mem_id, other_id}
    without_other = [e for e in full if e["dev"] != other_id]
    r = client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": without_other}, headers=mem)
    assert r.status_code == 400 and "Missing a device" in r.json()["detail"]
    r = client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": full + [dummy_envelope(stranger_id, dev)]}, headers=mem)
    assert r.status_code == 400 and "unknown or inactive device" in r.json()["detail"]
    # written as another member's device
    forged = [dict(e, from_dev=other_id) for e in full]
    r = client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": forged}, headers=mem)
    assert r.status_code == 400 and "device that sends" in r.json()["detail"]
    assert client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": full}, headers=mem).status_code == 201


def test_a_file_uploaded_for_one_chat_cannot_be_sent_into_another(client):
    """An upload belongs to the group it was made for: not to another group the uploader is in, not to someone
    else's upload in the same group, and not twice."""
    adm, _, [(mem, _), (other, _)], g = _group(client)
    g2 = client.post("/api/groups", json={"name": "Qb9 Second", "members": []}, headers=mem).json()
    att_other_group = _upload(client, mem, g2["id"])
    att_of_other = _upload(client, other, g["id"])
    mine = _upload(client, mem, g["id"])
    for att in (att_other_group, att_of_other):
        r = group_send(client, mem, g["id"], "file", att)
        assert r.status_code == 400, (r.status_code, r.text)
    assert group_send(client, mem, g["id"], "file", mine).status_code == 201
    assert group_send(client, mem, g["id"], "file", mine).status_code == 400  # used once
    # and a group upload is not reachable through the 1:1 attachment route
    assert client.get(f"/api/attachments/{mine}", headers=mem).status_code == 404


def test_a_scheduled_message_is_invisible_to_the_other_members_until_delivery(client):
    """v5.1: only the sender sees a scheduled message. Another member cannot list it, pin it, deliver it early,
    delete it, or download its file."""
    from app.db import utcnow

    adm, _, [(mem, _), (other, _)], g = _group(client)
    gid = g["id"]
    att = _upload(client, mem, gid)
    dev = my_device_id(client, mem)
    body = {"kind": "file", "attachment_id": att, "deliver_at": (utcnow() + timedelta(hours=2)).isoformat(),
            "envelopes": envelopes_from_bundles(client.get(f"/api/groups/{gid}/keys", headers=mem).json(), dev)}
    r = client.post(f"/api/groups/{gid}/messages", json=body, headers=mem)
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert mid in [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=mem).json()]
    for h in (other, adm):
        assert mid not in [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=h).json()]
        assert (client.get(f"/api/groups/{gid}", headers=h).json()["last_message"] or {}).get("id") != mid
        assert client.post(f"/api/groups/{gid}/messages/{mid}/pin", headers=h).status_code == 404
        assert client.post(f"/api/groups/{gid}/messages/{mid}/send-now", headers=h).status_code == 404
        assert client.delete(f"/api/groups/{gid}/messages/{mid}", headers=h).status_code == 404
        assert client.get(f"/api/groups/{gid}/attachments/{att}", headers=h).status_code == 404
    assert client.get(f"/api/groups/{gid}/attachments/{att}", headers=mem).status_code == 200


# ---- admins --------------------------------------------------------------------------------------------------------

def test_an_admin_can_only_add_their_own_connections(client):
    adm, adm_id, [(mem, mem_id), _], g = _group(client)
    stranger, stranger_id = _person(client, "Unknown")
    friend_of_member, fom_id = _person(client, "Fom")
    _connect(client, mem, mem_id, friend_of_member, fom_id)
    for uid in (stranger_id, fom_id, "no-such-user"):
        r = client.post(f"/api/groups/{g['id']}/members", json={"members": [uid]}, headers=adm)
        assert r.status_code == 400, (uid, r.status_code, r.text)
    assert client.get(f"/api/groups/{g['id']}", headers=adm).json()["member_count"] == 3
    # at creation the same rule holds: people who are not connections are left out
    g2 = client.post("/api/groups", json={"name": "Qb9 Quiet", "members": [stranger_id, fom_id, mem_id]}, headers=adm).json()
    assert {m["id"] for m in client.get(f"/api/groups/{g2['id']}/members", headers=adm).json()} == {adm_id, mem_id}


def test_someone_who_ended_the_connection_cannot_be_added_again(client):
    """Blocking ends the connection, so the blocked admin can no longer put the person into a group."""
    adm, adm_id, [(mem, mem_id), _], g = _group(client)
    victim, victim_id = _person(client, "Victim")
    _connect(client, adm, adm_id, victim, victim_id)
    assert client.post(f"/api/users/{adm_id}/block", headers=victim).status_code == 200
    r = client.post(f"/api/groups/{g['id']}/members", json={"members": [victim_id]}, headers=adm)
    assert r.status_code == 400, (r.status_code, r.text)
    g2 = client.post("/api/groups", json={"name": "Qb9 Trap", "members": [victim_id]}, headers=adm).json()
    assert victim_id not in {m["id"] for m in client.get(f"/api/groups/{g2['id']}/members", headers=adm).json()}


def _community(client):
    """A community with a troll and a quiet member, plus one group in it that both are in."""
    adm, adm_id = _person(client, "Cadmin")
    troll, troll_id = _person(client, "Ctroll")
    mem, mem_id = _person(client, "Cmember")
    _connect(client, adm, adm_id, troll, troll_id)
    _connect(client, adm, adm_id, mem, mem_id)
    com = client.post("/api/groups", json={"name": "Qb9 Com", "kind": "community", "members": [troll_id, mem_id]}, headers=adm).json()
    sub = client.post("/api/groups", json={"name": "Qb9 Sub", "parent_id": com["id"], "members": [troll_id, mem_id]}, headers=adm).json()
    return (adm, adm_id), (troll, troll_id), (mem, mem_id), com, sub


def test_a_blocked_person_cannot_pull_the_blocker_into_a_new_group_of_their_community(client):
    """N5-B9-1. Inside a community, an admin of one of its groups may add any community member, connection or not.
    That path never looked at blocks: someone the victim had blocked (so no longer a connection) made a new group in
    the community, or used one they admin, and put the victim in it. The victim's phone then showed a new group
    chat with the blocked person and took every message they wrote there. A block has to cover being added, in
    both directions, as it does on every other messenger."""
    _, (troll, troll_id), (mem, mem_id), com, _ = _community(client)
    assert client.post(f"/api/users/{troll_id}/block", headers=mem).status_code == 200
    # a new group, with the victim named at creation
    r = client.post("/api/groups", json={"name": "Qb9 Just us", "parent_id": com["id"], "members": [mem_id]}, headers=troll)
    assert r.status_code == 201, r.text
    trap = r.json()["id"]
    assert mem_id not in {m["id"] for m in client.get(f"/api/groups/{trap}/members", headers=troll).json()}, \
        "a blocked person created a group with the person who blocked them in it"
    # an existing group the troll admins
    r = client.post(f"/api/groups/{trap}/members", json={"members": [mem_id]}, headers=troll)
    assert r.status_code == 400, f"a blocked person added the person who blocked them: {r.status_code} {r.text}"
    assert "can't add" in r.json()["detail"]
    assert trap not in [x["id"] for c in client.get("/api/groups", headers=mem).json() for x in [c] + c["groups"] if x["my_role"]]
    # the other direction: the blocker cannot add the person they blocked either (unblock first)
    mine = client.post("/api/groups", json={"name": "Qb9 Mine", "parent_id": com["id"], "members": []}, headers=mem).json()["id"]
    assert client.post(f"/api/groups/{mine}/members", json={"members": [troll_id]}, headers=mem).status_code == 400
    # without a block the community rule is unchanged
    assert client.post(f"/api/users/{troll_id}/unblock", headers=mem).status_code == 200
    assert client.post(f"/api/groups/{trap}/members", json={"members": [mem_id]}, headers=troll).status_code == 200


def test_the_last_admin_cannot_step_down_and_leave_the_group_with_none(client):
    """N5-B9-2. `DELETE .../members/{id}/admin` protected only the creator. Once the creator has left, the remaining
    admin could dismiss themselves (or a second admin could dismiss everyone, then themselves): a group with no
    admin at all, where nobody can add, remove, rename or stop a troll until somebody happens to leave."""
    adm, adm_id, [(mem, mem_id), (other, other_id)], g = _group(client)
    gid = g["id"]
    assert client.post(f"/api/groups/{gid}/members/{mem_id}/admin", headers=adm).status_code == 200
    assert client.post(f"/api/groups/{gid}/leave", headers=adm).status_code == 200  # the creator goes
    r = client.delete(f"/api/groups/{gid}/members/{mem_id}/admin", headers=mem)
    assert r.status_code == 400, f"the only admin stepped down: {r.status_code} {r.text}"
    roles = {m["id"]: m["role"] for m in client.get(f"/api/groups/{gid}/members", headers=mem).json()}
    assert roles == {mem_id: "admin", other_id: "member"}
    # with a second admin in place, stepping down is fine
    assert client.post(f"/api/groups/{gid}/members/{other_id}/admin", headers=mem).status_code == 200
    assert client.delete(f"/api/groups/{gid}/members/{mem_id}/admin", headers=mem).status_code == 200
    roles = {m["id"]: m["role"] for m in client.get(f"/api/groups/{gid}/members", headers=other).json()}
    assert roles == {mem_id: "member", other_id: "admin"}


def test_a_creator_who_left_and_came_back_as_a_member_can_be_removed(client):
    """N5-B9-3. "The person who created the group can't be removed" (N3-10) exists because the creator stays an
    admin. It was keyed on `created_by` alone, so a creator who LEFT and was later let back in as an ordinary member
    could never be removed by anyone: a member with no admin rights and full immunity. In a community this needs
    nobody's help: create a group, leave it, tap Join."""
    (adm, adm_id), (troll, troll_id), (mem, mem_id), com, _ = _community(client)
    mine = client.post("/api/groups", json={"name": "Qb9 Den", "parent_id": com["id"], "members": [mem_id]}, headers=troll).json()["id"]
    assert client.post(f"/api/groups/{mine}/leave", headers=troll).status_code == 200  # mem becomes its admin
    assert client.post(f"/api/groups/{mine}/join", headers=troll).status_code == 200
    roles = {m["id"]: m["role"] for m in client.get(f"/api/groups/{mine}/members", headers=mem).json()}
    assert roles == {mem_id: "admin", troll_id: "member"}
    r = client.post(f"/api/groups/{mine}/members/{troll_id}/remove", headers=mem)
    assert r.status_code == 200, f"the group's admin cannot remove an ordinary member: {r.status_code} {r.text}"
    assert client.get(f"/api/groups/{mine}/messages", headers=troll).status_code == 404
    assert client.post(f"/api/groups/{mine}/join", headers=troll).status_code == 403  # and the removal sticks (N3-3)


def test_the_creator_is_still_protected_while_they_are_an_admin(client):
    """The N3-10 rule itself is unchanged by the fix above."""
    adm, adm_id, [(mem, mem_id), _], g = _group(client)
    assert client.post(f"/api/groups/{g['id']}/members/{mem_id}/admin", headers=adm).status_code == 200
    assert client.post(f"/api/groups/{g['id']}/members/{adm_id}/remove", headers=mem).status_code == 400
    assert client.delete(f"/api/groups/{g['id']}/members/{adm_id}/admin", headers=mem).status_code == 400
    assert client.get(f"/api/groups/{g['id']}", headers=adm).json()["my_role"] == "admin"


# ---- an ex-member: left, or removed ----------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["left", "removed"])
def test_an_ex_member_is_out_everywhere(client, how):
    """After leaving or being removed: no history, no keys, no files, no photo, no posting, no admin actions, and the
    group is gone from their list. The other members' key bundles stop being theirs to fetch as well."""
    adm, adm_id, [(ex, ex_id), (other, other_id)], g = _group(client)
    gid = g["id"]
    old = group_send(client, ex, gid).json()
    att = _upload(client, other, gid)
    assert group_send(client, other, gid, "file", att).status_code == 201
    assert client.get(f"/api/keys/{other_id}", headers=ex).status_code == 200  # fellow member, not a connection
    if how == "left":
        assert client.post(f"/api/groups/{gid}/leave", headers=ex).status_code == 200
    else:
        assert client.post(f"/api/groups/{gid}/members/{ex_id}/remove", headers=adm).status_code == 200
    dev = my_device_id(client, ex)
    tries = {
        "group": client.get(f"/api/groups/{gid}", headers=ex),
        "members": client.get(f"/api/groups/{gid}/members", headers=ex),
        "keys": client.get(f"/api/groups/{gid}/keys", headers=ex),
        "messages": client.get(f"/api/groups/{gid}/messages", headers=ex),
        "send": client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": [dummy_envelope(d, dev) for d in (adm_id, other_id, ex_id)]}, headers=ex),
        "download": client.get(f"/api/groups/{gid}/attachments/{att}", headers=ex),
        "upload": client.post(f"/api/groups/{gid}/attachments", files={"file": ("blob", b"x", "application/octet-stream")}, headers=ex),
        "own message": client.delete(f"/api/groups/{gid}/messages/{old['id']}", headers=ex),
        "pin": client.post(f"/api/groups/{gid}/messages/{old['id']}/pin", headers=ex),
        "read": client.post(f"/api/groups/{gid}/read?up_to={old['id']}", headers=ex),
        "join": client.post(f"/api/groups/{gid}/join", headers=ex),
        "room": client.get(f"/api/groups/{gid}/world", headers=ex),
        "remove": client.post(f"/api/groups/{gid}/members/{other_id}/remove", headers=ex),
    }
    wrong = {k: (r.status_code, r.text[:80]) for k, r in tries.items() if r.status_code != 404}
    assert not wrong, f"an ex-member ({how}) got an answer other than 404: {wrong}"
    assert gid not in [x["id"] for x in client.get("/api/groups", headers=ex).json()]
    assert client.get(f"/api/keys/{other_id}", headers=ex).status_code == 403
    # the members left can no longer address the ex-member's phone, and must not be asked to
    bundles = client.get(f"/api/groups/{gid}/keys", headers=other).json()
    assert ex_id not in {b["user_id"] for b in bundles}
    with_ex = envelopes_from_bundles(bundles, other_id) + [dummy_envelope(ex_id, other_id)]
    r = client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": with_ex}, headers=other)
    assert r.status_code == 400 and "unknown or inactive device" in r.json()["detail"]
    assert group_send(client, other, gid).status_code == 201


@pytest.mark.parametrize("how", ["left", "removed"])
def test_an_ex_members_open_socket_hears_nothing_more_from_the_group(client, how):
    """The phone of someone who just left (or was removed) is usually still connected. From that moment its socket
    gets the one `groups_changed` that tells it to drop the group, and then no message, pin, delete or timer event."""
    adm, adm_id, [(ex, ex_id), (other, other_id)], g = _group(client)
    gid = g["id"]
    first = group_send(client, other, gid).json()
    with client.websocket_connect(f"/api/ws?token={token_of(ex)}") as ws:
        _events(ws)
        if how == "left":
            assert client.post(f"/api/groups/{gid}/leave", headers=ex).status_code == 200
        else:
            assert client.post(f"/api/groups/{gid}/members/{ex_id}/remove", headers=adm).status_code == 200
        told = [e["type"] for e in _events(ws)]
        assert told and set(told) == {"groups_changed"}, told
        assert group_send(client, other, gid).status_code == 201
        assert client.post(f"/api/groups/{gid}/messages/{first['id']}/pin", headers=other).status_code == 200
        assert client.patch(f"/api/groups/{gid}", json={"disappearing_seconds": 3600, "name": "Qb9 Renamed"}, headers=adm).status_code == 200
        assert client.delete(f"/api/groups/{gid}/messages/{first['id']}", headers=adm).status_code == 200
        assert client.post(f"/api/groups/{gid}/members/{other_id}/admin", headers=adm).status_code == 200
        after = [e for e in _events(ws) if e.get("type") != "presence"]
        assert after == [], f"an ex-member's socket still hears the group: {after}"


def test_a_removed_members_scheduled_message_is_never_delivered(client):
    """A message scheduled while a member must not be posted to the group after the sender was removed: it is dropped
    at its delivery time, its file with it, and "Send now" is no way round the removal."""
    from app.db import SessionLocal, utcnow
    from app.lifecycle import sweep_once
    from app.models import GroupMessage

    adm, _, [(ex, ex_id), (other, _)], g = _group(client)
    gid = g["id"]
    att = _upload(client, ex, gid)
    dev = my_device_id(client, ex)
    body = {"kind": "file", "attachment_id": att, "deliver_at": (utcnow() + timedelta(minutes=5)).isoformat(),
            "envelopes": envelopes_from_bundles(client.get(f"/api/groups/{gid}/keys", headers=ex).json(), dev)}
    mid = client.post(f"/api/groups/{gid}/messages", json=body, headers=ex).json()["id"]
    assert client.post(f"/api/groups/{gid}/members/{ex_id}/remove", headers=adm).status_code == 200
    assert client.post(f"/api/groups/{gid}/messages/{mid}/send-now", headers=ex).status_code == 404

    async def due():
        await sweep_once(utcnow() + timedelta(minutes=6))
        async with SessionLocal() as s:
            return await s.get(GroupMessage, mid)

    assert _run(client, due) is None, "the removed member's scheduled message is still stored"
    assert mid not in [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=other).json()]
    assert client.get(f"/api/groups/{gid}/attachments/{att}", headers=other).status_code == 404


def test_someone_removed_from_a_community_is_out_of_its_groups_and_cannot_tap_back_in(client):
    """N3-3 and N3-4 together, from the removed person's side, with their socket open."""
    (adm, _), (troll, troll_id), (mem, _), com, sub = _community(client)
    with client.websocket_connect(f"/api/ws?token={token_of(troll)}") as ws:
        _events(ws)
        assert client.post(f"/api/groups/{com['id']}/members/{troll_id}/remove", headers=adm).status_code == 200
        _events(ws)
        assert group_send(client, mem, sub["id"]).status_code == 201
        assert [e for e in _events(ws) if e.get("type") != "presence"] == []
    for gid in (com["id"], sub["id"]):
        assert client.get(f"/api/groups/{gid}/messages", headers=troll).status_code == 404
        assert client.post(f"/api/groups/{gid}/join", headers=troll).status_code == 404
    assert client.get("/api/groups", headers=troll).json() == []


# ---- history: what someone added later can learn about the time before -----------------------------------------

def test_someone_added_later_gets_no_copy_of_earlier_messages(client):
    """The content rule the server does hold: a new member's device has no envelope for anything sent before it was
    in the group, so nothing from before can be opened."""
    adm, adm_id, [(mem, _), _], g = _group(client)
    late, late_id = _person(client, "Late")
    _connect(client, adm, adm_id, late, late_id)
    gid = g["id"]
    before = group_send(client, mem, gid).json()["id"]
    assert client.post(f"/api/groups/{gid}/members", json={"members": [late_id]}, headers=adm).status_code == 200
    after = group_send(client, mem, gid).json()["id"]
    seen = {m["id"]: m for m in client.get(f"/api/groups/{gid}/messages", headers=late).json()}
    assert seen[after]["envelope"]["dev"] == late_id
    assert before not in seen or seen[before]["envelope"] is None


def test_someone_added_later_does_not_see_who_wrote_what_before_they_joined(client):
    """N5-B9-4. A new member's history request returned every message the group ever had: no content (there is no
    envelope for them) but the sender, the time, the kind, and for files the size, the length of a voice note and
    the attachment id, which then downloaded the sealed file. Someone added today read the group's whole activity
    record: who talks, when, how much. A member's view now starts when they joined; the chat list's last message and
    unread count follow the same rule (a newcomer no longer starts with every old message counted as unread)."""
    adm, adm_id, [(mem, mem_id), _], g = _group(client)
    late, late_id = _person(client, "Later")
    _connect(client, adm, adm_id, late, late_id)
    gid = g["id"]
    att = _upload(client, mem, gid)
    before = [group_send(client, mem, gid).json()["id"], group_send(client, mem, gid, "file", att).json()["id"]]
    assert client.post(f"/api/groups/{gid}/members", json={"members": [late_id]}, headers=adm).status_code == 200

    def view(h):
        return client.get(f"/api/groups/{gid}", headers=h).json()

    seen = client.get(f"/api/groups/{gid}/messages", headers=late).json()
    leaked = [m for m in seen if m["id"] in before]
    assert not leaked, f"a new member was shown {len(leaked)} earlier messages (sender, time, size): {leaked[0]}"
    assert client.get(f"/api/groups/{gid}/attachments/{att}", headers=late).status_code == 404, "an earlier file was served to a new member"
    assert view(late)["unread"] == 0 and (view(late)["last_message"] or {}).get("id") not in before
    listed = [x for x in client.get("/api/groups", headers=late).json() if x["id"] == gid][0]
    assert listed["unread"] == 0 and (listed["last_message"] or {}).get("id") not in before
    # what they were added with is theirs to see: the line that says so, and everything after
    assert any(m["kind"] == "system" and "added" in (m["text"] or "") for m in seen), seen
    after = group_send(client, mem, gid).json()["id"]
    assert after in [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=late).json()]
    assert view(late)["unread"] == 1 and view(late)["last_message"]["id"] == after
    # the people who were there keep their whole history
    assert [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=mem).json() if m["kind"] != "system"] == before + [after]
    assert client.get(f"/api/groups/{gid}/attachments/{att}", headers=adm).status_code == 200


def test_leaving_and_joining_again_does_not_give_the_gap_back(client):
    """Out for a while, then back (a community group: Leave, later Join): what was said in between stays unseen."""
    (adm, _), (troll, troll_id), (mem, _), com, sub = _community(client)
    gid = sub["id"]
    assert client.post(f"/api/groups/{gid}/leave", headers=troll).status_code == 200
    gap = group_send(client, mem, gid).json()["id"]
    assert client.post(f"/api/groups/{gid}/join", headers=troll).status_code == 200
    assert gap not in [m["id"] for m in client.get(f"/api/groups/{gid}/messages", headers=troll).json()]


# ---- several devices -------------------------------------------------------------------------------------------

def test_a_removed_browser_gets_no_more_group_copies_and_reads_nothing(client):
    """Removing a linked browser (PROTOCOL.md 4.2): its token is dead, it is out of every member's key answer at
    once, and the server refuses a message that still carries a copy for it."""
    owner = sign_in(client, _phone(), "Qb9 Owner", f"qb9_owner_{next(_n)}", register=False)
    owner, _, keys = register_phone(client, owner)
    owner_id = client.get("/api/me", headers=owner).json()["id"]
    friend, friend_id = _person(client, "Dfriend")
    _connect(client, owner, owner_id, friend, friend_id)
    g = client.post("/api/groups", json={"name": "Qb9 Devices", "members": [friend_id]}, headers=owner).json()
    web, web_id, _, _ = link_web(client, owner, keys)
    gid = g["id"]
    bundles = client.get(f"/api/groups/{gid}/keys", headers=friend).json()
    assert {d["device_id"] for b in bundles for d in b["devices"]} == {owner_id, web_id, friend_id}
    stale = envelopes_from_bundles(bundles, friend_id)
    assert client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": stale}, headers=friend).status_code == 201
    assert client.get(f"/api/groups/{gid}/messages", headers=web).json()[-1]["envelope"]["dev"] == web_id

    assert client.delete(f"/api/devices/{web_id}", headers=owner).status_code == 200
    assert client.get(f"/api/groups/{gid}/messages", headers=web).status_code == 401
    assert web_id not in {d["device_id"] for b in client.get(f"/api/groups/{gid}/keys", headers=friend).json() for d in b["devices"]}
    again = [dict(e, n=dummy_envelope("x", "x")["n"]) for e in stale]
    r = client.post(f"/api/groups/{gid}/messages", json={"kind": "text", "envelopes": again}, headers=friend)
    assert r.status_code == 400 and "unknown or inactive device" in r.json()["detail"]


def test_a_browser_that_was_linked_but_never_certified_gets_no_group_copies(client):
    """A device row the phone has not signed for is not a recipient: absent from the key answer, and a message
    addressed to it is refused. (This is the server half; the phones also check the certificate themselves.)"""
    owner = sign_in(client, _phone(), "Qb9 Half", f"qb9_half_{next(_n)}", register=False)
    owner, _, keys = register_phone(client, owner)
    owner_id = client.get("/api/me", headers=owner).json()["id"]
    friend, friend_id = _person(client, "Hfriend")
    _connect(client, owner, owner_id, friend, friend_id)
    g = client.post("/api/groups", json={"name": "Qb9 Half", "members": [friend_id]}, headers=owner).json()
    web, web_id, _, _ = link_web(client, owner, keys, certify=False)
    bundles = client.get(f"/api/groups/{g['id']}/keys", headers=friend).json()
    assert web_id not in {d["device_id"] for b in bundles for d in b["devices"]}
    envs = envelopes_from_bundles(bundles, friend_id) + [dummy_envelope(web_id, friend_id)]
    assert client.post(f"/api/groups/{g['id']}/messages", json={"kind": "text", "envelopes": envs}, headers=friend).status_code == 400
    assert group_send(client, friend, g["id"]).status_code == 201
    assert client.get(f"/api/groups/{g['id']}/messages", headers=web).json()[-1]["envelope"] is None
    # and it cannot write to the group
    r = client.post(f"/api/groups/{g['id']}/messages", json={"kind": "text", "envelopes": envelopes_from_bundles(bundles, web_id)}, headers=web)
    assert r.status_code == 400 and "certified" in r.json()["detail"]
