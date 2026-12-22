"""The legal pages must be TRUE, not just present (8.0 B).

tests/test_store_80.py already pins each published version to its exact wording and checks that the pages *mention*
the things the store-readiness contract lists. This file is the other half: it checks that what they say matches
what the code actually does, and that they do not promise more than the code can keep.

Three kinds of test here:

1. **Numbers come from the code.** Every retention period, deadline and version string the pages print is pinned to
   the constant the server runs on. If someone changes `REVIEW_DAYS` from 7 to 14 and the page still says 7 days,
   these fail. The page is then wrong, not the test.
2. **No overclaims.** A privacy app that promises slightly more than it does is worse off than one that promises
   less. Each of these names a specific sentence we must NOT write, with the reason in the docstring.
3. **Plain English.** The owner asked for pages a worried user can read.

Not covered, and not coverable here: whether the *operator* keeps the promises that are about the operator
(reports reviewed within 24 hours, replies within 30 days, a deletion request acted on). Those are people, not code
— docs/legal/REVIEW-NOTES.md flags them.
"""

from pathlib import Path

import pytest

from app import push
from app.config import settings
from app.routers import legal, verify as verify_router
from app.verify import recover as recover_mod, store as verify_store

REPO = Path(__file__).resolve().parents[2]


def _html(client, page: str) -> str:
    """A page's HTML with runs of whitespace collapsed, so a needle can span a line break in the source."""
    r = client.get(f"/legal/{page}")
    assert r.status_code == 200, r.text
    return " ".join(r.text.split())


def _text(client, page: str) -> str:
    """What a reader sees: tags removed, whitespace collapsed. Needles here are sentences, and a sentence should
    keep passing when someone bolds three words of it."""
    import re

    return " ".join(re.sub(r"<[^>]+>", " ", _html(client, page)).split())


PAGES = ("privacy", "terms", "delete-account", "support")


# ---- 1. the numbers on the page are the numbers in the code -------------------------------------------------

def test_the_review_retention_on_the_page_is_the_one_the_sweeper_enforces(client):
    """`app/verify/store.py` keeps ID images for REVIEW_DAYS and the sweeper deletes them. The policy must print
    that number, not "promptly"."""
    assert verify_store.REVIEW_DAYS == legal.REVIEW_DAYS, (
        f"app/verify/store.py keeps review images for {verify_store.REVIEW_DAYS} days but legal.py tells users "
        f"{legal.REVIEW_DAYS}. Change the page to match the code."
    )
    t = _text(client, "privacy")
    assert f"at most {legal.REVIEW_DAYS} days" in t
    assert f"after {legal.REVIEW_DAYS} days at the latest" in t


def test_the_biometric_retention_limit_on_the_page_is_the_one_the_sweeper_enforces(client):
    """`purge()` forgets all verification data RETENTION_DAYS after the person was last seen. BIPA-style statutes
    want a published retention schedule, so the number on the page has to be that one."""
    assert verify_router.RETENTION_DAYS == legal.RETENTION_YEARS * 365, (
        f"routers/verify.py forgets verification data after {verify_router.RETENTION_DAYS} days; the page says "
        f"{legal.RETENTION_YEARS} years."
    )
    assert f"{legal.RETENTION_YEARS} years after you" in _text(client, "privacy")


def test_the_recovery_offer_window_on_the_page_is_the_one_the_token_carries(client):
    """Identity recovery deletes another account. The page states how long the offer lives; that is a real
    deadline in `app/verify/recover.py`."""
    assert recover_mod.TOKEN_MINUTES == legal.RECOVER_MINUTES
    assert f"expires after {legal.RECOVER_MINUTES} minutes" in _text(client, "privacy")


def test_the_consent_version_on_the_page_is_the_one_the_apps_send(client):
    """The privacy page tells people which version of the biometric consent text they agreed to. If the apps send a
    different string, the page is citing a consent nobody gave."""
    assert verify_router.CONSENT_VERSION == legal.CONSENT_VERSION, (
        "the privacy page names a biometric consent version the server does not accept"
    )
    assert f"consent text version {legal.CONSENT_VERSION}" in _text(client, "privacy")


def test_the_face_template_size_on_the_page_is_the_embedding_the_server_computes(client):
    """"A list of numbers" is vague. The page says how many, because that is checkable: SFace gives a 128-d
    embedding (docs/VERIFICATION.md §2)."""
    from app.verify import face as face_mod

    assert f"{legal.TEMPLATE_NUMBERS}-d" in (face_mod.embed.__doc__ or ""), (
        f"app/verify/face.py no longer computes a {legal.TEMPLATE_NUMBERS}-number embedding; the page says it does"
    )
    assert f"{legal.TEMPLATE_NUMBERS} numbers" in _text(client, "privacy")


def test_the_message_notification_on_the_page_is_word_for_word_what_is_pushed(client):
    """The policy quotes the notification. If `MESSAGE_ALERT` ever gains the sender's name, this fails."""
    assert push.MESSAGE_ALERT == {"title": "Hey", "body": "New message"}
    t = _text(client, "privacy")
    assert "only “Hey” and “New message”" in t
    assert "no message text and no sender" in t


def test_the_call_notification_on_the_page_lists_everything_the_push_carries(client):
    """A call push carries the caller's display name AND their account id. The page used to name only the name."""
    from app import fcm

    payload = fcm.call_push("token", call_id="c1", caller_id="u1", caller_name="Asha", kind="video")
    assert set(payload["data"]) >= {"call_id", "from", "name", "kind"}, payload
    t = _text(client, "privacy")
    assert "the caller's display name, the caller's account id and a call reference" in t


def test_the_sign_in_code_is_described_the_way_the_server_handles_it(client):
    """With Twilio Verify configured, Twilio generates, sends and holds the code — the server stores none. Saying
    "we delete the code once used" would describe only the fallback path."""
    t = _text(client, "privacy")
    assert "Twilio" in t
    assert "Twilio makes the code, sends it and holds it" in t


def test_the_deletion_promise_is_within_reach_of_the_backup_window(client):
    """/legal/delete-account promises deletion within DELETE_DAYS. Data also sits in database backups for
    BACKUP_DAYS. A BACKUP_DAYS longer than the promise makes the promise false, so the page must not be publishable
    in that state."""
    assert settings.backup_days <= legal.DELETE_DAYS, (
        f"BACKUP_DAYS is {settings.backup_days} but the pages promise deletion within {legal.DELETE_DAYS} days"
    )
    assert f"within {legal.DELETE_DAYS} days" in _text(client, "delete-account")


def test_a_backup_window_longer_than_the_promise_makes_the_page_unpublishable(client, monkeypatch):
    """The TODO mechanism is how an unfinished page announces itself. A contradiction between .env and a promise on
    the page is the same kind of problem, and gets the same banner."""
    for name, value in (("legal_company", "A Ltd"), ("legal_address", "Somewhere"),
                        ("contact_email", "a@example.com"), ("legal_jurisdiction", "India")):
        monkeypatch.setattr(settings, name, value)
    assert "TODO" not in _text(client, "delete-account")
    monkeypatch.setattr(settings, "backup_days", legal.DELETE_DAYS + 31)
    for page in ("privacy", "delete-account"):
        t = _text(client, page)
        assert "TODO" in t, f"/legal/{page} promises deletion it cannot keep and says nothing about it"
        assert "BACKUP_DAYS" in t, f"/legal/{page} does not name the setting that is wrong"
    assert client.get("/legal/delete-account").headers["cache-control"] == "no-cache"


# ---- 2. no overclaims ----------------------------------------------------------------------------------------

def test_the_page_does_not_claim_a_face_template_cannot_be_reversed(client):
    """We keep a 128-number face embedding. We do not reconstruct faces from it and it is stored encrypted — but
    published research recovers approximate likenesses from embeddings of this kind, so "cannot be turned back into
    a photograph" is a claim we cannot stand behind. Say what we do and do not do instead."""
    t = _text(client, "privacy")
    assert "cannot be turned back into a photograph" not in t
    assert "a rough, blurry likeness" in t, "the page must say what the honest limit is, not just drop the claim"


def test_the_page_does_not_claim_the_document_fingerprint_is_irreversible(client):
    """`fingerprint()` is HMAC-SHA256 over a normalised document number. An Aadhaar number is 12 digits: anyone
    holding VERIFY_KEY can try all of them. The protection is the key, and the page has to say so."""
    t = _text(client, "privacy")
    assert "cannot be turned back into the number" not in t
    assert "without that secret key" in t


def test_the_page_is_honest_that_call_encryption_cannot_be_checked_by_the_user(client):
    """Call media is DTLS-SRTP between the two devices and never touches the Hey server — but the server relays the
    WebRTC offer and answer, which carry the keys' fingerprints (`relay_signal` in routers/calls.py). So a call,
    unlike a chat, has no safety number a user can compare. Claiming calls are as unreadable as messages would be
    the biggest overclaim on the page."""
    t = _text(client, "privacy")
    assert "never pass through the Hey server" in t
    assert "the server does pass the two phones the connection details" in t
    assert "a call has no such code you can compare" in t


def test_the_pages_name_the_pair_alias_as_the_apps_do(client):
    """docs/store/CONFLICTS.md #16: Hey has no "safety numbers"; both apps call it the pair alias, on the chat's
    Line page. A reader comparing the policy with the app must find the same thing."""
    for page in ("privacy", "terms", "support", "delete-account"):
        assert "safety number" not in _text(client, page).lower(), page
    assert "the code on the chat's Line page (the pair alias)" in _text(client, "privacy")


def test_the_page_says_group_membership_is_not_protected_by_comparing_codes(client):
    """Security audit, Night 2: a group's member list comes from the server unsigned, so the server could add a
    recipient. The page must not let "compare codes" read as covering groups."""
    t = _text(client, "privacy")
    assert "the member list itself comes from the server and is not yet signed" in t
    assert "Comparing codes protects one-to-one chats, not group membership." in t


def test_the_terms_promise_only_what_a_suspended_account_is_told(client):
    """docs/store/CONFLICTS.md #14: a banned account gets the fixed sentence security.SUSPENDED and the server keeps
    no reason (User.banned_at only). The terms must not promise a reason."""
    from app import security

    t = _text(client, "terms")
    assert "tell you the reason" not in t
    assert "we will tell you that it has been suspended" in t
    assert "suspended" in security.SUSPENDED


def test_the_delete_page_mentions_the_app_lock_pin(client):
    """Both apps ask for the app lock PIN (if one is set) alongside DELETE (CONFLICTS.md #11)."""
    assert "(and your app lock PIN, if you set one)" in _text(client, "delete-account")


def test_the_page_says_profile_and_group_photos_are_not_end_to_end_encrypted(client):
    """`_store_photo` writes the bytes to disk as they arrive: the server can open a profile photo. Chat files
    cannot be opened. A page that says "end-to-end encryption for messages and files" without this line lets a
    reader believe their profile photo is sealed too."""
    t = _text(client, "privacy")
    assert "Your profile photo and a group's photo are not end-to-end encrypted" in t


def test_the_page_states_the_limits_of_forward_secrecy(client):
    """docs/PROTOCOL.md §2: "No double ratchet in v1 — say so in the privacy page.\""""
    t = _text(client, "privacy")
    assert "double ratchet" in t
    assert "two weeks" in t


def test_the_page_says_a_linked_browser_protects_its_keys_less_well(client):
    """docs/PROTOCOL.md §1.1: browser keys live in IndexedDB, "a browser cannot do better, and the privacy page
    says so\"."""
    t = _text(client, "privacy")
    assert "A browser cannot protect a key as well as a phone can" in t


# Phrases no page may contain. "No system is perfectly secure" is deliberately NOT here: the honest negation is
# good writing, and banning the words would push the page towards saying nothing at all.
def test_the_page_does_not_present_view_once_as_a_lock(client):
    """docs/SECURITY-AUDIT.md B1: the sealed plaintext carries the message kind, but both apps decide view-once
    behaviour from a cleartext column the server owns — so "view once" is enforced by the apps acting on what the
    server tells them, not by the cryptography. Whatever happens to that binding, the page must not sell view-once
    as a guarantee, and must say where the encryption's protection actually stops."""
    t = _text(client, "privacy")
    assert "not something the encryption itself can force" in t
    assert "not as a lock" in t
    for phrase in ("cannot be screenshotted", "can only be opened once", "guaranteed to disappear"):
        assert phrase not in t.lower(), phrase
    assert "cannot promise that a view-once photo" in _text(client, "terms")


def test_the_page_is_exact_about_files_left_on_disk_after_a_deletion(client):
    """docs/SECURITY-AUDIT.md H2: `delete_blobs` runs after the commit, in a bare loop, so one OSError can strand
    the remaining encrypted files with their database rows already gone. The page says "immediately and
    permanently"; this is the sentence that keeps that honest. A chat file stranded that way is inert (its key only
    ever lived inside a message that is now deleted); a profile photo was never encrypted, and the page says so.
    This wording stays true whether or not the blob deletion is made robust."""
    from app import lifecycle

    t = _text(client, "delete-account")
    assert "stays on the disk until it can be cleared away" in t
    assert "A profile photo is the exception" in t
    # "which a tidying job running on the server does within the hour" is a promise about a real sweeper pass.
    assert hasattr(lifecycle, "purge_orphan_blobs"), "the page promises orphaned files are collected; nothing does"
    assert "orphan_blobs" in lifecycle.sweep_once.__doc__ or "purge_orphan_blobs" in __import__(
        "inspect").getsource(lifecycle.sweep_once), "purge_orphan_blobs is not wired into the sweeper"
    grace = __import__("inspect").signature(lifecycle.purge_orphan_blobs).parameters["grace"].default
    assert grace.total_seconds() <= 3600, (
        f"the page says orphaned files are collected within the hour; the grace period is {grace}"
    )


def test_the_photo_visibility_setting_the_page_describes_is_actually_enforced(client):
    """docs/SECURITY-AUDIT.md H1: the privacy page says you can choose who sees your photo. The setting used to
    hide the flag and serve the bytes anyway. The page now promises specifically that the image endpoint refuses
    too, so the promise is tested here against the endpoint."""
    owner_h = {"Authorization": f"Bearer {_token(client, '+15550100881')}"}
    stranger_h = {"Authorization": f"Bearer {_token(client, '+15550100882')}"}
    owner_id = client.get("/api/me", headers=owner_h).json()["id"]
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    up = client.post("/api/me/avatar", files={"file": ("a.png", png, "image/png")}, headers=owner_h)
    assert up.status_code == 200, up.text
    assert client.get(f"/api/users/{owner_id}/avatar", headers=stranger_h).status_code == 200
    assert client.patch("/api/me", json={"profile_photo_visibility": "nobody"}, headers=owner_h).status_code == 200
    r = client.get(f"/api/users/{owner_id}/avatar", headers=stranger_h)
    assert r.status_code == 404, f"the privacy page promises this is refused; it served {len(r.content)} bytes"
    # the owner can still see their own photo
    assert client.get(f"/api/users/{owner_id}/avatar", headers=owner_h).status_code == 200
    assert "“nobody”" in _text(client, "privacy")


def test_the_page_describes_the_location_feature_the_apps_really_have(client):
    """The page used to say "Hey has no location feature". Both apps have one: place locks (Android
    ACCESS_FINE_LOCATION + security/LocationLock.kt, iOS NSLocationWhenInUseUsageDescription). A store reviewer who
    sees a location permission next to a policy that denies location pulls the app. The truth: on the phone only."""
    t = _text(client, "privacy")
    assert "Hey has no location feature" not in t
    assert "place locks" in t
    assert "Your location never leaves your phone" in t
    manifest = (REPO / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    assert "ACCESS_FINE_LOCATION" in manifest, "the page describes a location permission the app no longer asks for"


def test_no_location_can_reach_the_server(client):
    """The promise "your location never leaves your phone" rests on there being nowhere to send it. The only
    location-ish field the API accepts is the free-text profile `location`, which the page describes separately."""
    from app import schemas

    for name, model in vars(schemas).items():
        fields = getattr(model, "model_fields", None)
        if not isinstance(fields, dict):
            continue
        coordinate_words = {"lat", "lng", "lon", "latitude", "longitude", "coords", "coordinates", "geo", "gps"}
        for f in fields:
            assert not (set(f.lower().split("_")) & coordinate_words), (
                f"schemas.{name}.{f} looks like a coordinate; the privacy page says location never reaches the server"
            )


def test_the_notification_wording_matches_the_previews_setting(client):
    """By default no sender; the app's Notification previews setting lets the phone add the sender's name
    locally. The server push itself never names the sender (pinned above)."""
    for page in ("privacy", "terms", "support"):
        t = _text(client, page)
        assert "Notification previews" in t, page
    assert "never who sent it" not in _text(client, "support")


def test_the_pages_say_android_push_goes_through_google_when_it_is_set_up(client):
    """docs/store/CONFLICTS.md #9: the Android app now has an FCM client (Firebase-on builds; app/fcm.py sends to
    it). The old sentence ("the current Android app does not use it yet") became false the day that shipped. The
    wording is true of both builds: Google carries Android notifications only where they are set up, and the page
    lists what Google then sees — the same fields app/fcm.py `message_push` / `call_push` really send."""
    from app import fcm

    t = _text(client, "privacy")
    assert "does not use it yet" not in t
    assert "Google's push service" in t and "Firebase Cloud Messaging" in t
    assert "where Hey's notifications are set up" in t
    assert fcm.message_push("T", "TID", 3)["data"]["body"] == "New message"
    assert "the caller's display name and account id" in t
    s = _text(client, "support")
    assert "can only notify you while the app is running" not in s
    assert "only if this Hey service has notifications set up" in s


def test_the_page_discloses_what_cloudflare_sees(client):
    t = _text(client, "privacy")
    assert "including your phone number" in t
    assert "which we do not control" in t


def test_the_page_discloses_message_length(client):
    assert "roughly how long each message is" in _text(client, "privacy")


def test_no_page_calls_hey_open_source(client):
    """There is no LICENSE file in the repository (docs/trust/CLAIMS.md #12). Until the owner adds one, "open source"
    is false."""
    for page in PAGES:
        assert "open source" not in _text(client, page).lower()
        assert "open-source" not in _text(client, page).lower()


BANNED = [
    ("100% secure", "nothing is"),
    ("we guarantee", "we do not guarantee anything on these pages"),
    ("unhackable", "no"),
    ("military-grade", "marketing"),
    ("bank-level", "marketing"),
    ("impossible to", "almost never true, and never checkable"),
    ("anonymous", "Hey is tied to a phone number; it is not anonymous"),
]


@pytest.mark.parametrize("phrase,why", BANNED, ids=[p for p, _ in BANNED])
def test_no_page_makes_a_promise_nobody_can_keep(client, phrase, why):
    for page in PAGES:
        assert phrase not in _text(client, page).lower(), f"/legal/{page} says {phrase!r} — {why}"


# ---- 3. the biometric consent is separate, explicit and withdrawable -----------------------------------------

BIOMETRIC = [
    ("it is optional", "Verification is optional"),
    ("separate from the terms", "a separate agreement from these terms"),
    ("ticking the terms box is not enough", "which agreeing to the terms does not give"),
    ("what the template is", "biometric data"),
    ("how long it lives", "Withdrawing consent"),
    ("how to withdraw without losing the account", "ask us to delete your verification data"),
    ("withdrawal is free of consequence", "Your account stays and simply becomes unverified"),
    ("the legal basis", "explicit consent"),
    ("no other use", "no training of models"),
    ("a person can review the result", "ask for a person to review"),
]


@pytest.mark.parametrize("what,needle", BIOMETRIC, ids=[w for w, _ in BIOMETRIC])
def test_the_privacy_page_sets_out_the_biometric_consent_properly(client, what, needle):
    assert needle in _text(client, "privacy"), what


def test_the_terms_do_not_let_the_tick_box_stand_in_for_biometric_consent(client):
    t = _text(client, "terms")
    assert "accepting these terms does not agree to it" in t


# ---- the deletion route a person without the app actually has ------------------------------------------------

def test_the_delete_account_page_says_how_a_request_is_checked(client, monkeypatch):
    """The only proof an account is yours is the number. `python -m app.tools.account` is how the operator keeps
    the promise; the page must tell people what will be asked of them."""
    monkeypatch.setattr(settings, "contact_email", "privacy@example.com")
    t = _text(client, "delete-account")
    assert "one-time code" in t
    assert "cannot delete an account on the word of an email alone" in t


def test_the_delete_account_page_is_honest_about_what_survives(client):
    t = _text(client, "delete-account")
    for needle in ("Reports other people filed about you", "audit trail", "Backups"):
        assert needle in t, needle


def test_the_audit_trail_description_matches_what_is_stored(client):
    """`AdminAudit.actor_ip` is the operator's IP — except on an identity recovery, where it is the IP of the
    person who confirmed it. The page named only the operator."""
    t = _text(client, "privacy")
    assert "or, for an identity recovery, your own" in t


# ---- age ------------------------------------------------------------------------------------------------------

def test_the_minimum_age_on_the_page_is_the_one_the_server_enforces(client):
    """The pages say 13; `PATCH /api/me` refuses a date of birth under 13. Both have to move together."""
    from datetime import date

    headers = {"Authorization": f"Bearer {_token(client, '+15550100777')}"}
    today = date.today()
    too_young = today.replace(year=today.year - legal.MIN_AGE + 1)
    r = client.patch("/api/me", json={"dob": too_young.isoformat()}, headers=headers)
    assert r.status_code == 422, r.text
    assert str(legal.MIN_AGE) in r.json()["detail"]
    old_enough = today.replace(year=today.year - legal.MIN_AGE - 1)
    assert client.patch("/api/me", json={"dob": old_enough.isoformat()}, headers=headers).status_code == 200
    for page in ("privacy", "terms"):
        assert f"at least {legal.MIN_AGE}" in _text(client, page), page


def test_the_pages_warn_that_some_countries_set_a_higher_age(client):
    t = _text(client, "privacy")
    assert "some countries set a higher age" in t.lower()


def _token(client, phone: str) -> str:
    start = client.post("/api/auth/start", json={"phone": phone}).json()
    r = client.post("/api/auth/verify", json={"phone": phone, "code": start["demo_code"]})
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ---- plain English ---------------------------------------------------------------------------------------------

LAWYER_WORDS = ("notwithstanding", "hereinafter", "hereunder", "thereof", "herein", "pursuant to", "inter alia",
                "mutatis mutandis", "force majeure", "indemnify", "aforementioned", "wheresoever", "bona fide")


@pytest.mark.parametrize("word", LAWYER_WORDS)
def test_the_pages_are_written_in_plain_english(client, word):
    for page in PAGES:
        assert word not in _text(client, page).lower(), f"/legal/{page} uses {word!r}"


def test_the_pages_keep_their_sentences_short(client):
    """A policy nobody can read is a trust problem of its own. Not every sentence can be short, but a page whose
    average sentence runs past 30 words has stopped being plain English."""
    import re

    for page in PAGES:
        prose = re.sub(r"<[^>]+>", " ", client.get(f"/legal/{page}").text.split("<main>", 1)[-1])
        sentences = [s for s in re.split(r"(?<=[.!?]) ", " ".join(prose.split())) if len(s.split()) > 2]
        words = sum(len(s.split()) for s in sentences)
        assert words / len(sentences) <= 30, f"/legal/{page}: {words / len(sentences):.1f} words a sentence"


# ---- the handover ------------------------------------------------------------------------------------------------

def test_the_review_notes_for_the_solicitor_exist():
    """These pages are the best a careful non-lawyer can do. The list of what a solicitor must still check is part
    of the deliverable, not an afterthought — losing it is how the owner ends up paying someone to start from
    nothing."""
    notes = REPO / "docs" / "legal" / "REVIEW-NOTES.md"
    assert notes.is_file(), f"{notes} is missing"
    text = notes.read_text(encoding="utf-8")
    for needle in ("GDPR", "DPDP", "BIPA", "not a lawyer"):
        assert needle in text, needle
