"""Does the name on the ID match the name the person typed?

Robust to case, accents (transliterated with anyascii), order (surname first / last), middle names, initials, honorifics, hyphens,
MRZ fillers (`<`), run-together names ("Abdul Rahman" / "ABDULRAHMAN") and common transliteration variants
(Mohammed / Muhammad, Chaudhary / Chowdhury, Müller / MUELLER, Sunita / Sunitha).

Result:
  match     every name the person typed is on the ID (the ID may carry extra middle names), at least two names agree
            (or both are a single name that agrees)
  partial   some agreement but not enough to be sure: only one name agrees, an initial instead of a name, the profile
            has a name the ID doesn't -> a human looks (status "review")
  mismatch  different person, as far as names can tell
`score` (0..1) is informative; the result is decided by the rules above, not by a score cut-off.

Names in other scripts are transliterated with anyascii first, which is rough (Arabic loses its vowels, Chinese
becomes toneless pinyin, Indic scripts lose inherent vowels, Japanese long vowels come out as "ou"/"uu"): expect
"partial" or "mismatch" more often there, i.e. more operator reviews."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations

from anyascii import anyascii as unidecode  # ISC licence (Unidecode itself is GPL: not used)

HONORIFICS = {
    "mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sir", "madam", "mme", "mlle", "sr", "sra", "srta", "don", "dona",
    "herr", "frau", "shri", "shree", "sri", "smt", "shrimati", "kumari", "km", "kum", "selvi", "thiru", "tmt", "janab",
    "haji", "hajji", "eng", "er", "adv", "capt", "col", "maj", "lt", "rev", "fr", "jr", "snr", "ii", "iii",
}
ABBREVIATIONS = {"md": "mohammed", "mohd": "mohammed", "mhd": "mohammed", "muhd": "mohammed", "mohamad": "mohammed"}
_RELATION = re.compile(r"\b(?:[sdwc]\s*/\s*o|son of|daughter of|wife of|care of)\b.*$", re.I)
_VOWELS = set("aeiouy")


@dataclass
class NameMatch:
    result: str  # match | partial | mismatch
    score: float

    def as_dict(self, profile_name: str) -> dict:
        return {"result": self.result, "score": round(self.score, 3), "profile_name": profile_name}


def tokens(name: str) -> list[str]:
    """'Dr. José-María O'BRIEN<<' -> ['jose', 'maria', 'obrien']"""
    s = unicodedata.normalize("NFKC", name or "")
    s = _RELATION.sub("", s.replace("<", " "))
    s = unidecode(s).lower().replace("'", "").replace("`", "")
    out = []
    for t in re.split(r"[^a-z]+", s):
        if not t or t in HONORIFICS:
            continue
        out.append(ABBREVIATIONS.get(t, t))
    return out


def clean(name: str) -> str:
    """A tidy display form of a name read from a document: 'ERIKSSON<<ANNA<MARIA' -> 'Eriksson Anna Maria'."""
    s = re.sub(r"\s+", " ", re.sub(r"[<_|]+", " ", name or "")).strip(" .,:;-/'")
    return " ".join(w[:1].upper() + w[1:].lower() for w in s.split(" ")) if s else ""


@lru_cache(maxsize=4096)
def _light(t: str) -> str:
    """Spelling-variant normal form: digraphs reduced, doubles collapsed."""
    t = re.sub(r"(?<=[aeiou])w", "", t)  # chOWdhury
    for a, b in (("ph", "f"), ("ck", "k"), ("ee", "i"), ("oo", "u"), ("ou", "u"), ("aa", "a"), ("ie", "i"), ("ey", "i"),
                 ("ue", "u"), ("oe", "o"), ("ae", "a"), ("y", "i"), ("w", "v"), ("q", "k"), ("z", "s"), ("x", "ks")):
        t = t.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", t)


@lru_cache(maxsize=4096)
def _skeleton(t: str) -> str:
    """Consonant skeleton: 'chowdhury' and 'chaudhary' -> 'Cdr'."""
    t = re.sub(r"(?<=[aeiou])w", "", t)
    t = _light(t).replace("ch", "C").replace("c", "k")
    t = "".join(ch for ch in t if ch not in _VOWELS and ch != "h")
    return re.sub(r"(.)\1+", r"\1", t)


def _ending(t: str) -> str:
    t = _light(t).rstrip("h")
    if not t or t[-1] not in _VOWELS:
        return "c"
    return {"a": "a", "i": "i", "e": "e", "o": "o", "u": "u"}.get(t[-1], "v")


def _lev(a: str, b: str, vowel_swap: float = 1.0) -> float:
    """Edit distance; swapping one vowel for another costs `vowel_swap` (0.5 when judging transliterations)."""
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            sub = 0 if ca == cb else (vowel_swap if ca in _VOWELS and cb in _VOWELS else 1)
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub))
        prev = cur
    return prev[-1]


def _jaro_winkler(a: str, b: str) -> float:
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    window = max(la, lb) // 2 - 1
    ma, mb = [False] * la, [False] * lb
    m = 0
    for i in range(la):
        for j in range(max(0, i - window), min(lb, i + window + 1)):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                m += 1
                break
    if not m:
        return 0.0
    k = t = 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            t += a[i] != b[k]
            k += 1
    jaro = (m / la + m / lb + (m - t / 2) / m) / 3
    prefix = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * 0.1 * (1 - jaro)


STRONG = 0.88   # two tokens are "the same name"
INITIAL = 0.6   # 'a' vs 'anna'


@lru_cache(maxsize=8192)
def token_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if len(a) == 1 or len(b) == 1:
        return INITIAL if a[0] == b[0] else 0.0
    la, lb = _light(a), _light(b)
    if la == lb:
        return 0.96
    if la[0] == lb[0] and _skeleton(a) == _skeleton(b) and len(_skeleton(a)) >= 2:
        ha, hb = la[0] + la[1:].replace("h", ""), lb[0] + lb[1:].replace("h", "")  # sh/s, th/t, dh/d ... count as the same
        ratio = max(1 - _lev(ha, hb, 0.5) / max(len(ha), len(hb)), 1 - _lev(la, lb, 0.5) / max(len(la), len(lb)))
        no_vowels = not (set(la) & _VOWELS) or not (set(lb) & _VOWELS)  # abjad transliteration: 'mhmd'
        if (ratio >= 0.72 and _ending(a) == _ending(b)) or (no_vowels and len(_skeleton(a)) >= 3):
            return 0.93
    d = _lev(la, lb)
    longest = max(len(la), len(lb))
    if (d <= 1 and longest >= 6) or (d <= 2 and longest >= 10):  # an OCR slip or a typo in a long name
        return 0.9
    return min(0.8, _jaro_winkler(la, lb))


def _merge_runs(a: list[str], b: list[str]) -> list[str]:
    """Join neighbours in `a` when the joined word is one token of `b`: ['abdul','rahman'] vs ['abdulrahman']."""
    out, i = [], 0
    while i < len(a):
        merged = False
        for span in (2, 3):
            if i + span <= len(a):
                # any order: an MRZ read without its fillers gives "SILVAOLGA" for "Olga Silva"
                joined = next((j for j in ("".join(p) for p in permutations(a[i:i + span])) if any(len(t) > 3 and token_sim(j, t) >= 0.93 for t in b)), None)
                if joined and not any(token_sim(x, t) >= STRONG for x in a[i:i + span] for t in b if len(x) > 1):
                    out.append(joined)
                    i += span
                    merged = True
                    break
        if not merged:
            out.append(a[i])
            i += 1
    return out


def match_names(id_name: str, profile_name: str) -> NameMatch:
    a, b = tokens(id_name), tokens(profile_name)  # a = ID, b = profile
    if not a or not b:
        return NameMatch("mismatch", 0.0)
    a, b = _merge_runs(a, b), _merge_runs(b, a)
    pairs = sorted(((token_sim(x, y), i, j) for i, x in enumerate(a) for j, y in enumerate(b)), reverse=True)
    used_a, used_b, strong, initials, total = set(), set(), 0, 0, 0.0
    for sim, i, j in pairs:
        if sim < INITIAL or i in used_a or j in used_b:
            continue
        if sim >= STRONG:
            strong += 1
        elif sim == INITIAL:
            initials += 1
        else:
            continue  # a weak look-alike is not a match
        used_a.add(i)
        used_b.add(j)
        total += sim
    free_a, free_b = len(a) - len(used_a), len(b) - len(used_b)
    score = max(0.0, min(1.0, 0.7 * total / len(b) + 0.3 * total / len(a)))
    # 6.0.2: a lone initial is optional ("Jerome Felixraj R" on a licence that prints "JEROME FELIXRAJ") — unless the
    # other side has a full name left over that it could contradict ("Anna K. Eriksson" vs "Anna Maria Eriksson")
    if free_b and not free_a and all(len(b[j]) == 1 for j in range(len(b)) if j not in used_b):
        free_b = 0
    result = _decide(strong, free_a, free_b, len(a), len(b), score)
    if result.result != "match" and _squashed_match(a, b):
        return NameMatch("match", 0.88)
    return result


_CONFUSED = [set("ijlu"), set("ao"), set("ce"), set("hn"), set("vy")]  # letters OCR swaps on small print


def _ocr_distance(a: str, b: str) -> float:
    """Edit distance where swapping look-alike letters costs 0.4."""
    prev = [float(j) for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        cur = [float(i)]
        for j, cb in enumerate(b, 1):
            sub = 0.0 if ca == cb else (0.4 if any(ca in g and cb in g for g in _CONFUSED) else 1.0)
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub))
        prev = cur
    return prev[-1]


def _squashed_match(a: list[str], b: list[str]) -> bool:
    """OCR often loses the spaces of a name ("Jeromefelixraur" for "JEROME FELIXRAJ R") and swaps a look-alike letter
    or two. When the word boundaries of the two names differ, compare them with the spaces taken out: about one
    slip per 7 letters is allowed. Lone initials may be missing on either side. Not used when both names have the
    same number of words — there a changed letter means a different name ("Maria" / "Mario", "Ravi" / "Rani")."""
    full = lambda t: [x for x in t if len(x) > 1]  # noqa: E731
    if len(full(a)) == len(full(b)) or len(b) > 5:
        return False
    norm = lambda x: x.replace("rn", "m")  # noqa: E731
    ids = {norm("".join(a)), norm("".join(full(a)))}
    for perm in permutations(b):
        for variant in ("".join(perm), "".join(full(list(perm)))):
            v = norm(variant)
            for i in ids:
                if min(len(i), len(v)) >= 8 and abs(len(i) - len(v)) <= 2 and _ocr_distance(i, v) <= max(len(i), len(v)) / 7:
                    return True
    return False


def respace(id_name: str, profile_name: str) -> str:
    """'Jeromefelixraur' read without spaces -> 'Jerome Felixrau R' (cut where the profile name's words end), for
    display only. Returns the name unchanged when the lengths don't line up."""
    a, b = tokens(id_name), tokens(profile_name)
    if len(a) != 1 or len(b) < 2 or len(a[0]) != sum(len(t) for t in b):
        return id_name
    out, i = [], 0
    for t in b:
        out.append(a[0][i:i + len(t)])
        i += len(t)
    return " ".join(out)


def _decide(strong: int, free_a: int, free_b: int, len_a: int, len_b: int, score: float) -> NameMatch:
    a, b = [None] * len_a, [None] * len_b
    if strong == 0:
        return NameMatch("mismatch", min(score, 0.4))
    if free_b == 0 and (strong >= 2 or (len(a) == 1 and len(b) == 1)):
        # initials are fine next to two full names ("Anna M. Eriksson" on an ID reading "Anna Maria Eriksson")
        return NameMatch("match", max(score, 0.85))
    if strong == 1 and free_a and free_b:
        return NameMatch("mismatch", min(score, 0.55))  # "John Smith" vs "John Brown"
    return NameMatch("partial", min(max(score, 0.5), 0.84))


def best_match(candidates: list[str], profile_name: str) -> tuple[str | None, NameMatch]:
    """Of several names read from a document, the one that agrees best with the profile (first wins a tie)."""
    order = {"match": 2, "partial": 1, "mismatch": 0}
    best, best_m = None, NameMatch("mismatch", 0.0)
    for c in candidates:
        m = match_names(c, profile_name)
        if best is None or (order[m.result], m.score) > (order[best_m.result], best_m.score):
            best, best_m = c, m
    return best, best_m
