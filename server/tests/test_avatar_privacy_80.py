"""H1 (docs/SECURITY-AUDIT.md): the profile-photo privacy setting has to hide the PHOTO, not just the flag.

`profile_photo_visibility` was honoured everywhere that decides whether to admit a photo exists — the profile, the
contact list, the group member list — and ignored by the one endpoint that serves the bytes. So "nobody" hid the
`has_avatar` flag and handed the image to anyone signed in who knew the user id.

On a privacy app a setting that does not hold is worse than a setting that is not offered, so these tests cover
every level ("everyone" / "connections" / "nobody") against every kind of viewer, including the owner themselves.
"""

from test_privacy_61 import _connect, _me_id
from test_two_phones import JPG, sign_in

AVATAR = "/api/users/{}/avatar"


def _set(client, h, level):
    r = client.patch("/api/me", json={"profile_photo_visibility": level}, headers=h)
    assert r.status_code == 200, r.text


def _upload(client, h):
    r = client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h)
    assert r.status_code == 200, r.text


def test_nobody_means_nobody_gets_the_bytes(client):
    """The audit's proof, as a test: visibility `nobody`, a stranger who knows the id, 200 and 72 bytes of JPEG."""
    owner = sign_in(client, "+916200000001", "Ava Nobody", "avanobody80")
    stranger = sign_in(client, "+916200000002", "Stran Ger", "stranger80")
    _upload(client, owner)
    _set(client, owner, "nobody")
    owner_id = _me_id(client, owner)

    # The profile already hid the flag; that part was never the bug.
    assert client.get(f"/api/people/{owner_id}", headers=stranger).json()["has_avatar"] is False
    r = client.get(AVATAR.format(owner_id), headers=stranger)
    assert r.status_code == 404, f"the photo was served despite visibility=nobody: {r.status_code}, {len(r.content)} bytes"


def test_nobody_hides_it_from_a_connection_too(client):
    """`nobody` is not `connections`: accepting a request must not re-expose the photo."""
    owner = sign_in(client, "+916200000003", "Nob Owner", "nobowner80")
    friend = sign_in(client, "+916200000004", "Fri End", "friend80")
    _connect(client, owner, friend)
    _upload(client, owner)
    _set(client, owner, "nobody")
    owner_id = _me_id(client, owner)
    assert client.get(AVATAR.format(owner_id), headers=friend).status_code == 404


def test_connections_only_serves_the_bytes_to_a_connection(client):
    """The middle setting has to work in both directions: a stranger refused, a connection served."""
    owner = sign_in(client, "+916200000005", "Con Owner", "conowner80")
    friend = sign_in(client, "+916200000006", "Con Friend", "confriend80")
    stranger = sign_in(client, "+916200000007", "Con Stranger", "constranger80")
    _upload(client, owner)
    _set(client, owner, "connections")
    owner_id = _me_id(client, owner)

    assert client.get(AVATAR.format(owner_id), headers=stranger).status_code == 404
    _connect(client, owner, friend)
    r = client.get(AVATAR.format(owner_id), headers=friend)
    assert r.status_code == 200, r.text
    assert r.content == JPG


def test_everyone_still_serves_the_bytes_to_anyone_signed_in(client):
    """The default must not change: this is how the apps show a photo on a search result."""
    owner = sign_in(client, "+916200000008", "Eve Owner", "eveowner80")
    stranger = sign_in(client, "+916200000009", "Eve Stranger", "evestranger80")
    _upload(client, owner)
    owner_id = _me_id(client, owner)
    assert client.get(f"/api/me", headers=owner).json()["has_avatar"] is True
    r = client.get(AVATAR.format(owner_id), headers=stranger)
    assert r.status_code == 200, r.text
    assert r.content == JPG


def test_i_can_always_see_my_own_photo(client):
    """Whatever I set, my own app still has to render it in my own profile screen."""
    owner = sign_in(client, "+916200000010", "Self Owner", "selfowner80")
    _upload(client, owner)
    owner_id = _me_id(client, owner)
    for level in ("everyone", "connections", "nobody"):
        _set(client, owner, level)
        r = client.get(AVATAR.format(owner_id), headers=owner)
        assert r.status_code == 200, f"my own photo was hidden from me at {level}: {r.text}"
        assert r.content == JPG


def test_a_hidden_photo_is_not_left_in_a_shared_cache(client):
    """The bytes carry a stable ETag, so the response must stay out of any cache a second person could read."""
    owner = sign_in(client, "+916200000011", "Cache Owner", "cacheowner80")
    viewer = sign_in(client, "+916200000012", "Cache Viewer", "cacheviewer80")
    _upload(client, owner)
    _set(client, owner, "connections")
    _connect(client, owner, viewer)
    r = client.get(AVATAR.format(_me_id(client, owner)), headers=viewer)
    assert r.status_code == 200, r.text
    assert "private" in r.headers.get("cache-control", ""), \
        "a photo restricted to connections must never be cached where another viewer could read it"
