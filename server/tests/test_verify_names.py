"""v6.0 name matching (app/verify/names.py): the name on the ID vs the name typed in the profile."""

import pytest

from app.verify.names import clean, match_names, tokens

M, P, X = "match", "partial", "mismatch"

CASES = [
    # --- plain, case, order ---
    ("ANNA MARIA ERIKSSON", "Anna Maria Eriksson", M),
    ("ERIKSSON<<ANNA<MARIA", "Anna Maria Eriksson", M),          # MRZ: surname first, fillers
    ("ERIKSSON ANNA MARIA", "anna eriksson", M),                 # middle name left out of the profile
    ("Eriksson, Anna Maria", "Maria Eriksson", M),
    ("SMITH JOHN", "John Smith", M),
    ("John Smith", "JOHN  SMITH ", M),
    ("RAMESH KUMAR SHARMA", "Ramesh Sharma", M),
    ("RAMESH KUMAR SHARMA", "Sharma Ramesh Kumar", M),
    # --- accents / diacritics ---
    ("JOSE ANGEL GARCIA LOPEZ", "José Ángel García López", M),
    ("MUELLER<<HANS", "Hans Müller", M),                         # MRZ transliteration ü -> UE
    ("Müller Hans", "Hans Muller", M),
    ("SOEREN KIERKEGAARD", "Søren Kierkegaard", M),
    ("AASE BJOERNSTAD", "Åse Bjørnstad", M),
    ("STRASSER FRANZ", "Franz Straßer", M),
    ("NGUYEN VAN ANH", "Nguyễn Văn Anh", M),
    ("LUKASZ KOWALSKI", "Łukasz Kowalski", M),
    ("FRANCOIS LEFEVRE", "François Lefèvre", M),
    ("ZOE CHLOE BRONTE", "Zoë Brontë", M),
    ("DVORAK ANTONIN", "Antonín Dvořák", M),
    ("ISIK CAGLAR", "Işık Çağlar", M),
    # --- honorifics, punctuation, hyphens, apostrophes ---
    ("Shri Ramesh Kumar", "Ramesh Kumar", M),
    ("Smt. Sunita Devi", "Sunita Devi", M),
    ("Dr. Jane O'Brien", "Jane OBrien", M),
    ("MARY-JANE WATSON", "Mary Jane Watson", M),
    ("MARYJANE WATSON", "Mary-Jane Watson", M),
    ("JEAN<PIERRE<<DUPONT", "Jean-Pierre Dupont", M),
    ("Mr John A. Smith Jr.", "John Smith", M),
    ("Ramesh Kumar S/O Suresh Kumar", "Ramesh Kumar", M),        # relation line cut off
    # --- run-together names ---
    ("ABDULRAHMAN ALSAUD", "Abdul Rahman Al Saud", M),
    ("ABDUL RAHMAN KHAN", "Abdulrahman Khan", M),
    ("RAMKUMAR IYER", "Ram Kumar Iyer", M),
    ("DELA CRUZ JUAN", "Juan Delacruz", M),
    ("WANG<<XIAOMING", "Wang Xiao Ming", M),
    ("SILVAOLGA", "Olga Silva", M),                              # MRZ read without any filler

    ("VANDERBERG PETER", "Peter van der Berg", M),
    # --- transliteration variants ---
    ("MOHAMMED IQBAL", "Muhammad Iqbal", M),
    ("MOHAMED SALAH", "Mohammad Salah", M),
    ("MD RAFIQUL ISLAM", "Mohammed Rafiqul Islam", M),
    ("MOHD FAIZAL", "Mohammed Faisal", M),
    ("CHAUDHARY AMIT", "Amit Chowdhury", M),
    ("SUNITHA REDDY", "Sunita Reddy", M),
    ("LAKSHMI NARAYANAN", "Laxmi Narayanan", M),
    ("SRINIVASAN VENKATESH", "Shrinivasan Venkatesh", M),
    ("KATHERINE JOHNSON", "Catherine Johnson", M),
    ("HUSSEIN ALI", "Husain Ali", M),
    ("YUSUF OSMAN", "Yousef Osman", M),
    ("DEEPAK GUPTA", "Dipak Gupta", M),
    ("POOJA MEHTA", "Puja Mehta", M),
    ("VIKRAM SETHI", "Wikram Sethi", M),
    ("TCHAIKOVSKY PYOTR", "Pyotr Tchaikovski", M),
    ("PHILIP STEPHENSON", "Filip Stephenson", M),
    # --- other scripts (transliterated, best effort) ---
    ("IVAN PETROV", "Иван Петров", M),
    ("OLGA SOKOLOVA", "Ольга Соколова", M),
    ("WANG XIAOMING", "王小明", M),
    ("RAMESH KUMAR", "रमेश कुमार", M),
    ("GEORGIOS PAPADOPOULOS", "Γεώργιος Παπαδόπουλος", M),
    ("TANAKA HIROSHI", "タナカ ヒロシ", M),
    # --- OCR slips in long names ---
    ("ERIKSS0N ANNA".replace("0", "o"), "Anna Eriksson", M),
    ("VENKATARAMAN SUBRAMANLAN", "Venkataraman Subramanian", M),  # I read as L
    ("CHRISTOPHER ALEXANDFR", "Christopher Alexander", M),
    # --- 6.0.2: what OCR does to small print (spaces lost, look-alike letters), optional initials ---
    ("Jeromefelixraur", "Jerome Felixraj R", M),                 # a real Indian licence as RapidOCR read it
    ("JEROMEFELIXRAJR", "Jerome Felixraj R", M),
    ("JEROME FELIXRAJ", "Jerome Felixraj R", M),                 # the licence leaves the initial out
    ("JEROME FELIXRAJ R", "Jerome Felixraj", M),                 # the profile leaves it out
    ("R JEROME FELIXRAJ", "Jerome Felixraj R", M),
    ("RAMESHKUMARSHARMA", "Ramesh Kumar Sharma", M),
    ("RAMESHKUNARSHARMA", "Ramesh Kumar Sharma", M),             # one wrong letter in 17
    ("VENKATARAMANSUBRAMANIAN", "Subramanian Venkataraman", M),  # other order, no spaces
    ("JERORNEFELIXRAJ", "Jerome Felixraj", M),                   # m read as rn
    # --- single names ---
    ("SUKARNO", "Sukarno", M),
    ("Ramesh", "RAMESH", M),
    # --- partial: a human should look ---
    ("ANNA MARIA ERIKSSON", "Anna", P),                          # only a given name typed
    ("ANNA MARIA ERIKSSON", "A. Eriksson", P),                   # initial instead of the name
    ("SUBRAMANIAN RAMANATHAN", "S Ramanathan", P),
    ("ANNA ERIKSSON", "Anna Eriksson Svensson", P),              # profile has a name the ID doesn't
    ("RAMESH", "Ramesh Kumar", P),                               # ID carries one name only
    ("ANNA MARIA ERIKSSON", "Anna Maria Svensson", P),           # married name?
    ("ANNA MARIA ERIKSSON", "Anna K. Eriksson", P),              # initial that isn't on the ID
    ("PRIYA SHARMA", "Priya", P),
    # --- mismatch ---
    ("JOHN SMITH", "John Brown", X),
    ("ANNA ERIKSSON", "Maria Svensson", X),
    ("MARIA GARCIA", "Mario Garcia", X),                         # one letter, another person
    ("RAVI KUMAR", "Rani Kumar", X),
    ("ANNA ERIKSSON", "Erik Annasson", X),
    ("RAMESH KUMAR", "Suresh Kumar", X),
    ("MOHAMMED IQBAL", "Ahmed Iqbal", X),
    ("LI WEI", "Li Na", X),
    ("JOHN SMITH", "", X),
    ("", "John Smith", X),
    ("<<<<<<", "John Smith", X),
    ("WANG FANG", "Zhang Wei", X),
    ("PETER PARKER", "Parker Posey", X),
    # --- 6.0.2: the OCR tolerance must not let other people in ---
    ("ARULDASFELIXRAJ", "Jerome Felixraj R", X),                 # the father, spaces lost
    ("Arul Das Felixraj", "Jerome Felixraj R", X),
    ("RAMESHKUMAR", "Suresh Kumar", X),
    ("SURESHKUMARSHARMA", "Ramesh Kumar Sharma", X),
    ("JEROMEFELIXRAJ", "Jerome Francis", X),
    ("Holder's Signature", "Jerome Felixraj R", X),
    ("Licensing Authority", "Jerome Felixraj R", X),
    ("JOHNSMITHSON", "John Smith", X),
]


@pytest.mark.parametrize("id_name,profile,want", CASES)
def test_name_matching(id_name, profile, want):
    m = match_names(id_name, profile)
    assert m.result == want, (id_name, profile, m)
    assert 0.0 <= m.score <= 1.0
    if want == M:
        assert m.score >= 0.85
    if want == X:
        assert m.score <= 0.55


def test_there_are_enough_cases():
    assert len(CASES) >= 60
    assert sum(1 for c in CASES if any(ord(ch) > 127 for ch in c[0] + c[1])) >= 15  # non-English names


def test_symmetric_for_same_token_count():
    for a, b in (("Anna Eriksson", "ERIKSSON ANNA"), ("John Smith", "John Brown"), ("Mohammed Iqbal", "Muhammad Iqbal")):
        assert match_names(a, b).result == match_names(b, a).result


def test_tokens_and_clean():
    assert tokens("Dr. José-María O'BRIEN<<") == ["jose", "maria", "obrien"]
    assert tokens("Smt. SUNITA DEVI W/O RAM LAL") == ["sunita", "devi"]
    assert clean("ERIKSSON<<ANNA<MARIA<<<") == "Eriksson Anna Maria"
    assert clean("  ") == ""
