"""Any other ID card or driving licence, by OCR: find the holder's name (and, when printed plainly, the expiry).

7.1: the pipeline reads these documents BY POSITION with `extract_lines` (second half of this file): name, relative,
birth date, issue date, expiry, document number, each taken from the label above / beside it. The row-by-row reader
`extract` below is the 6.0.2 one; the pipeline no longer calls it (it gave an empty table cell its neighbour's date
on a tilted photo), its helpers (labels, boilerplate, name cleaning) are shared.

`extract` — two ways, in this order:
  1. LABELS. "Name", "Surname" / "Given names", "Nom" / "Prénoms", "Apellidos" / "Nombre", "Nachname" / "Vornamen",
     "Cognome" / "Nome", "नाम" ... and the numbered fields of EU-style driving licences ("1." surname, "2." given
     names, "4b." expiry). The value is what follows the label on the row, or the next row.
  0. (6.0.2) PROFILE-GUIDED, used first whenever the profile name is known: every OCR line, every box of a line and
     every pair of neighbouring lines is cleaned of labels and printed boilerplate and compared with the profile
     name; the best one is the name on the ID. Lines about a relative ("S/D/W of", "S/O", "Father's name", "Husband",
     पिता / पति ...) are never the holder: if the profile name is found only there, the check says so.
     Labels and layout below are the fallback when nothing agrees.
  2. LAYOUT. Without a usable label: rows that look like a person's name (2-4 words, letters only, no card
     vocabulary). All of them are candidates; the caller keeps the one that agrees best with the profile name.
     This can't tell the holder's name from another name on the card (a parent, an officer) — the face match is
     what ties the card to the person.
Only Latin-script text is read (the OCR model's limit). Cards printed only in another script give no name -> the
check answers "Couldn't read this ID"."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from anyascii import anyascii as unidecode  # ISC licence (Unidecode itself is GPL: not used)

from .names import NameMatch, match_names

_SUR = r"surname|last name|family name|nom(?: de famille)?|apellidos?|cognome|nachname|familienname|sobrenome|apelido|achternaam|efternamn|etternavn|sukunimi|nazwisko|prijmeni|soyadi?"
_GIVEN = r"given names?|first names?|forenames?|other names?|prenoms?|nombres?|vornamen?|voornamen|fornamn|fornavn|etunimet|imiona|imie|jmeno|adi"
_FULL = r"full name|name of holder|holder'?s name|name|nombre y apellidos|nome|naam|nama(?: lengkap)?|ho va ten|isim|नाम"
# the OCR model often drops the spaces between words ("Givennames/Prenoms"), so spaces in labels are optional
_SUR, _GIVEN, _FULL = (p.replace(" ", r"\s*") for p in (_SUR, _GIVEN, _FULL))
_LABEL = re.compile(rf"(?<![a-z])({_SUR}|{_GIVEN}|{_FULL})(?![a-z])", re.I)
_SUR_RE, _GIVEN_RE = re.compile(rf"(?<![a-z])({_SUR})(?![a-z])", re.I), re.compile(rf"(?<![a-z])({_GIVEN})(?![a-z])", re.I)
# A line about a RELATIVE (never the holder): Indian licences print "S/D/W of", Aadhaar letters "S/O", "C/O" ...
_RELATIVE = re.compile(r"father|mother|husband|spouse|guardian|parent|\bpere\b|\bmere\b|padre|madre|vater|mutter|maiden|birth name|geburtsname"
                       r"|\b[sdwc]\s*[/|\\]\s*[o0]\b|\bs\s*[/| ]?\s*d\s*[/| ]?\s*w\s*(?:of|0f)?(?![a-z])|\b[sdw]{2,3}\s*of\b"
                       r"|\b(?:son|daughter|wife)\b(?:\s*of\b)?|care\s*of|(?:son|daughter|wife)of\b"
                       r"|पिता|पति|माता|अभिभावक", re.I)
_NOT_NAME_LABEL = _RELATIVE
# Printed words that are never part of a holder's name. Tolerant of OCR cutting a word short ("Holder's Signatu").
_BOILER = re.compile(
    r"holder'?s?\s*sign\w*|sign\w*\s*of\s*\w+|signat\w*|sign\.?\b|(issuing|licen[cs]ing)\s*authority|authority|government\s*of\s*\w+|govt\.?\s*of\s*\w+"
    r"|union\s*of\s*india|republic\s*of\s*\w+|driving\s*licen[cs]e|driver'?s?\s*licen[cs]e|licen[cs]e\s*no\.?|transport\s*\w*|motor\s*vehicles?\s*\w*"
    r"|address|blood\s*group|b\.?\s*g\.?\b|date\s*of\s*\w+|valid\w*|\bdob\b|\bdoi\b|\bdoe\b|organ\s*donor|identity\s*card|national\s*\w*\s*card"
    r"|election\s*commission\w*|income\s*tax\s*\w*|permanent\s*account\s*\w*|unique\s*identification\w*|aadhaa?r|\bmale\b|\bfemale\b|\bcov\b"
    r"|class\s*of\s*vehicle\w*|emergency\s*contact\w*|badge\s*no\.?|\bpin\b|invalid\s*carriage|\bmcwg\b|\blmv\b|\bnt\b|\btr\b", re.I)
_EU_FIELD = re.compile(r"^\s*([12])\s*[.:)]\s*(.+)$")
_STOP = set("""republic republique republica government govt state states united union kingdom federal national nacional identity
identite identidad identification card carte tarjeta ausweis personalausweis licence license driving driver drivers permis conduire
conducir fuhrerschein passport passeport date birth naissance nacimiento geburt sex sexe sexo male female nationality
nationalite nacionalidad address adresse direccion valid validity expiry expires expiration issue issued issuing authority
signature firma unterschrift india of the de la el du des und and y department transport ministry interior election
commission voter elector income tax permanent account number class category blood group organ donor height eyes
resident citizen citizenship specimen sample void no none not for holder""".split())
_DATE = re.compile(r"(?<!\d)(\d{1,4})[./\- ](\d{1,2}|[A-Za-z]{3,9})[./\- ](\d{2,4})(?!\d)|(?<!\d)(\d{1,2})\s*([A-Za-z]{3,9})\s*(\d{4})(?!\d)")
# 6.0.2: only a date that is LABELLED as the end of validity can make a card "expired"
_EXPIRY = re.compile(r"date\s*of\s*expir\w*|expir\w*|\bexp\b|\bdoe\b|valid\s*(?:till|until|upto|up\s*to|thru|through|to)\b|validity(?:\s*\(?\s*(?:nt|tr)\s*\)?)?"
                     r"|\b4b\b|gultig\s*bis|valable\s*jusqu\w*|valido\s*hasta|fecha\s*de\s*caducidad|caducidad|vencimiento|validade|scadenza|geldig\s*tot"
                     r"|\bto\s+(?=\d)", re.I)  # "from 02-05-2019 to 01-05-2039": the "to" before a date is an end-of-validity label
_OTHER_DATE = re.compile(r"\bd\.?o\.?b\b|date\s*of\s*birth|birth|\bdoi\b|date\s*of\s*issue|issue\w*|\b4a\b|first\s*issue|valid\s*from", re.I)
_DATE4 = re.compile(r"(?<!\d)(\d{1,2})\s*[./\- ]\s*(\d{1,2})\s*[./\- ]\s*(\d{4})(?!\d)|(?<!\d)(\d{4})\s*[./\-]\s*(\d{1,2})\s*[./\-]\s*(\d{1,2})(?!\d)"
                    r"|(?<!\d)(\d{1,2})\s*[ .\-]?\s*([A-Za-z]{3,9})\s*[ .,\-]?\s*(\d{4})(?!\d)")
_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_DL = re.compile(r"driving\s*licen[cs]e|driver'?s?\s*licen[cs]e|permis\s*de\s*conduire|fuhrerschein|licencia\s*de\s*conducir|carteira\s*nacional\s*de\s*habilitacao|patente\s*di\s*guida|rijbewijs|\bdl\s*no\b", re.I)
_COUNTRIES = [
    ("IND", r"government of india|bharat sarkar|union of india|election commission of india|income tax department"),
    ("GBR", r"united kingdom|\bdvla\b"), ("DEU", r"bundesrepublik deutschland"), ("FRA", r"republique francaise"),
    ("ESP", r"reino de espana|\bespana\b"), ("ITA", r"repubblica italiana"), ("NLD", r"koninkrijk der nederlanden"),
    ("USA", r"united states of america|\busa\b"), ("CAN", r"\bcanada\b"), ("AUS", r"\baustralia\b"), ("BRA", r"republica federativa do brasil"),
    ("MEX", r"estados unidos mexicanos|\bmexico\b"), ("IDN", r"republik indonesia"), ("PAK", r"islamic republic of pakistan"),
    ("BGD", r"people'?s republic of bangladesh"), ("NGA", r"federal republic of nigeria"), ("PHL", r"republic of the philippines|republika ng pilipinas"),
    ("MYS", r"\bmalaysia\b"), ("SGP", r"republic of singapore"), ("ZAF", r"republic of south africa"), ("KEN", r"republic of kenya|jamhuri ya kenya"),
    ("ARE", r"united arab emirates"), ("SAU", r"kingdom of saudi arabia"), ("TUR", r"turkiye cumhuriyeti"), ("NPL", r"government of nepal"),
    ("LKA", r"sri lanka"), ("UTO", r"\butopia\b"),
]


@dataclass
class Card:
    names: list[str] = field(default_factory=list)  # candidates, best guess first
    labelled: bool = False
    # 6.0.2, when a profile name was given: the line that agrees best with it (never a relative's line or boilerplate)
    name: str | None = None
    match: NameMatch | None = None
    relative_only: bool = False  # the profile name was found ONLY on a "S/O", "Father's name", ... line
    doc_hint: str | None = None  # driving_licence | None
    country: str | None = None
    expiry: date | None = None
    expiry_state: str = "unknown"
    # 7.1 (extract_lines): read by position
    issue_date: date | None = None
    dob: date | None = None
    dob_year: int | None = None  # when only the year is printed ("Year of Birth: 1990"), or the year of `dob`
    contradiction: bool = False  # the dates break a sanity rule -> a person looks at it; never "expired"
    number: str | None = field(default=None, repr=False)  # normalised document number: memory only, never stored or logged
    angle: float = 0.0  # estimated tilt of the text, degrees


def name_like(row: str) -> bool:
    row = row.strip(" .,:;-")
    words = re.split(r"[\s,]+", row)
    if not 1 <= len(words) <= 6 or not 2 <= len(row) <= 60 or any(ch.isdigit() for ch in row):
        return False
    plain = [unidecode(w).lower().strip(".'-") for w in words]
    if any(not re.fullmatch(r"[a-z'.\-]+", unidecode(w).lower()) for w in words):
        return False
    return not any(p in _STOP for p in plain) and sum(len(p) for p in plain) >= 3


def _dates(text: str) -> list[list[date]]:
    """Every 4-digit-year date in `text`; each as the list of its possible readings (day-first, and month-first when
    the numbers allow both)."""
    out = []
    for m in _DATE4.finditer(text):
        g = m.groups()
        readings = []
        try:
            if g[0]:
                for d_, m_ in ((int(g[0]), int(g[1])), (int(g[1]), int(g[0]))):
                    try:
                        r = date(int(g[2]), m_, d_)
                        if r not in readings:
                            readings.append(r)
                    except ValueError:
                        pass
            elif g[3]:
                readings.append(date(int(g[3]), int(g[4]), int(g[5])))
            elif g[6] and _MONTHS.get(g[7][:3].lower()):
                readings.append(date(int(g[8]), _MONTHS[g[7][:3].lower()], int(g[6])))
        except ValueError:
            pass
        if readings:
            out.append(readings)
    return out


def find_expiry(plain_rows: list[str], today: date) -> tuple[date | None, str]:
    """(date or None, valid | expired | unknown). Only dates that follow a validity / expiry label count — never a
    birth date, an issue date or a date without a label. Of several (an Indian licence has "Validity (NT)" and
    "Validity (TR)"; the transport one may have lapsed while the licence is fine) the LATEST decides."""
    found: list[list[date]] = []
    for i, row in enumerate(plain_rows):
        for m in _EXPIRY.finditer(row):
            rest = row[m.end():]
            stop = _OTHER_DATE.search(rest)
            ds = _dates(rest[:stop.start()] if stop else rest)
            if not ds and not rest.strip(" :.-()") and i + 1 < len(plain_rows) and not _OTHER_DATE.search(plain_rows[i + 1]):
                ds = _dates(plain_rows[i + 1])[:1]  # label on one row, its date on the next
            found += ds
    if not found:
        return None, "unknown"
    latest = max(found, key=max)
    states = {"valid" if d >= today else "expired" for d in latest}
    if len(states) > 1:
        # Ambiguous: one reading is valid, one expired. For expiry, prefer the future reading
        # (a card valid until 2046 is more likely than one expired in March 2013).
        future = [d for d in latest if d >= today]
        if future:
            return future[0], "valid"
        return None, "unknown"  # day / month order unclear and it matters
    return (latest[0] if len(latest) == 1 else None), states.pop()


def tidy_candidate(text: str) -> str:
    """A row -> what could be a name in it: labels, printed boilerplate, numbers and punctuation taken out."""
    t = unidecode(text.replace("नाम", " "))
    t = _BOILER.sub(" ", t)
    t = _LABEL.sub(" ", t)
    t = re.sub(r"[^A-Za-z.' -]+", " ", t)
    words = [w.strip(".'-") for w in t.split()]
    words = [w for w in words if w and w.lower() not in _STOP]
    out = " ".join(words)
    return out[:40].strip() if sum(len(w) for w in words) >= 3 else ""


def _bare(text: str) -> bool:
    """A relation label with no name after it on the same line ("S/D/W of", "पिता का नाम / Father's Name")."""
    return sum(len(w) for w in tidy_candidate(_RELATIVE.sub(" ", text)).split()) < 4


def _guided(rows: list[str], parts: list[tuple], profile_name: str, card: Card) -> None:
    """6.0.2 profile-guided: every line, every box of a line, every pair of neighbouring lines is tidied and compared
    with the profile name. Lines about a relative are kept apart: a match there is the father's / husband's name."""
    plain = [unidecode(r) for r in rows]
    relative = [bool(_RELATIVE.search(rows[i]) or _RELATIVE.search(plain[i])) for i in range(len(rows))]
    for i, is_rel in enumerate(list(relative)):
        # "S/D/W of" alone on its row: the name it announces is on the next row
        if is_rel and _bare(rows[i]) and i + 1 < len(rows) and not _LABEL.search(plain[i + 1]):
            relative[i + 1] = True
    holder, kin = [], []
    for i, row in enumerate(rows):
        if relative[i]:
            boxes = parts[i] if i < len(parts) and len(parts[i]) > 1 else ()
            # a relative row may still carry the holder's name in ANOTHER box of the same printed line
            own = [b for b in boxes if not _RELATIVE.search(b) and not _RELATIVE.search(unidecode(b))]
            rel_boxes = [b for b in boxes if b not in own] or [row]
            after_label = False
            for b in boxes:  # a box right after a bare relation label is its value
                if b in own and after_label:
                    own.remove(b)
                    rel_boxes.append(b)
                after_label = (b not in own) and _bare(b)
            kin += [tidy_candidate(_RELATIVE.sub(" ", b)) for b in rel_boxes]
            holder += [tidy_candidate(b) for b in own]
            continue
        holder.append(tidy_candidate(row))
        if i < len(parts):
            holder += [tidy_candidate(b) for b in parts[i]]
        if i + 1 < len(rows) and not relative[i + 1]:
            holder.append(tidy_candidate(row + " " + rows[i + 1]))
    rank = {"match": 2, "partial": 1, "mismatch": 0}

    def best(cands):
        top, top_m = None, NameMatch("mismatch", 0.0)
        for c in dict.fromkeys(x for x in cands if x):
            m = match_names(c, profile_name)
            # of equally good lines the shorter is the cleaner one (a join of two rows also "contains" the name)
            if (rank[m.result], m.score, -len(c)) > (rank[top_m.result], top_m.score, -len(top or "")):
                top, top_m = c, m
        return top, top_m

    name, m = best(holder)
    if m.result != "mismatch":
        card.name, card.match = name, m
        return
    _, km = best(kin)
    card.relative_only = km.result == "match"
    card.match = m


def extract(rows: list[str], today: date | None = None, profile_name: str | None = None, parts: list[tuple] | None = None) -> Card:
    today = today or date.today()
    card = Card()
    plain_rows = [unidecode(r) for r in rows]
    whole = " ".join(plain_rows).lower()
    if _DL.search(whole):
        card.doc_hint = "driving_licence"
    for code, pat in _COUNTRIES:
        if re.search(pat, whole):
            card.country = code
            break

    surname = given = full = None
    for i, (row, plain) in enumerate(zip(rows, plain_rows)):
        eu = _EU_FIELD.match(plain)
        if eu and name_like(eu.group(2)) and not _LABEL.search(eu.group(2)):
            if eu.group(1) == "1" and surname is None:
                surname = eu.group(2).strip()
            elif eu.group(1) == "2" and given is None:
                given = eu.group(2).strip()
            continue
        if not _LABEL.search(row) and not _LABEL.search(plain):
            continue
        if _NOT_NAME_LABEL.search(plain) or _NOT_NAME_LABEL.search(row):
            continue
        value = tidy_candidate(row)
        value = value if name_like(value) else ""
        if not value and i + 1 < len(rows) and not _LABEL.search(plain_rows[i + 1]) and not _RELATIVE.search(plain_rows[i + 1]):
            nxt = tidy_candidate(rows[i + 1])
            value = nxt if name_like(nxt) else ""
        if not value:
            continue
        has_sur, has_given = bool(_SUR_RE.search(plain)), bool(_GIVEN_RE.search(plain))
        if has_sur and not has_given and surname is None:
            surname = value
        elif has_given and not has_sur and given is None:
            given = value
        elif full is None:
            full = value
    if surname and given:
        card.names.append(f"{given} {surname}")
    if full:
        card.names.append(full if not (surname and not given) else f"{full} {surname}")
    for lone in (surname, given):
        if lone and not (surname and given):
            card.names.append(lone)
    card.labelled = bool(card.names)
    seen = {n.lower() for n in card.names}
    for row, plain in zip(rows, plain_rows):  # layout candidates, after the labelled ones
        if _RELATIVE.search(plain) or _RELATIVE.search(row) or _LABEL.search(plain) or any(ch.isdigit() for ch in plain):
            continue  # (a row with digits is an address, a number or a date, not a name)
        p = tidy_candidate(row)
        if name_like(p) and len(p.split()) >= 2 and p.lower() not in seen:
            card.names.append(p)
            seen.add(p.lower())

    card.expiry, card.expiry_state = find_expiry(plain_rows, today)
    if profile_name:
        _guided(rows, parts or [], profile_name, card)
    return card


# ---- 7.1: positional reading -------------------------------------------------------------------------------------
# A card is a FORM: a value belongs to the label printed above it or to its left (or in the same box, after the
# label). Reading row by row breaks as soon as the photo is tilted — a table of dates ("Issue Date | Validity (NT) |
# Validity (TR)" over "08-07-2024 | 21-03-2046 | <empty>") comes back as shuffled rows and an empty cell borrows its
# neighbour's date. So: (1) the angle of the text is estimated from the boxes and the boxes are turned upright,
# (2) every box is a label, a value, or a label with its value, (3) values are given to labels by geometry, one
# value per label, one label per value, nearest first. An empty cell stays empty.

import math  # noqa: E402

_NUM_PREFIX = r"(?:\d{1,2}[a-d]?\s*[.)]?\s*)?"  # "4b. ", "3", "4d" in front of a printed label (EU / AAMVA field numbers)
_REL_LABEL = (r"(?:[sdwc]\s*[/|\\]\s*[o0]|[sdw]\s*[/|\\]\s*[sdw](?:\s*[/|\\]\s*[sdw])?|son\s*[/|,]?\s*(?:or\s*)?daughter(?:\s*[/|,]?\s*(?:or\s*)?wife)?|son|daughter|wife|husband)\s*(?:of|0f)?"
              r"|father'?s?\s*(?:name)?|mother'?s?\s*(?:name)?|husband'?s?\s*name|guardian'?s?\s*(?:name)?|spouse'?s?\s*(?:name)?|parent'?s?\s*(?:name)?"
              r"|care\s*of|maiden\s*name|birth\s*name|geburtsname|nom\s*du\s*pere|nombre\s*del\s*padre")
_FIELD_LABELS = [  # first listed wins among matches of equal length
    ("relative", _REL_LABEL),
    ("surname", _SUR), ("given", _GIVEN), ("full", _FULL),
    ("yob", r"year\s*of\s*birth|y\.?o\.?b\.?"),
    ("dob", r"date\s*of\s*birth|birth\s*date|d\.?\s*o\.?\s*b\.?|born(?:\s*on)?|geburtsdatum|geboren(?:\s*am)?|date\s*de\s*naissance|fecha\s*de\s*nacimiento|data\s*di\s*nascita|data\s*de\s*nascimento|geboortedatum"),
    ("issue", r"date\s*of\s*(?:first\s*)?issue|issue\s*date|issued(?:\s*on)?|date\s*issued|d\.?\s*o\.?\s*i\.?|iss|first\s*issue|valid\s*from|date\s*de\s*delivrance|fecha\s*de\s*expedicion"
              r"|ausstellungsdatum|data\s*di\s*rilascio|data\s*de\s*emissao|issue"),
    ("expiry", r"date\s*of\s*expir\w*|expir\w*(?:\s*date)?|exp|d\.?\s*o\.?\s*e\.?|valid\s*(?:till|until|upto|up\s*to|thru|through|to)|validity(?:\s*\(?\s*(?:nt|tr)\s*\)?)?|valid"
               r"|gultig\s*bis|valable\s*jusqu\w*(?:\s*au)?|valido\s*hasta|fecha\s*de\s*caducidad|caducidad|vencimiento|validade|scadenza|geldig\s*tot"),
    ("number", r"(?:d\.?\s*l\.?|driving\s*licen[cs]e|driver'?s?\s*licen[cs]e|licen[cs]e|card|id|identity|document|doc|passport|pan|epic|serial|personal|national\s*id)\s*(?:no|number|num|nr|#)\.?"
               r"|dln|permanent\s*account\s*number(?:\s*card)?|numero(?:\s*de\s*documento)?|no\.|number"),
    ("other", r"address|add|blood\s*group|b\.?\s*g\.?|organ\s*donor|holder'?s?\s*sign\w*|sign\w*\.?(?:\s*(?:of|&)\s*[a-z ]+)?|sex|gender|nationality|place\s*of\s*birth|class(?:\s*of\s*vehicles?)?"
              r"|cov|height|hgt|weight|wgt|eyes|hair|restrictions?|rest|endorsements?|end|issuing\s*authority|authority|badge\s*no\.?|emergency\s*contact\w*(?:\s*no\.?)?|pin|rh|dd"),
]
_FIELD_RES = [(f, re.compile(rf"^\s*{_NUM_PREFIX}(?:{p})(?![a-z])", re.I)) for f, p in _FIELD_LABELS]
# Short words that are a label only with a colon, a number or nothing after them — "Valid 01-01-2030", "Son: ...",
# "PIN: 600001" — because people are also called Son, Pin, Born, Rest ... ("SON HEUNG MIN" is a holder, not a relative).
_WEAK_LABEL = re.compile(r"^\s*(?:son|daughter|wife|husband|father|mother|guardian|spouse|parent|valid|born|issue|issued|number|add|end|rest|pin|dd|rh|class|hair|eyes|sex|exp|iss|id|doc|card|serial|personal)\s+[A-Za-z]", re.I)
_EU_NUMBERED = re.compile(r"^\s*(4[abcd]|[1-9])\s*[.)]\s*(.*)$", re.I)
_EU_FIELDS = {"1": "surname", "2": "given", "3": "dob", "4a": "issue", "4b": "expiry", "5": "number"}
_US_NUMBERED = re.compile(r"^\s*([12])\s?(?=[A-Za-z])(.+)$")
_ANY_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z .'/&()\-]{1,28}?)\s*:\s*(.*)$")  # "OiganQonor:N" — a label we don't know
_SEP = " \t:;.,-\u2013\u2014|=>"  # separators OCR reads between a label and its value (en and em dash as escapes)
_DATE_NUM = re.compile(r"(?<!\d)(\d{1,2})\s*[./\- ]\s*(\d{1,2})\s*[./\- ]\s*(\d{4})(?!\d)")
_DATE_ISO = re.compile(r"(?<!\d)(\d{4})\s*[./\-]\s*(\d{1,2})\s*[./\-]\s*(\d{1,2})(?!\d)")
_DATE_DMON = re.compile(r"(?<!\d)(\d{1,2})\s*[ .\-/]?\s*([A-Za-z]{3,9})\.?\s*[ .,\-/]?\s*(\d{4})(?!\d)")
_DATE_MOND = re.compile(r"(?<![A-Za-z])([A-Za-z]{3,9})\.?\s*(\d{1,2})\s*,?\s*(\d{4})(?!\d)")
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
# document numbers that are recognisable without a label
_IN_DL = re.compile(r"^[A-Z]{2}[0-9O]{2}[A-Z]?[0-9O]{11}$")  # Indian driving licence: state, RTO, (letter), year, 7 digits
_IN_PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_IN_EPIC = re.compile(r"^[A-Z]{3}[0-9]{7}$")
ROW_BELOW = 2.5  # a value sits at most this many line heights under its label
MIN_AGE, MAX_AGE = 13, 120


@dataclass
class _Box:
    text: str
    cx: float
    cy: float
    w: float
    h: float
    label: str | None = None  # field of the label printed in this box
    value: str = ""  # what follows the label in the same box, or the whole text of a value box

    @property
    def x0(self) -> float:
        return self.cx - self.w / 2

    @property
    def x1(self) -> float:
        return self.cx + self.w / 2


def text_angle(lines: list) -> float:
    """Angle of the text rows in degrees, from the boxes alone (image coordinates, y downwards: positive = the rows
    run downhill to the right). Boxes that sit side by side on one printed row line up exactly at the right angle;
    the angle where most pairs of side-by-side boxes line up wins. 0 when nothing can be said."""
    boxes = [(0.5 * (ln.x0 + ln.x1), 0.5 * (ln.y0 + ln.y1), ln.x0, ln.x1, ln.x1 - ln.x0, ln.y1 - ln.y0) for ln in lines if ln.text.strip()]
    heights = sorted(b[5] for b in boxes)
    if len(boxes) < 2:
        return 0.0
    sigma = 0.3 * max(heights[len(heights) // 4], 1.0)  # the lower quartile: a tilted long box is taller than its text
    side = [(b[0] - a[0], b[1] - a[1]) for i, a in enumerate(boxes) for b in boxes[i + 1:] if a[3] <= b[2] or b[3] <= a[2]]

    def score(deg: float) -> float:
        s, c = math.sin(math.radians(deg)), math.cos(math.radians(deg))
        rows_ = sum(math.exp(-(((-dx * s + dy * c) / sigma) ** 2)) for dx, dy in side)
        # the second cue: forms are printed in columns, so the LEFT ends of boxes above one another line up too
        k = c * c - s * s
        left = [cx * c + cy * s - 0.5 * max((bw * c - bh * abs(s)) / k, 0.5 * bw) for cx, cy, _, _, bw, bh in boxes]
        cols = sum(math.exp(-(((left[j] - left[i]) / sigma) ** 2)) for i in range(len(left)) for j in range(i + 1, len(left)))
        return rows_ + 0.35 * cols - 0.002 * abs(deg)  # (OCR box ends are ragged: the column cue counts less)

    # a line of text w wide, tilted by t, has an upright box at least w*sin(t) tall: the flattest box bounds the tilt
    limit = min(15.0, 1.15 * min(math.degrees(math.atan2(ln.y1 - ln.y0, max(ln.x1 - ln.x0, 1e-6))) for ln in lines if ln.text.strip()) + 0.5)
    grid = [g for g in (i * 0.5 for i in range(-30, 31)) if abs(g) <= limit]
    best = max(grid, key=score)
    best = max((best + i * 0.05 for i in range(-10, 11)), key=score)
    return round(best, 2) if score(best) > 0.5 else 0.0  # (nothing lines up at all: leave the boxes as they are)


def _deskew(lines: list, angle: float) -> list[_Box]:
    """Boxes turned upright: centres rotated by -angle, and the true width / height of the text recovered from its
    upright bounding box (a tilted line of text has a bounding box taller than the text)."""
    s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
    k = c * c - s * s
    out = []
    for ln in lines:
        if not ln.text.strip(_SEP):
            continue  # a lone ":" between a label and its value
        bw, bh = ln.x1 - ln.x0, ln.y1 - ln.y0
        cx, cy = 0.5 * (ln.x0 + ln.x1), 0.5 * (ln.y0 + ln.y1)
        w = max((bw * c - bh * abs(s)) / k, 0.5 * bw)
        h = max((bh * c - bw * abs(s)) / k, 0.3 * bh, 1.0)
        out.append(_Box(ln.text.strip(), cx * c + cy * s, -cx * s + cy * c, w, h))
    return out


def _date_readings(text: str) -> list[dict]:
    """Every date in `text` as {"dmy": date, "mdy": date} (a numeric date: whichever orders are possible) or
    {"any": date} (year first, or the month written as a word)."""
    found: list[tuple[int, dict]] = []

    def add(pos: int, **kw) -> None:
        r = {}
        for k_, (y, m, d) in kw.items():
            try:
                r[k_] = date(y, m, d)
            except ValueError:
                pass
        if r:
            found.append((pos, r))

    taken: list[tuple[int, int]] = []
    for m in _DATE_ISO.finditer(text):
        add(m.start(), any=(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        taken.append(m.span())
    for m in _DATE_NUM.finditer(text):
        if any(a < m.end() and m.start() < b for a, b in taken):
            continue
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        add(m.start(), dmy=(y, b, a), mdy=(y, a, b))
    for m in _DATE_DMON.finditer(text):
        mon = _MONTHS.get(m.group(2)[:3].lower())
        if mon:
            add(m.start(), any=(int(m.group(3)), mon, int(m.group(1))))
            taken.append(m.span())
    for m in _DATE_MOND.finditer(text):
        mon = _MONTHS.get(m.group(1)[:3].lower())
        if mon and not any(a < m.end() and m.start() < b for a, b in taken):
            add(m.start(), any=(int(m.group(3)), mon, int(m.group(2))))
    return [r for _, r in sorted(found, key=lambda z: z[0])]


def _squash(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", unidecode(text).upper())


def _number_like(text: str) -> str | None:
    """A document number in `text` (letters and digits, 5-20 long, at least two digits, not a date), normalised."""
    if _date_readings(text):
        return None
    n = _squash(text)
    return n if 5 <= len(n) <= 20 and sum(ch.isdigit() for ch in n) >= 2 else None


def _classify(box: _Box, usa: bool) -> None:
    plain = unidecode(box.text)
    eu = _EU_NUMBERED.match(plain)
    if eu and not _DATE_NUM.fullmatch(plain.strip()):
        box.label, box.value = _EU_FIELDS.get(eu.group(1).lower(), "other"), eu.group(2).strip(_SEP)
        return
    best = None
    for field_, rx in _FIELD_RES:
        m = rx.match(plain)
        if m and (best is None or m.end() > best[1]):
            best = (field_, m.end())
    if best and _WEAK_LABEL.match(plain) and re.fullmatch(r"[A-Za-z]+", plain[:best[1]].strip()) and not plain[best[1]:].lstrip().startswith(":"):
        best = None  # one bare word followed by more words: a value (a name), not a label
    if best:
        box.label, box.value = best[0], plain[best[1]:].strip(_SEP + "()")
        return
    us = _US_NUMBERED.match(plain) if usa else None
    if us and name_like(us.group(2)):
        box.label, box.value = ("surname" if us.group(1) == "1" else "given"), us.group(2).strip()
        return
    unknown = _ANY_LABEL.match(plain)
    if unknown and not any(ch.isdigit() for ch in unknown.group(1)):
        box.label, box.value = "other", unknown.group(2).strip(_SEP)
        return
    box.value = plain.strip(_SEP)


def _fits(field_: str, text: str) -> bool:
    """Can `text` be the value of a `field_` label?"""
    if field_ in ("dob", "issue", "expiry"):
        return bool(_date_readings(text))
    if field_ == "yob":
        return bool(_YEAR.search(text))
    if field_ == "number":
        return _number_like(text) is not None
    if field_ in ("surname", "given", "full", "relative"):
        return name_like(tidy_candidate(text))
    return bool(text)


def _associate(boxes: list[_Box]) -> dict[int, int]:
    """label box index -> value box index. Candidates: the nearest box under a label (overlapping it sideways, at
    most ROW_BELOW line heights down) and the nearest box to its right on the same row — and only if that box is a
    plain value of the right kind. Then nearest first; a value is used once."""
    hs = sorted(b.h for b in boxes)
    line_h = hs[len(hs) // 2] if hs else 1.0
    cands: list[tuple[float, int, int]] = []
    for i, lab in enumerate(boxes):
        if lab.label is None or lab.value:
            continue
        lh = max(line_h, lab.h)
        below, right = None, None
        for j, b in enumerate(boxes):
            if j == i:
                continue
            dy = b.cy - lab.cy
            overlap = min(lab.x1, b.x1) - max(lab.x0, b.x0)
            if 0.35 * lh < dy <= ROW_BELOW * lh and overlap >= 0.3 * min(lab.w, b.w):
                cost = dy / lh + 0.1 * abs(b.x0 - lab.x0) / lh
                if below is None or dy < below[0]:
                    below = (dy, cost, j)
            gap = b.x0 - lab.x1
            if abs(dy) <= 0.6 * max(lab.h, b.h) and gap > -0.5 * lh and b.cx > lab.cx:
                if right is None or gap < right[0]:
                    right = (gap, 0.2 + max(gap, 0.0) / (10 * lh), j)
        for cand in (below, right):
            if cand and boxes[cand[2]].label is None and _fits(lab.label, boxes[cand[2]].value):
                cands.append((cand[1], i, cand[2]))
    out: dict[int, int] = {}
    used: set[int] = set()
    for _, i, j in sorted(cands):
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


def _problems(dob: date | None, issue: date | None, expiry: date | None, today: date) -> list[str]:
    """Sanity rules of the contract. A card that breaks one was misread (or isn't genuine): it goes to a person."""
    out = []
    if dob is not None:
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if not MIN_AGE <= age <= MAX_AGE:
            out.append("age")
    if issue is not None and (issue - today).days > 1:
        out.append("issued in the future")
    if issue is not None and dob is not None and issue <= dob:
        out.append("issued before birth")
    if expiry is not None and issue is not None and expiry <= issue:
        out.append("expires before issue")
    if expiry is not None and dob is not None and expiry <= dob:
        out.append("expires before birth")
    return out


def _pick(readings: list[dict], order: str, latest: bool = False) -> date | None:
    ds = [r.get("any") or r.get(order) or next(iter(r.values())) for r in readings]
    return (max(ds) if latest else min(ds)) if ds else None


def extract_lines(lines: list, today: date | None = None, profile_name: str | None = None) -> Card:
    """The card read by position (7.1). `lines` are the OCR boxes as read (ocr.Line: text + upright bounding box)."""
    today = today or date.today()
    card = Card()
    texts = [ln.text for ln in lines]
    whole = " ".join(unidecode(t) for t in texts).lower()
    if _DL.search(whole) or re.search(r"driving\s*licen[cs]e|driver\s*licen[cs]e", whole):
        card.doc_hint = "driving_licence"
    for code, pat in _COUNTRIES:
        if re.search(pat.replace(" ", r"\s*"), whole):
            card.country = code
            break
    if card.country is None and re.search(r"indian\s*union|govt\.?\s*of\s*india|government\s*of\s*(?:tamil\s*nadu|kerala|karnataka|maharashtra|delhi|gujarat|telangana|andhra\s*pradesh|uttar\s*pradesh|west\s*bengal|punjab|rajasthan)", whole):
        card.country = "IND"

    card.angle = text_angle(lines)
    boxes = _deskew(lines, card.angle)
    for b in boxes:
        _classify(b, usa=card.country == "USA")
    pairs = _associate(boxes)
    taken = set(pairs.values())
    values: dict[str, list[str]] = {}
    for i, b in enumerate(boxes):
        if b.label is None:
            continue
        v = b.value if b.value and _fits(b.label, b.value) else (boxes[pairs[i]].value if i in pairs else "")
        if v:
            values.setdefault(b.label, []).append(v)

    # dates: which way round are they written?
    dated = {f: [r for v in values.get(f, []) for r in _date_readings(v)[:1 if f != "expiry" else 2]] for f in ("dob", "issue", "expiry")}
    every = [r for b in boxes for r in _date_readings(b.value or b.text)]
    forced = {next(iter(r)) for r in every if len(r) == 1 and "any" not in r}

    def read(order: str) -> tuple[date | None, date | None, date | None]:
        return _pick(dated["dob"], order), _pick(dated["issue"], order), _pick(dated["expiry"], order, latest=True)

    if len(forced) == 1:
        order = forced.pop()  # a date on the card that only reads one way ("06/15/2005") settles it for all
    elif card.country == "USA":
        order = "mdy"
    else:  # every date reads both ways: the reading that makes sense wins, day-first if both (or neither) do
        order = "mdy" if _problems(*read("dmy"), today) and not _problems(*read("mdy"), today) else "dmy"
    dob, issue, expiry = read(order)
    card.dob, card.issue_date = dob, issue
    for v in values.get("yob", []) + ([] if dob else values.get("dob", [])):
        y = _YEAR.search(v)
        if y and card.dob_year is None and dob is None:
            card.dob_year = int(y.group(1))
    if dob is not None:
        card.dob_year = dob.year
    problems = _problems(dob, issue, expiry, today)
    card.contradiction = bool(problems)
    if problems:
        card.expiry, card.expiry_state = None, "unknown"  # never "expired" from dates that contradict each other
        if "age" in problems:
            card.dob = None
    elif expiry is not None:
        card.expiry, card.expiry_state = expiry, ("valid" if expiry >= today else "expired")

    # document number: next to a number label, else a recognisable pattern anywhere on the card
    for v in values.get("number", []):
        card.number = card.number or _number_like(v)
    if card.number is None:
        for b in boxes:
            n = _squash(b.value or b.text)
            if _IN_DL.match(n) or _IN_PAN.match(n) or (_IN_EPIC.match(n) and card.country == "IND"):
                card.number = n
                break
    if card.number and card.country is None and (_IN_DL.match(card.number) and card.doc_hint == "driving_licence" or _IN_PAN.match(card.number)):
        card.country = "IND"

    # the holder's name: the value of the name label(s); a relative's value is never the holder
    def names_of(field_: str) -> list[str]:
        return [t for t in (tidy_candidate(v) for v in values.get(field_, [])) if name_like(t)]

    surname, given, full = names_of("surname")[:1], names_of("given")[:1], names_of("full")[:1]
    if surname and given:
        card.names.append(f"{given[0]} {surname[0]}")
    card.names += full
    if not (surname and given):
        card.names += surname + given
    card.labelled = bool(card.names)
    kin = names_of("relative")
    loose = []  # text nobody claimed: possible names when the card has no usable name label
    for i, b in enumerate(boxes):
        if b.label is None and i not in taken and not any(ch.isdigit() for ch in b.value):
            t = tidy_candidate(b.value)
            if name_like(t) and not _RELATIVE.search(b.value):
                loose.append(t)
    seen = {n.lower() for n in card.names}
    card.names += [t for t in dict.fromkeys(loose) if len(t.split()) >= 2 and t.lower() not in seen]
    if profile_name:
        rank = {"match": 2, "partial": 1, "mismatch": 0}

        def best(cands: list[str]) -> tuple[str | None, NameMatch]:
            top, top_m = None, NameMatch("mismatch", 0.0)
            for c_ in dict.fromkeys(x for x in cands if x):
                m = match_names(c_, profile_name)
                if (rank[m.result], m.score, -len(c_)) > (rank[top_m.result], top_m.score, -len(top or "")):
                    top, top_m = c_, m
            return top, top_m

        labelled = card.names[:len(card.names) - len([t for t in dict.fromkeys(loose) if len(t.split()) >= 2 and t.lower() not in seen])]
        name, m = best(labelled)
        if m.result == "mismatch":  # no name label, or it was misread: any unclaimed line (never a relative's)
            name, m = best(loose + [f"{a} {b}" for a, b in zip(loose, loose[1:])])
        if m.result != "mismatch":
            card.name, card.match = name, m
        else:
            card.match = m
            card.relative_only = best(kin)[1].result == "match"
    return card
