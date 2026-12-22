"""7.3 C (VERIFY-CONTRACT.md §7.3 C): only IDs that carry a date of birth.

A birth date the server cannot read is now a RETRY ("take a sharper photo"), not an auto-verify: this deliberately
reverses the 7.2 rule `dob_unread -> verified` (tests/test_verify_72_decide.py, §0d of VERIFICATION.md), because
identity recovery (§7.3 D) is decided on the birth date. `pan` is no longer an accepted `doc_type`.

The engine tests use the same stand-ins as test_verify_72_decide.py; the API tests use the stand-in pipeline of
test_verify_api.py (each test says what the models "read").
"""
from test_verify_71_api import _enrolled, _me  # noqa: F401
from test_verify_72_decide import apply, boxes, read  # noqa: F401
from test_verify_api import _id, _id_result, _nobody_else_enrolled, _state, fake  # noqa: F401  (fixtures)

from app.verify import decide, pipeline

DOB_UNREAD = "We couldn't read the date of birth on this ID. Take a sharper photo of the whole card."
NOT_ACCEPTED = "This ID isn't accepted"


def full(**kw) -> dict:
    sig = decide.signals(name="match", face=0.61, face_found=True, integrity="labelled", expiry="valid",
                         dob="match", number=True, sharpness=500.0, contradiction=False)
    sig.update(kw)
    return sig


# ---- the engine ----------------------------------------------------------------------------------------------

def test_the_contract_reason_is_one_string_in_one_place():
    assert decide.DOB_UNREAD == DOB_UNREAD


def test_a_birth_date_that_could_not_be_read_is_a_retry_not_a_verification():
    """The 7.2 rule, reversed: this card is otherwise perfect and still does not verify."""
    d = decide.decide(full(dob="unknown"))
    assert (d.status, d.reason) == ("retry", DOB_UNREAD)
    assert d.why["signals"]["dob"] == "unknown" and "date of birth" in d.why["rule"]
    assert d.why["total"] == decide.decide(full(dob="unchecked")).why["total"]  # the score itself is unchanged


def test_a_card_in_the_review_band_with_no_readable_birth_date_is_a_retry_too():
    """Nothing can be verified without a birth date, so there is nothing for an operator to decide either."""
    # day 4: a partial name is a failure of its own now, so the weakest card that still reaches a decision is a
    # matching name with a face just over the floor on an unlabelled read
    sig = full(face=0.31, integrity="guess", expiry="unknown", number=False, sharpness=40.0)
    assert decide.decide(dict(sig, dob="unchecked")).status == "verified"
    assert decide.decide(dict(sig, dob="unknown")).status == "retry"
    assert decide.decide(dict(full(), dup_face=True, dob="unknown")).status == "retry"  # before a duplicate face


def test_a_birth_date_not_yet_compared_is_still_no_evidence():
    """"unchecked" is the pipeline's own state before the router compares the date with the profile. It must not be
    read as "unreadable", or every card would come back as a retry from the document check itself."""
    d = decide.decide(full(dob="unchecked"))
    assert (d.status, d.reason) == ("verified", None)


def test_every_hard_fail_still_wins_over_an_unreadable_birth_date():
    for key, value, reason in (("expiry", "expired", "This ID has expired"), ("name", "mismatch", decide.NAME_REASON),
                               ("name", "partial", decide.NAME_PARTIAL_REASON),
                               ("face", 0.1, decide.FACE_REASON), ("id_taken", True, "This ID is already linked to another account"),
                               ("relative_only", True, pipeline.RELATIVE_REASON)):
        d = decide.decide(full(dob="unknown", **{key: value}))
        assert (d.status, d.reason) == ("failed", reason), key


def test_a_card_with_nothing_on_it_asks_for_the_photo_again():
    """Day 4: the name must match, so a card on which no name could be read is a retry ("take a sharper photo"),
    before anything is said about its birth date; a partial name read on it is a failure on the name."""
    sig = decide.signals(name="unreadable", face=None, face_found=False, integrity="guess", expiry="unknown",
                         dob="unknown", number=False, sharpness=40.0)
    d = decide.decide(sig)
    assert (d.status, d.reason) == ("retry", decide.NAME_UNREAD) and d.why["total"] < decide.REVIEW_FLOOR
    d = decide.decide(dict(sig, name="partial"))
    assert (d.status, d.reason) == ("failed", decide.NAME_PARTIAL_REASON)


def test_an_agreeing_birth_date_still_verifies():
    assert decide.decide(full(dob="match")).status == "verified"


def test_the_identity_rules_alone_also_ask_for_a_sharper_photo(read):
    """A result with no recorded breakdown (an older stand-in) goes through the identity rules only; the new rule
    has to be there too, or the API would still verify a card whose birth date was never read."""
    res = read(boxes("dl_in_tn_straight"))
    res.detail["why"] = {}  # as if the document check recorded no score
    apply(res, "unknown")
    assert (res.status, res.reason) == ("retry", DOB_UNREAD)


def test_a_real_card_whose_birth_date_rows_are_missing_is_a_retry(read):
    """The same fixture the eval uses for its `dob_unread` set: every row read except the birth date."""
    full_card = boxes("dl_in_tn_straight")
    without = [b for b in full_card if not all(part in b.text.replace(" ", "") for part in ("15", "06", "2005"))]
    assert len(without) < len(full_card)
    res = read(without)
    apply(res, "unknown")
    assert (res.status, res.reason) == ("retry", DOB_UNREAD)
    res = read(full_card)
    apply(res, "match")
    assert res.status == "verified"


# ---- the API -------------------------------------------------------------------------------------------------

def test_an_unreadable_birth_date_asks_for_a_sharper_photo(client, fake):
    h = _enrolled(client, fake, "+917310000001")
    fake.id = _id_result(dob=None)
    out = _id(client, h).json()
    assert (out["status"], out["reason"], out["dob_match"]) == ("retry", DOB_UNREAD, {"result": "unknown"})
    assert _me(client, h)["id_verified"] is False
    st = _state(client, h)
    assert (st.id_status, st.review_blob, st.doc_fingerprint) == ("none", None, None)  # nothing was stored
    assert client.get("/api/verify/status", headers=h).json()["id"] == "none"
    # the person photographs the card properly and the date reads
    fake.id = _id_result()
    assert _id(client, h).json()["status"] == "verified"


def test_the_sharper_photo_retry_does_not_cost_an_attempt(client, fake):
    """It is a photo-quality retry, like "Photo is blurry": it must not use up one of the five ID attempts."""
    h = _enrolled(client, fake, "+917310000002")
    fake.id = _id_result(dob=None)
    for _ in range(3):
        assert _id(client, h).json()["status"] == "retry"
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5


def test_an_aadhaar_with_no_readable_year_of_birth_is_a_retry(client, fake):
    h = _enrolled(client, fake, "+917310000003")
    fake.id = _id_result(dob=None, dob_year=None, doc_type="aadhaar", country="IND", mrz=None)
    out = _id(client, h, "aadhaar").json()
    assert (out["status"], out["reason"]) == ("retry", DOB_UNREAD)


def test_a_verified_person_keeps_their_badge_when_the_next_card_has_no_readable_date(client, fake):
    h = _enrolled(client, fake, "+917310000004")
    fake.id = _id_result(doc_fingerprint="7a" * 32)
    assert _id(client, h).json()["status"] == "verified"
    fake.id = _id_result(dob=None, doc_fingerprint="7b" * 32, doc_type="driving_licence")
    assert _id(client, h).json()["status"] == "retry"
    st = _state(client, h)
    assert (st.id_status, st.doc_fingerprint, st.doc_type) == ("verified", "7a" * 32, "passport")
    assert _me(client, h)["id_verified"] is True


# ---- PAN is gone ---------------------------------------------------------------------------------------------

def test_pan_is_not_an_accepted_doc_type(client, fake):
    h = _enrolled(client, fake, "+917310000010")
    fake.id = _id_result()
    r = _id(client, h, "pan")
    assert r.status_code == 422 and r.json()["detail"] == NOT_ACCEPTED, r.text
    assert not any(c[0] == "id" for c in fake.calls)  # the card was never read
    assert client.get("/api/verify/status", headers=h).json()["attempts_left"] == 5  # and it cost no attempt


def test_the_accepted_doc_types_are_the_ones_in_the_contract(client, fake):
    assert pipeline.DOC_TYPES == ("auto", "aadhaar", "passport", "national_id", "driving_licence")
    h = _enrolled(client, fake, "+917310000011")
    for doc_type in pipeline.DOC_TYPES:
        fake.id = _id_result(doc_type="passport" if doc_type == "auto" else doc_type)
        assert _id(client, h, doc_type).status_code == 200, doc_type
    h2 = _enrolled(client, fake, "+917310000012")  # a person of their own: the five above used up today's attempts
    for bad in ("pan", "voter_id", "PASSPORT", "auto "):
        r = _id(client, h2, bad)
        assert (r.status_code, r.json()["detail"]) == (422, NOT_ACCEPTED), bad
    assert _id(client, h2, "").status_code == 200  # an empty doc_type has always meant "auto"
