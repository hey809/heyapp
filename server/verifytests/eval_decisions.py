"""The DECISION, measured (7.2 scoring, 7.3 rules): of cards that are genuine, how many are decided automatically, and of cards that are
not, how many are wrongly waved through.

    python verifytests/eval_decisions.py [--draws 20] [--out decisions.json]

The reading itself (OCR, the face model) is NOT measured here — eval_documents.py and test_tn_tilted_e2e.py do that
with the real models. Here the reading is replaced by the layout fixtures in tests/fixtures (OCR boxes of real card
layouts, made-up people) and by a face score drawn from the distribution eval_documents.py measured on LFW card
portraits, so that only the decision rules vary. Everything after the reading is the real code, including the
identity rules the router applies (duplicate document, birth date, same face on another account).

Sets, each of them a LAB set (see VERIFICATION.md §"what these numbers are not"):
  genuine/portrait      every genuine layout, a portrait found, face score drawn from the genuine LFW distribution
  genuine/no_portrait   the same, but no face found anywhere on the card
  genuine/dob_unread    the same, with the birth-date rows removed from the reading (a very common OCR miss).
                        7.3 C answers every one of these with a RETRY ("take a sharper photo"): see §0d.
  genuine/aadhaar_ocr   an Aadhaar card read by OCR with NO UIDAI certificate to check the signature against
  genuine/contradiction the Tamil-Nadu fixture whose validity date reads BEFORE its issue date (a misread digit)
  bad/impostor_face     face score drawn from the LFW different-person distribution
  bad/wrong_name        somebody else's profile name
  bad/expired           the expired licence fixture
  bad/dob_mismatch      the profile's birth date is a year off
  bad/duplicate_doc     the document is already another account's ID
The column headed 7.3 is the rules in the code right now; the one headed 7.1 is the old gate chain, replayed from
the same reading. Writes results/decisions.json (--out to compare a baseline with a change). Two other files are kept beside it:
results/decisions_71_baseline.json, measured by running this script against the 7.1 code itself, and
results/decisions_replaycheck.json, the same 8 draws through the 7.2 code — the replayed 7.1 column of the second
reproduces the first exactly (45.6 % verified / 54.4 % review of genuine cards), which is what makes the replayed
7.1 column trustworthy. Both were made with `--draws 8 --fallback`."""

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import _common  # noqa: F401
import numpy as np

from app.verify import aadhaar, face, ocr, pipeline
from app.verify.ocr import Line

CURRENT = "7.3"  # the rule set in the code right now; "7.1" is the gate chain, replayed for comparison
DRAWS = int(sys.argv[sys.argv.index("--draws") + 1]) if "--draws" in sys.argv else 20
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "decisions.json"
FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
TODAY = date(2026, 12, 3)
TEMPLATE = np.ones(128, np.float32) / np.sqrt(128)
EXPIRED, CONTRADICTION = "dl_in_tn_expired", "dl_in_tn_contradiction"
# measured card-portrait scores (eval_documents.py §3, LFW); the fallback is the recorded 5/50/95 percentiles
FALLBACK_SCORES = {"genuine": [0.407, 0.5, 0.56, 0.635, 0.7, 0.75, 0.813], "impostor_face": [-0.047, 0.05, 0.107, 0.18, 0.255]}


def measured_scores() -> tuple[dict, str]:
    if "--fallback" in sys.argv:  # to compare a run with an older one made before the real scores were measured
        return FALLBACK_SCORES, "FALLBACK percentiles (asked for with --fallback)"
    p = _common.RESULTS / "documents.json"
    if p.is_file():
        raw = json.loads(p.read_text()).get("id_check_end_to_end", {}).get("face_score_raw")
        if raw:
            return raw, "measured on LFW by eval_documents.py"
    return FALLBACK_SCORES, "FALLBACK percentiles (run eval_documents.py with LFW for the real distribution)"


SCORES, SCORES_NOTE = measured_scores()


def probe(target: float) -> np.ndarray:
    """A unit vector whose cosine with TEMPLATE is `target` (the ID portrait the face model would have produced)."""
    u = np.zeros(128, np.float32)
    u[0], u[1] = 1.0, -1.0
    u -= float(np.dot(u, TEMPLATE)) * TEMPLATE
    u /= np.linalg.norm(u)
    c = float(np.clip(target, -1.0, 1.0))
    v = c * TEMPLATE + np.sqrt(max(0.0, 1 - c * c)) * u
    return (v / np.linalg.norm(v)).astype(np.float32)


TILTED = "dl_in_tn_tilted"  # the owner's own licence layout, photographed at an angle: no "expect" block of its own
TILTED_PROFILE, TILTED_DOB = "Arun Prakash K", date(2005, 6, 15)


def fixtures() -> dict[str, dict]:
    out = {}
    for p in sorted(FIX.glob("*.json")):
        d = json.loads(p.read_text())
        if p.stem == TILTED:
            d = dict(d, profile=TILTED_PROFILE, expect={"dob": TILTED_DOB.isoformat()})
        if d.get("profile"):
            out[p.stem] = d
    return out


def lines_of(data: dict, drop_dob: bool = False) -> list[Line]:
    dob = data.get("expect", {}).get("dob")
    parts = dob and [dob[8:10], dob[5:7], dob[:4]]
    out = []
    for t, x0, y0, x1, y1 in data["lines"]:
        if drop_dob and parts and all(s in t.replace(" ", "") for s in parts):
            continue
        out.append(Line(t, 0.9, x0, y0, x1, y1, (t,)))
    return out


AADHAAR_FULL = [Line("Government of India", 0.9, 300, 30, 700, 60), Line("Asha Test Kumari", 0.9, 300, 150, 560, 180),
                Line("DOB : 12-08-1974", 0.9, 300, 200, 600, 230), Line("Female", 0.9, 300, 250, 390, 280),
                Line("9999 1234 4321", 0.9, 320, 420, 640, 460)]
AADHAAR_YOB = [Line("Government of India", 0.9, 300, 30, 700, 60), Line("Ravi Test Kumar", 0.9, 300, 150, 560, 180),
               Line("Year of Birth : 1990", 0.9, 300, 200, 600, 230), Line("Male", 0.9, 300, 250, 370, 280),
               Line("9999 1234 4321", 0.9, 320, 420, 640, 460)]
AADHAAR = {"aadhaar_ocr_dob": (AADHAAR_FULL, "Asha Test Kumari", date(1974, 8, 12)),
           "aadhaar_ocr_yob": (AADHAAR_YOB, "Ravi Test Kumar", date(1990, 6, 7))}  # year-only card: the year must match


# ---- the pipeline with the camera, the OCR model and the face model stood in for ---------------------------------

class Patch:
    """Minimal stand-ins, set up once (this script is not a pytest run, so no monkeypatch fixture)."""

    def __init__(self):
        self.lines: list[Line] = []
        self.emb: np.ndarray | None = TEMPLATE
        img = np.zeros((800, 1280, 3), np.uint8)
        face.decode_image = lambda data, side=2000: img
        ocr.sharpness = lambda im: 500.0
        ocr.crop_card = lambda im: (im, False, False)
        ocr.read_lines = lambda im: list(self.lines)
        aadhaar.read_qr = lambda im: []
        face.best_face_embedding = lambda im, min_px=36: (self.emb, 60.0)
        if hasattr(face, "portrait_retry"):  # 7.2 A.4: the retry must not conjure a face the stand-in didn't find
            face.portrait_retry = lambda im: (self.emb, 60.0)


P = Patch()
HARD_71 = ("expired", "relatives_name", "name_mismatch", "face_mismatch")  # the four the 7.1 chain also failed on


def run(lines, profile, face_score=None, doc_type="auto"):
    P.lines = lines
    P.emb = None if face_score is None else probe(face_score)
    return pipeline.run_id(b"jpeg", None, doc_type, profile, TEMPLATE, TODAY)


def decide_now(res, born, id_taken=False, twins=False) -> tuple[str, str | None, str]:
    """The engine as it stands (7.2 scoring + the 7.3 rules), with the three facts the database holds — what
    app/routers/verify.py does. 7.3 C: a birth date that could not be read comes back as a RETRY."""
    from app.verify import decide  # noqa: PLC0415

    d = decide.with_identity(res, born, id_taken=id_taken, dup_face=twins)
    return d.status, d.reason, str(d.why.get("rule"))


def decide_71(res, born, id_taken=False, twins=False) -> tuple[str, str | None, str]:
    """The 7.1 gate chain, replayed from the SAME reading, so the two rule sets are compared on identical input.
    This is pipeline.run_id step 5 of 7.1 followed by the 7.1 identity rules in the router, verbatim:

        expired / relative's name / name mismatch / face < REVIEW_ID  -> failed  (the engine still hard-fails these)
        name match AND face match AND strong source AND no contradiction -> verified, else review
        then: duplicate document -> failed; dob mismatch -> failed; dob unknown or same face elsewhere -> review
    """
    from app.routers.verify import DOB_MISMATCH, ID_TAKEN  # noqa: PLC0415

    hard = (res.detail.get("why") or {}).get("hard_fail")
    if hard in HARD_71:
        return "failed", res.reason, f"7.1 hard fail: {hard}"
    if res.status == "retry":
        return res.status, res.reason, "7.1: nothing readable"
    strong_source = (res.doc_type != "aadhaar") or res.aadhaar_signature is True
    ok = (res.name_match.result == "match" and res.face_result == "match" and strong_source
          and not res.detail.get("contradiction"))
    outcome, reason, rule = ("verified", None, "7.1 gates: all four held") if ok else ("review", None, _gate(res))
    if id_taken:
        return "failed", ID_TAKEN, "7.1: duplicate document"
    if born == "mismatch":
        return "failed", DOB_MISMATCH, "7.1: birth date differs"
    if born == "unknown":
        return "review", None, "7.1 gate: birth date not readable"
    if twins:
        return "review", None, "7.1: same face on another account"
    return outcome, reason, rule


def _gate(res) -> str:
    """Which of the 7.1 gates sent this card to a human."""
    if res.name_match.result != "match":
        return f"7.1 gate: name {res.name_match.result}"
    if res.face_result != "match":
        return "7.1 gate: no portrait found" if res.face_result == "no_face" else "7.1 gate: face below 0.40"
    if res.doc_type == "aadhaar" and res.aadhaar_signature is not True:
        return "7.1 gate: Aadhaar without a signed QR"
    if res.detail.get("contradiction"):
        return "7.1 gate: dates contradict"
    return "7.1 gate: catch-all review"


# ---- the sets ----------------------------------------------------------------------------------------------------

def band(score: float | None) -> str:
    if score is None:
        return "no_face"
    from app.verify.face import MATCH_ID, REVIEW_ID  # noqa: PLC0415

    return "strong" if score >= 0.50 else ("match" if score >= MATCH_ID else ("weak" if score >= REVIEW_ID else "below_review"))


def draw(kind: str, i: int) -> float:
    pool = SCORES[kind]
    return float(pool[(i * 7 + 3) % len(pool)])  # deterministic walk through the measured scores


def main() -> dict:
    from app.routers.verify import dob_match  # noqa: PLC0415

    fx = fixtures()
    genuine = {k: v for k, v in fx.items() if k not in (EXPIRED, CONTRADICTION)}
    sets: dict[str, dict[str, Counter]] = {}
    reasons: dict[str, dict[str, Counter]] = {}
    bands: dict[str, Counter] = {}

    def case(set_name, lines, profile, profile_dob, score, **kw):
        res = run(lines, profile, score)
        born = dob_match(res, profile_dob)
        for version, fn in (("7.1", decide_71), (CURRENT, decide_now)):
            outcome, _reason, rule = fn(res, born, **kw)
            sets.setdefault(set_name, {}).setdefault(version, Counter())[outcome] += 1
            reasons.setdefault(set_name, {}).setdefault(version, Counter())[f"{outcome}: {rule}"] += 1
            if version == CURRENT:
                bands.setdefault(set_name, Counter())[f"{band(score)} -> {outcome}"] += 1

    for name, data in genuine.items():
        dob = date.fromisoformat(data["expect"]["dob"]) if data.get("expect", {}).get("dob") else TILTED_DOB
        for i in range(DRAWS):
            case("genuine/portrait", lines_of(data), data["profile"], dob, draw("genuine", i))
            case("genuine/dob_unread", lines_of(data, drop_dob=True), data["profile"], dob, draw("genuine", i))
            case("bad/impostor_face", lines_of(data), data["profile"], dob, draw("impostor_face", i))
        case("genuine/no_portrait", lines_of(data), data["profile"], dob, None)
        for i in range(max(1, DRAWS // 4)):
            case("bad/wrong_name", lines_of(data), "Zebedee Quux", dob, draw("genuine", i))
            case("bad/dob_mismatch", lines_of(data), data["profile"], date(dob.year - 1, dob.month, dob.day), draw("genuine", i))
            case("bad/duplicate_doc", lines_of(data), data["profile"], dob, draw("genuine", i), id_taken=True)

    for key, (lines, profile, dob) in AADHAAR.items():
        for i in range(DRAWS):
            case("genuine/aadhaar_ocr", lines, profile, dob, draw("genuine", i))
    data = fx[CONTRADICTION]
    for i in range(DRAWS):
        case("genuine/contradiction", lines_of(data), data["profile"], date(2005, 6, 15), draw("genuine", i))
    data = fx[EXPIRED]
    for i in range(DRAWS):
        case("bad/expired", lines_of(data), data["profile"], date(1984, 6, 15), draw("genuine", i))

    def split(c: Counter) -> dict:
        n = sum(c.values())
        p = lambda k: round(100.0 * c.get(k, 0) / n, 1) if n else 0.0  # noqa: E731
        return {"n": n, "verified_pct": p("verified"), "review_pct": p("review"), "failed_pct": p("failed"),
                "retry_pct": p("retry"), "outcomes": dict(c)}

    pooled = {v: Counter() for v in ("7.1", CURRENT)}
    readable = {v: Counter() for v in ("7.1", CURRENT)}  # 7.3 C: the same, without the set whose birth date is unreadable
    for k, per in sets.items():
        if k.startswith("genuine/"):
            for v, c in per.items():
                pooled[v].update(c)
                if k != "genuine/dob_unread":
                    readable[v].update(c)
    out = {
        "note": "LAB set: the layout fixtures of tests/fixtures read as OCR boxes, with a face score drawn from the "
                "LFW card-portrait distribution. Not real cards, and no reading error of its own. See the module text.",
        "face_scores": SCORES_NOTE, "draws_per_fixture": DRAWS, "today": str(TODAY),
        "genuine_layouts": sorted(genuine),
        "pooled_genuine": {v: split(c) for v, c in pooled.items()},
        "pooled_genuine_with_a_readable_birth_date": {v: split(c) for v, c in readable.items()},
        "sets": {},
    }
    for k in sorted(sets):
        out["sets"][k] = {v: split(c) for v, c in sets[k].items()}
        out["sets"][k][f"why_{CURRENT}"] = dict(reasons[k][CURRENT].most_common())
        out["sets"][k]["why_7.1"] = dict(reasons[k]["7.1"].most_common())
        out["sets"][k][f"by_face_band_{CURRENT}"] = dict(bands[k].most_common())
    return out


if __name__ == "__main__":
    result = main()
    (_common.RESULTS / OUT).write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))
    print()
    head = "verified/review/failed/retry"
    print(f'{"":34s} {"n":>5s}   {"7.1 " + head:>33s}   {CURRENT + " " + head:>33s}')
    rows = ["pooled genuine", "pooled genuine, dob readable", *result["sets"]]
    for k in rows:
        per = (result["pooled_genuine"] if k == "pooled genuine" else
               result["pooled_genuine_with_a_readable_birth_date"] if k.startswith("pooled genuine,") else result["sets"][k])
        a, b = per["7.1"], per[CURRENT]
        f = lambda x: f'{x["verified_pct"]:7.1f}% {x["review_pct"]:7.1f}% {x["failed_pct"]:7.1f}% {x["retry_pct"]:6.1f}%'  # noqa: E731
        print(f'{k:34s} {a["n"]:5d}   {f(a):>33s}   {f(b):>33s}')
