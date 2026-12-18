"""v6.1 privacy visibility settings: profile photo, last seen, about (like WhatsApp).
Tests cover enforcement on profiles, contacts, group member lists, avatar_changed events, and has_avatar."""

from datetime import datetime, timezone

import pytest
from e2ee_helpers import register_phone, send
from test_two_phones import JPG, sign_in


def _me(client, h):
    return client.get("/api/me", headers=h).json()


def _me_id(client, h):
    return _me(client, h)["id"]


def _connect(client, a, b):
    client.post("/api/requests", json={"to": _me_id(client, b)}, headers=a)
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200


def _db(client, fn):
    from app.db import SessionLocal

    async def run():
        async with SessionLocal() as s:
            return await fn(s)

    return client.portal.call(run)


# ---- privacy fields on MeOut -------------------------------------------------------

def test_privacy_fields_in_me_defaults(client):
    """New accounts default to 'everyone' for all visibility settings."""
    h = sign_in(client, "+916100000001", "Pri Owner", "priowner")
    me = _me(client, h)
    assert me["profile_photo_visibility"] == "everyone"
    assert me["last_seen_visibility"] == "everyone"
    assert me["about_visibility"] == "everyone"


def test_patch_privacy_fields(client):
    """PATCH /api/me can set visibility fields."""
    h = sign_in(client, "+916100000010", "PatchVis", "patchvis")
    r = client.patch("/api/me", json={
        "profile_photo_visibility": "connections",
        "last_seen_visibility": "nobody",
        "about_visibility": "connections",
    }, headers=h)
    assert r.status_code == 200
    me = r.json()
    assert me["profile_photo_visibility"] == "connections"
    assert me["last_seen_visibility"] == "nobody"
    assert me["about_visibility"] == "connections"
    # Persists across reads
    me2 = _me(client, h)
    assert me2["profile_photo_visibility"] == "connections"
    assert me2["last_seen_visibility"] == "nobody"
    assert me2["about_visibility"] == "connections"


def test_patch_invalid_visibility_rejected(client):
    """An invalid value is rejected with 422."""
    h = sign_in(client, "+916100000011", "BadVis", "badvis")
    r = client.patch("/api/me", json={"profile_photo_visibility": "friends_only"}, headers=h)
    assert r.status_code == 422


# ---- privacy enforcement on people/profiles ----------------------------------------

def test_profile_hidden_from_non_connected(client):
    """When visibility is 'connections', a non-connected viewer sees nulled fields."""
    h_owner = sign_in(client, "+916100000020", "Owner20", "owner20")
    h_viewer = sign_in(client, "+916100000021", "Viewer21", "viewer21")
    # Set avatar
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    # Set headline
    client.patch("/api/me", json={"headline": "Secret Headline", "bio": "Secret Bio"}, headers=h_owner)
    # Set visibility to connections-only
    client.patch("/api/me", json={
        "profile_photo_visibility": "connections",
        "about_visibility": "connections",
        "last_seen_visibility": "connections",
    }, headers=h_owner)

    owner_id = _me_id(client, h_owner)
    # Non-connected viewer should see restricted fields
    prof = client.get(f"/api/people/{owner_id}", headers=h_viewer).json()
    assert prof["has_avatar"] is False
    assert prof["headline"] == ""
    assert prof["bio"] == ""
    assert prof["online"] is False
    assert prof["last_seen"] is None


def test_profile_visible_to_connected(client):
    """When visibility is 'connections', a connected viewer sees everything."""
    h_owner = sign_in(client, "+916100000022", "Owner22", "owner22")
    h_viewer = sign_in(client, "+916100000023", "Viewer23", "viewer23")
    _connect(client, h_owner, h_viewer)
    # Set avatar and details
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    client.patch("/api/me", json={
        "headline": "Visible Headline",
        "profile_photo_visibility": "connections",
        "about_visibility": "connections",
    }, headers=h_owner)

    owner_id = _me_id(client, h_owner)
    prof = client.get(f"/api/people/{owner_id}", headers=h_viewer).json()
    assert prof["has_avatar"] is True
    assert prof["headline"] == "Visible Headline"


def test_profile_nobody_hides_from_connected(client):
    """When visibility is 'nobody', even a connected viewer can't see."""
    h_owner = sign_in(client, "+916100000024", "Owner24", "owner24")
    h_viewer = sign_in(client, "+916100000025", "Viewer25", "viewer25")
    _connect(client, h_owner, h_viewer)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    client.patch("/api/me", json={
        "headline": "Nobody Sees This",
        "profile_photo_visibility": "nobody",
        "about_visibility": "nobody",
        "last_seen_visibility": "nobody",
    }, headers=h_owner)

    owner_id = _me_id(client, h_owner)
    prof = client.get(f"/api/people/{owner_id}", headers=h_viewer).json()
    assert prof["has_avatar"] is False
    assert prof["headline"] == ""
    assert prof["online"] is False


def test_own_profile_always_full(client):
    """The owner always sees their own data via GET /api/me."""
    h = sign_in(client, "+916100000026", "SelfSee", "selfsee")
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h)
    client.patch("/api/me", json={
        "headline": "My Headline",
        "profile_photo_visibility": "nobody",
        "about_visibility": "nobody",
        "last_seen_visibility": "nobody",
    }, headers=h)
    me = _me(client, h)
    assert me["has_avatar"] is True
    assert me["headline"] == "My Headline"


# ---- privacy enforcement on contacts ------------------------------------------------

def test_contacts_respect_privacy(client):
    """Contact list respects the other person's visibility settings."""
    h_owner = sign_in(client, "+916100000030", "Owner30", "owner30")
    h_viewer = sign_in(client, "+916100000031", "Viewer31", "viewer31")
    _connect(client, h_owner, h_viewer)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    client.patch("/api/me", json={
        "headline": "Contact Headline",
        "profile_photo_visibility": "nobody",
        "about_visibility": "nobody",
        "last_seen_visibility": "nobody",
    }, headers=h_owner)

    contacts = client.get("/api/contacts", headers=h_viewer).json()
    owner_contact = [c for c in contacts if c["id"] == _me_id(client, h_owner)]
    assert len(owner_contact) == 1
    c = owner_contact[0]
    assert c["has_avatar"] is False
    assert c["headline"] == ""
    assert c["last_seen"] is None
    assert c["online"] is False


# ---- privacy enforcement on group members ------------------------------------------

def test_group_members_respect_privacy(client):
    """Group member list respects each member's privacy settings."""
    h_owner = sign_in(client, "+916100000040", "Owner40", "owner40")
    h_member = sign_in(client, "+916100000041", "Member41", "member41")
    _connect(client, h_owner, h_member)

    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    client.patch("/api/me", json={
        "profile_photo_visibility": "nobody",
        "about_visibility": "nobody",
    }, headers=h_owner)

    # Create group with both
    r = client.post("/api/groups", json={"name": "Privacy Group", "members": [_me_id(client, h_member)]}, headers=h_owner)
    assert r.status_code == 201
    gid = r.json()["id"]

    # Member views group members: owner should have privacy applied
    members = client.get(f"/api/groups/{gid}/members", headers=h_member).json()
    owner_m = [m for m in members if m["id"] == _me_id(client, h_owner)]
    assert len(owner_m) == 1
    # h_member is connected to h_owner, but owner has "nobody" visibility
    assert owner_m[0]["has_avatar"] is False
    assert owner_m[0]["headline"] == ""


# ---- has_avatar field present everywhere -------------------------------------------

def test_has_avatar_in_people_search(client):
    """has_avatar is present in search results."""
    h = sign_in(client, "+916100000050", "SearchAv", "searchav")
    results = client.get("/api/people?q=SearchAv", headers=h).json()
    # We won't find ourselves, but the field should exist on any PersonOut
    # Create another user to find
    h2 = sign_in(client, "+916100000051", "SearchAv2", "searchav2")
    results = client.get("/api/people?q=SearchAv2", headers=h).json()
    assert len(results) > 0
    assert "has_avatar" in results[0]


def test_has_avatar_in_conversation_contact(client):
    """ConversationOut.contact includes has_avatar."""
    h1 = sign_in(client, "+916100000052", "ConvAv1", "convav1")
    h2 = sign_in(client, "+916100000053", "ConvAv2", "convav2")
    _connect(client, h1, h2)
    send(client, h1, _me_id(client, h2))
    convs = client.get("/api/conversations", headers=h1).json()
    assert len(convs) > 0
    assert "has_avatar" in convs[0]["contact"]


# ---- avatar_changed event ----------------------------------------------------------

def test_avatar_upload_sends_avatar_changed(client):
    """POST /api/me/avatar sends avatar_changed to contacts over WebSocket."""
    h1 = sign_in(client, "+916100000060", "AvatarEv1", "avev1")
    h2 = sign_in(client, "+916100000061", "AvatarEv2", "avev2")
    _connect(client, h1, h2)

    token2 = client.get("/api/me", headers=h2)  # just to get the token

    # Open a WebSocket for user2
    with client.websocket_connect(f"/api/ws?token={h2['Authorization'].split()[-1]}") as ws2:
        # Upload avatar for user1
        r = client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h1)
        assert r.status_code == 200 and r.json()["has_avatar"] is True

        # User2 should get contacts_changed and avatar_changed
        events = []
        import asyncio
        for _ in range(20):
            try:
                ev = ws2.receive_json()
                events.append(ev)
                if ev.get("type") == "avatar_changed":
                    break
            except Exception:
                break

        avatar_evs = [e for e in events if e.get("type") == "avatar_changed"]
        assert len(avatar_evs) >= 1
        assert avatar_evs[0]["user_id"] == _me_id(client, h1)
        assert avatar_evs[0]["has_avatar"] is True


def test_avatar_delete_sends_avatar_changed(client):
    """DELETE /api/me/avatar sends avatar_changed with has_avatar=false."""
    h1 = sign_in(client, "+916100000062", "AvatarDel1", "avdel1")
    h2 = sign_in(client, "+916100000063", "AvatarDel2", "avdel2")
    _connect(client, h1, h2)
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h1)

    with client.websocket_connect(f"/api/ws?token={h2['Authorization'].split()[-1]}") as ws2:
        r = client.delete("/api/me/avatar", headers=h1)
        assert r.status_code == 200 and r.json()["has_avatar"] is False

        events = []
        for _ in range(20):
            try:
                ev = ws2.receive_json()
                events.append(ev)
                if ev.get("type") == "avatar_changed":
                    break
            except Exception:
                break

        avatar_evs = [e for e in events if e.get("type") == "avatar_changed"]
        assert len(avatar_evs) >= 1
        assert avatar_evs[0]["has_avatar"] is False


# ---- attachment cache headers -------------------------------------------------------

def test_attachment_cache_headers(client):
    """GET /api/attachments/{id} returns ETag and Cache-Control headers."""
    h1 = sign_in(client, "+916100000070", "CacheH1", "cacheh1")
    h2 = sign_in(client, "+916100000071", "CacheH2", "cacheh2")
    _connect(client, h1, h2)
    # Upload an attachment
    r = client.post("/api/attachments", data={"to": _me_id(client, h2), "kind": "file"},
                    files={"file": ("test.bin", b"hello encrypted", "application/octet-stream")}, headers=h1)
    assert r.status_code == 201
    att_id = r.json()["id"]
    # Send it
    send(client, h1, _me_id(client, h2), attachment_id=att_id, kind="file")
    # Download it
    dl = client.get(f"/api/attachments/{att_id}", headers=h1)
    assert dl.status_code == 200
    assert "ETag" in dl.headers
    assert "max-age" in dl.headers.get("cache-control", "")


def test_avatar_etag_header(client):
    """GET /api/users/{id}/avatar returns ETag header."""
    h1 = sign_in(client, "+916100000072", "EtagAv1", "etagav1")
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h1)
    h2 = sign_in(client, "+916100000073", "EtagAv2", "etagav2")
    uid = _me_id(client, h1)
    r = client.get(f"/api/users/{uid}/avatar", headers=h2)
    assert r.status_code == 200
    assert "ETag" in r.headers


# ---- people search with privacy ---------------------------------------------------

def test_people_search_respects_photo_visibility(client):
    """People search hides avatar when profile_photo_visibility is 'connections'."""
    h_owner = sign_in(client, "+916100000080", "SearchPriv", "searchpriv")
    client.post("/api/me/avatar", files={"file": ("me.jpg", JPG, "image/jpeg")}, headers=h_owner)
    client.patch("/api/me", json={"profile_photo_visibility": "connections"}, headers=h_owner)

    h_viewer = sign_in(client, "+916100000081", "SearchViewer", "searchviewer")
    results = client.get("/api/people?q=SearchPriv", headers=h_viewer).json()
    owner_results = [r for r in results if r["id"] == _me_id(client, h_owner)]
    assert len(owner_results) == 1
    # Not connected, visibility is "connections" -> hidden
    assert owner_results[0]["has_avatar"] is False
