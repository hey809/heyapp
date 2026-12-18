"""Machine-readable zone (ICAO Doc 9303): TD3 passports (2 x 44), TD2 (2 x 36), TD1 ID cards (3 x 30).

Works for any issuing state: the MRZ is the same everywhere. Parsing is tolerant of what OCR does to an MRZ:
  - look-alike characters are corrected BY FIELD TYPE: in digit fields O/Q/D->0, I/L->1, Z->2, S->5, B->8, G->6;
    in letter fields 0->O, 1->I, 2->Z, 5->S, 8->B, 6->G;
  - a document number is letters and digits mixed, so there the check digit decides between the look-alikes;
  - a lost or extra `<` filler shifts a line: the fixed date-sex-date core is located and the line rebuilt around it.
Every check digit is verified (document number, birth date, expiry, optional data on TD3, composite).
`checksums_ok` is True only when ALL of them hold — after corrections, so one wrong digit can't slip through.

Nothing here is stored except: names, issuing state, expiry, the last 4 characters of the document number."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

_VALUES = {**{str(i): i for i in range(10)}, **{chr(65 + i): 10 + i for i in range(26)}, "<": 0}
_TO_DIGIT = str.maketrans("OQDILZSBG", "000112586")
_TO_ALPHA = str.maketrans("0125868", "OIZSBGB")
_AMBIGUOUS = {"O": "0", "0": "O", "Q": "0", "D": "0", "I": "1", "1": "I", "L": "1", "Z": "2", "2": "Z", "S": "5", "5": "S",
              "B": "8", "8": "B", "G": "6", "6": "G"}


def check_digit(s: str) -> int:
    return sum(_VALUES.get(ch, 0) * (7, 3, 1)[i % 3] for i, ch in enumerate(s)) % 10


def _digits(s: str) -> str:
    return s.translate(_TO_DIGIT)


def _alpha(s: str) -> str:
    return s.translate(_TO_ALPHA)


def _ok(field_: str, digit: str) -> bool:
    return digit.isdigit() and check_digit(field_) == int(digit)


@dataclass
class Mrz:
    format: str  # TD1 | TD2 | TD3
    doc_code: str  # P, I, ID, AC, V ...
    country: str  # issuing state, 3 letters (ICAO code; mostly ISO 3166-1 alpha-3, e.g. D = Germany, UTO = specimen)
    nationality: str
    surname: str
    given_names: str
    number_last4: str
    expiry: date | None
    checks: dict = field(default_factory=dict)  # number, birth, expiry, optional, composite -> bool
    lines: list[str] = field(default_factory=list, repr=False)  # corrected lines (never stored)
    birth: date | None = None  # 7.1: compared with the profile's date of birth; not stored
    number: str = field(default="", repr=False)  # 7.1: the whole number, memory only — fingerprinted, never stored

    @property
    def checksums_ok(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    @property
    def name(self) -> str:
        return " ".join(p for p in (self.given_names, self.surname) if p)

    def expiry_state(self, today: date | None = None) -> str:
        if self.expiry is None or not self.checks.get("expiry"):
            return "unknown"
        return "valid" if self.expiry >= (today or date.today()) else "expired"


def clean_line(text: str) -> str:
    """An OCR row -> MRZ alphabet only."""
    t = text.upper().replace("«", "<<").replace("‹", "<").replace("〈", "<").replace("＜", "<")
    return re.sub(r"[^A-Z0-9<]", "", t)


def _date(yymmdd: str, *, expiry: bool, today: date | None = None) -> date | None:
    if not yymmdd.isdigit():
        return None
    today = today or date.today()
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    year = 2000 + yy
    if expiry:
        if year > today.year + 50:
            year -= 100
    elif year > today.year:
        year -= 100
    try:
        return date(year, mm, dd)
    except ValueError:
        return None


def _fix_line1(line1: str, nationality: str) -> str:
    """OCR sometimes loses the filler after the document code ("PUTOERIKSSON" for "P<UTOERIKSSON"), which shifts the
    whole line. Issuing state and nationality are nearly always the same, so the nationality from the other line
    (which is protected by the fixed layout around it) shows where the state code really starts."""
    nat = nationality.strip("<")
    if len(nat) == 3 and len(line1) > 5 and _alpha(line1[2:5]) != nat and _alpha(line1[1:4]) == nat:
        return line1[0] + "<" + line1[1:]
    return line1


def _names(field_: str) -> tuple[str, str]:
    f = _alpha(field_).strip("<")
    # OCR sometimes ends the name field with junk after a long run of fillers: keep what stands before the run
    f = re.split(r"<{4,}", f)[0]
    if "<<" in f:
        sur, given = f.split("<<", 1)
    elif "<" in f:  # the double filler was read as one: which word ends the surname is a guess (the first)
        sur, given = f.split("<", 1)
    else:
        sur, given = f, ""
    tidy = lambda s: re.sub(r"\s+", " ", s.replace("<", " ")).strip()  # noqa: E731
    return tidy(sur), tidy(given)


def _fix_number(number: str, digit: str) -> tuple[str, str, bool]:
    """Document number + its check digit. When the digit doesn't hold, ONE look-alike character may be swapped
    (O/0, I/1, S/5, B/8, Z/2, G/6) to make it hold.
    Limit, stated plainly: a check digit only catches ~9 of 10 random errors, and this repair lowers that for the
    number field (the composite digit can't arbitrate: it weights the number exactly as the number's own digit does).
    That is acceptable because the number decides nothing here — only its last 4 characters are kept, for the
    operator. Dates are pure digits and are never "repaired" beyond the fixed look-alike map."""
    digit = _digits(digit)
    if _ok(number, digit):
        return number, digit, True
    for i, ch in enumerate(number):
        if ch in _AMBIGUOUS:
            cand = number[:i] + _AMBIGUOUS[ch] + number[i + 1:]
            if _ok(cand, digit):
                return cand, digit, True
    return number, digit, False


_CORE = re.compile(r"(\d{6})(\d)([MFX<])(\d{6})(\d)")


def _core(line: str, near: int):
    """The birth-date / sex / expiry block, found on a digit-corrected copy; the match starting nearest `near`."""
    probe = "".join(ch if ch in "MFX<" else _digits(ch) for ch in line)
    # sex must be a letter as read; everything else in the block must be digit-like
    best = None
    i = 0
    while True:
        m = _CORE.search(probe, i)
        if not m:
            break
        if line[m.start(3)] in "MFX<" and (best is None or abs(m.start() - near) < abs(best.start() - near)):
            best = m
        i = m.start() + 1
    return best


def _two_line(line1: str, line2: str, today: date | None) -> Mrz | None:
    """TD3 (44) or TD2 (36). Layout of line 2: number(9) c nationality(3) birth(6) c sex expiry(6) c optional(14|7)
    [c on TD3] composite."""
    m = _core(line2, 13)
    if not m or not 11 <= m.start() <= 15:
        return None
    head, tail = line2[:m.start()], line2[m.end():]
    td3 = len(line2) >= 41 if abs(len(line2) - 44) != abs(len(line2) - 36) else len(tail) > 12
    opt_len = 14 if td3 else 7
    nat = _alpha(head[-3:])
    number = head[:-4].ljust(9, "<")[:9]
    num_digit = head[-4]
    if td3:
        if len(tail) < 2:
            return None
        optional, opt_digit, composite = tail[:-2].ljust(opt_len, "<")[:opt_len], tail[-2], tail[-1]
    else:
        if len(tail) < 1:
            return None
        optional, opt_digit, composite = tail[:-1].ljust(opt_len, "<")[:opt_len], "", tail[-1]
    birth, birth_d, sex, expiry, expiry_d = m.group(1), m.group(2), line2[m.start(3)], m.group(4), m.group(5)
    composite = _digits(composite)
    if td3:
        opt_digit = _digits(opt_digit) if opt_digit != "<" else "<"
    rest_of_body = birth + birth_d + expiry + expiry_d + optional + opt_digit
    number, num_digit, num_ok = _fix_number(number, num_digit)
    checks = {"number": num_ok, "birth": _ok(birth, birth_d), "expiry": _ok(expiry, expiry_d)}
    if td3:
        checks["optional"] = _ok(optional, opt_digit) or (opt_digit == "<" and set(optional) <= {"<"})
    checks["composite"] = _ok(number + num_digit + rest_of_body, composite)
    width = 44 if td3 else 36
    l1 = _fix_line1(line1, nat).ljust(width, "<")[:width]
    surname, given = _names(l1[5:])
    fixed2 = number + num_digit + nat + birth + birth_d + sex + expiry + expiry_d + optional + opt_digit + composite
    return Mrz(format="TD3" if td3 else "TD2", doc_code=_alpha(l1[:2]).strip("<"), country=_alpha(l1[2:5]).strip("<"),
               nationality=nat.strip("<"), surname=surname, given_names=given,
               number_last4=number.strip("<")[-4:], expiry=_date(expiry, expiry=True, today=today), checks=checks, lines=[l1, fixed2],
               birth=_date(birth, expiry=False, today=today), number=number.strip("<"))


def _three_line(line1: str, line2: str, line3: str, today: date | None) -> Mrz | None:
    """TD1. Line 1: code(2) state(3) number(9) c optional(15). Line 2: birth(6) c sex expiry(6) c nationality(3)
    optional(11) composite. Line 3: names."""
    m = _core(line2, 0)
    if not m or m.start() > 2:
        return None
    rest = line2[m.end():]
    if len(rest) < 4:
        return None
    nat, composite = _alpha(rest[:3]), _digits(rest[-1])
    optional2 = rest[3:-1].ljust(11, "<")[:11]
    l1 = _fix_line1(line1, nat).ljust(30, "<")[:30]
    number, num_digit, optional1 = l1[5:14], l1[14], l1[15:30]
    long_number = num_digit == "<" and optional1.strip("<")
    birth, birth_d, sex, expiry, expiry_d = m.group(1), m.group(2), line2[m.start(3)], m.group(4), m.group(5)
    lower = birth + birth_d + expiry + expiry_d + optional2
    if long_number:  # 9303-5 §4.2.2: a longer number continues in the optional field, its check digit comes last
        ext = optional1.split("<", 1)[0]
        full, _, num_ok = _fix_number(number + ext[:-1], ext[-1:])
        shown = full
    else:
        number, num_digit, num_ok = _fix_number(number, num_digit)
        shown = number
    checks = {"number": num_ok, "birth": _ok(birth, birth_d), "expiry": _ok(expiry, expiry_d)}
    upper = l1[5:30] if long_number else number + num_digit + optional1
    checks["composite"] = _ok(upper + lower, composite)
    surname, given = _names(line3)
    return Mrz(format="TD1", doc_code=_alpha(l1[:2]).strip("<"), country=_alpha(l1[2:5]).strip("<"), nationality=nat.strip("<"),
               surname=surname, given_names=given, number_last4=shown.strip("<")[-4:],
               expiry=_date(expiry, expiry=True, today=today), checks=checks,
               lines=[l1, birth + birth_d + sex + expiry + expiry_d + nat + optional2 + composite, line3],
               birth=_date(birth, expiry=False, today=today), number=shown.strip("<"))


def looks_like_mrz(line: str) -> bool:
    return len(line) >= 24 and (line.count("<") >= 3 or bool(_core(line, 0)))


def parse_mrz(text_rows: list[str], today: date | None = None) -> Mrz | None:
    """The best MRZ in these OCR rows (top to bottom), or None. Prefers one whose check digits all hold."""
    rows = [r for r in (clean_line(t) for t in text_rows) if len(r) >= 5]
    found: list[Mrz] = []
    for i, line in enumerate(rows):
        if not looks_like_mrz(line):
            continue
        m = _core(line, 13)
        if m is None:
            continue
        # The digit line anchors the MRZ; its neighbours are taken as they are. (OCR often loses the fillers of the
        # name line, so that line alone may not look like an MRZ line at all.)
        if m.start() <= 2 and 24 <= len(line) <= 34:  # TD1 line 2
            if 0 < i < len(rows) - 1:
                r = _three_line(rows[i - 1], line, rows[i + 1], today)
                if r:
                    found.append(r)
        elif i > 0 and len(line) >= 30:
            r = _two_line(rows[i - 1], line, today)
            if r:
                found.append(r)
    if not found:
        return None
    return max(found, key=lambda z: (z.checksums_ok, sum(z.checks.values())))
