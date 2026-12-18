"""7.3 E + F (VERIFY-CONTRACT.md §7.3): the date of birth is compulsory for a complete profile, and
POST /api/auth/start takes an `intent` so the apps can offer "Log in" and "Create account" as two buttons
without ever learning whether a number they did NOT ask about is registered (SEC-011)."""

from e2ee_helpers import register_phone, send
from test_features_51 import _db
from test_two_phones import JPG, sign_in

from app.models import OtpCode, User

LOGIN_404 = "No Hey account on this number. Create one instead."
SIGNUP_409 = "This number already has a Hey account. Log in instead."


def _start(client, phone, intent=None):
    body = {"phone": phone}
    if intent is not None:
        body["intent"] = intent
    return client.post("/api/auth/start", json=body)


def _me(client, h):
    return client.get("/api/me", headers=h).json()


def _clear_dob(client, h):
    """An account from before 7.3: a name and a username, no date of birth."""
    me_id = _me(client, h)["id"]

    async def run(s):
        u = await s.get(User, me_id)
        u.dob = None
        await s.commit()

    _db(client, run)


# ---- F. Log in / Create account ------------------------------------------------------------------------------

def test_login_on_a_number_with_no_account_is_refused(client):
    r = _start(client, "+917300000001", "login")
    assert r.status_code == 404 and r.json()["detail"] == LOGIN_404, r.text
    assert "demo_code" not in r.text  # and no code was sent or stored
    assert _db(client, lambda s: s.get(OtpCode, "+917300000001")) is None


def test_create_account_on_a_number_that_already_has_one_is_refused(client):
    sign_in(client, "+917300000002", "Taken Number", "takennumber", verify_all=False)
    r = _start(client, "+917300000002", "signup")
    assert r.status_code == 409 and r.json()["detail"] == SIGNUP_409, r.text


def test_the_reply_answers_only_the_intent_the_caller_stated(client):
    """SEC-011 both ways: a caller who says "login" learns nothing about a number that is free, and a caller who
    says "signup" learns nothing about a number that is taken — each gets the ordinary reply with is_new True."""
    sign_in(client, "+917300000003", "Known Person", "knownperson", verify_all=False)
    r = _start(client, "+917300000003", "login")  # registered, asked to log in: ordinary reply
    assert r.status_code == 200 and r.json()["is_new"] is True and len(r.json()["demo_code"]) == 6
    r = _start(client, "+917300000004", "signup")  # free, asked to sign up: ordinary reply
    assert r.status_code == 200 and r.json()["is_new"] is True and len(r.json()["demo_code"]) == 6


def test_without_an_intent_nothing_changed(client):
    sign_in(client, "+917300000005", "No Intent", "nointent", verify_all=False)
    for phone in ("+917300000005", "+917300000006"):
        r = _start(client, phone)
        assert r.status_code == 200 and r.json() == {"phone": phone, "is_new": True, "demo_code": r.json()["demo_code"]}


def test_an_unknown_intent_is_rejected(client):
    assert _start(client, "+917300000007", "guess").status_code == 422


def test_the_code_still_works_after_a_login_intent(client):
    """Log in: number -> code -> straight into the app."""
    h = sign_in(client, "+917300000008", "Round Trip", "roundtrip", verify_all=False)
    client.patch("/api/me", json={"dob": "1990-05-17"}, headers=h)
    start = _start(client, "+917300000008", "login").json()
    out = client.post("/api/auth/verify", json={"phone": "+917300000008", "code": start["demo_code"]}).json()
    assert out["user"]["username"] == "roundtrip" and out["user"]["profile_complete"] is True


# ---- E. the date of birth is compulsory ----------------------------------------------------------------------

def test_a_profile_without_a_date_of_birth_is_not_complete(client):
    h = sign_in(client, "+917300000010", "Dobless One", "dobless", verify_all=False)
    _clear_dob(client, h)
    me = _me(client, h)
    assert (me["name"], me["username"], me["dob"]) == ("Dobless One", "dobless", None)
    assert me["profile_complete"] is False
    assert client.patch("/api/me", json={"dob": "1990-05-17"}, headers=h).json()["profile_complete"] is True


def test_the_profile_step_cannot_be_passed_without_a_date_of_birth(client):
    """The apps show the profile step while `profile_complete` is false; the server refuses the things that step
    guards, so an app that skipped it (iOS 7.2) cannot get past it."""
    a = sign_in(client, "+917300000011", "No Dob Yet", "nodobyet", verify_all=False)
    b = sign_in(client, "+917300000012", "Has A Dob", "hasadob", verify_all=False)
    _clear_dob(client, a)
    b_id = _me(client, b)["id"]
    r = client.post("/api/requests", json={"to": b_id}, headers=a)
    assert r.status_code == 400 and "date of birth" in r.json()["detail"], r.text
    assert client.post("/api/groups", json={"name": "No Dob Group"}, headers=a).status_code == 400
    # nobody can reach them either, and they are not in search
    assert client.post("/api/requests", json={"to": _me(client, a)["id"]}, headers=b).status_code == 404
    assert client.patch("/api/me", json={"dob": "1990-05-17"}, headers=a).json()["profile_complete"] is True
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201


def test_an_existing_account_without_a_date_of_birth_keeps_its_chats_and_push(client):
    """7.3 makes `profile_complete` false for people who signed up before it. Their chats, their messages and their
    notifications must go on working — only connecting and creating groups wait for the profile step."""
    a = sign_in(client, "+917300000013", "Old Account", "oldaccount")
    b = sign_in(client, "+917300000014", "Their Friend", "theirfriend")
    b_id, a_id = _me(client, b)["id"], _me(client, a)["id"]
    assert client.post("/api/requests", json={"to": b_id}, headers=a).status_code == 201
    rid = client.get("/api/requests", headers=b).json()["incoming"][0]["id"]
    assert client.post(f"/api/requests/{rid}/accept", headers=b).status_code == 200
    _clear_dob(client, a)  # the upgrade happens
    assert _me(client, a)["profile_complete"] is False
    assert client.post("/api/push/register", json={"platform": "ios", "token": "ab" * 40}, headers=a).json()["ok"] is True
    assert send(client, a, b_id, "text").status_code == 201
    assert send(client, b, a_id, "text").status_code == 201
    assert len(client.get(f"/api/messages/{b_id}", headers=a).json()) == 2
    assert [c["contact"]["id"] for c in client.get("/api/conversations", headers=a).json()] == [b_id]
    up = client.post("/api/attachments", data={"to": b_id, "kind": "image"}, files={"file": ("p.jpg", JPG, "image/jpeg")}, headers=a)
    assert up.status_code == 201 and send(client, a, b_id, "image", up.json()["id"]).status_code == 201
    assert client.get("/api/contacts", headers=b).json()[0]["id"] == a_id  # and the friend still sees them
    # signing in again on the same number lands on the profile step, with everything else intact
    h2, _, _ = register_phone(client, sign_in(client, "+917300000013", verify_all=False, register=False))
    me = _me(client, h2)
    assert me["profile_complete"] is False and me["dob"] is None and me["name"] == "Old Account"
    assert [c["contact"]["id"] for c in client.get("/api/conversations", headers=h2).json()] == [b_id]
