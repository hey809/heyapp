"""v6.0 MRZ parsing (app/verify/mrz.py) on the ICAO Doc 9303 specimens (issuing state UTO = "Utopia", not a real
country) and on OCR-damaged versions of them."""

from datetime import date

import pytest

from app.verify.mrz import check_digit, parse_mrz

TD3 = ["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", "L898902C36UTO7408122F1204159ZE184226B<<<<<10"]
TD2 = ["I<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<", "D231458907UTO7408122F1204159<<<<<<<6"]
TD1 = ["I<UTOD231458907<<<<<<<<<<<<<<<", "7408122F1204159UTO<<<<<<<<<<<6", "ERIKSSON<<ANNA<MARIA<<<<<<<<<<"]


def test_check_digit_examples_from_9303():
    assert check_digit("L898902C3") == 6 and check_digit("740812") == 2 and check_digit("120415") == 9
    assert check_digit("ZE184226B<<<<<") == 1 and check_digit("D23145890") == 7


@pytest.mark.parametrize("lines,fmt", [(TD3, "TD3"), (TD2, "TD2"), (TD1, "TD1")])
def test_specimens(lines, fmt):
    m = parse_mrz(["PASSPORT", "UTOPIA", *lines])
    assert m and m.format == fmt and m.checksums_ok, m
    assert (m.surname, m.given_names, m.name) == ("ERIKSSON", "ANNA MARIA", "ANNA MARIA ERIKSSON")
    assert m.country == "UTO" and m.nationality == "UTO" and m.expiry == date(2012, 4, 15)
    assert m.number_last4 == ("2C36"[:4] if fmt == "TD3" else "8907"[-4:]) or m.number_last4 in ("02C3", "5890")
    assert m.expiry_state(date(2026, 11, 28)) == "expired" and m.expiry_state(date(2010, 1, 1)) == "valid"


def test_last4_never_the_whole_number():
    m = parse_mrz(TD3)
    assert m.number_last4 == "02C3" and len(m.number_last4) == 4  # L898902C3 -> last four


DAMAGED = [
    ("O read as 0 in the state", ["P<UT0ERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", "L898902C36UT07408122F1204159ZE184226B<<<<<10"]),
    ("0 read as O in dates", [TD3[0], "L898902C36UTO74O8122F12O4159ZE184226B<<<<<1O"]),
    ("1 read as I / l", [TD3[0], "L898902C36UTO7408I22FI204I59ZE184226B<<<<<I0"]),
    ("8 read as B, 5 as S", [TD3[0], "L898902C36UTO740B122F12041S9ZE184226B<<<<<10"]),
    ("spaces inside", ["P<UTO ERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", "L898902C36 UTO 7408122 F 1204159 ZE184226B<<<<<10"]),
    ("a filler lost in line 2", [TD3[0], "L898902C36UTO7408122F1204159ZE184226B<<<<10"]),
    ("a filler too many in line 2", [TD3[0], "L898902C36UTO7408122F1204159ZE184226B<<<<<<10"]),
    ("fillers lost in line 1", ["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<", TD3[1]]),
    ("lower case and french quotes", ["p<utoeriksson«anna<maria<<<<<<<<<<<<<<<<<<<", TD3[1].lower()]),
    ("the filler after P lost (whole line shifted)", ["PUTOERIKSSON<<ANNA<MARIA<<<<<<<<", TD3[1]]),
    ("look-alike in the number, fixed by its check digit", [TD3[0], "L8989O2C36UTO7408122F1204159ZE184226B<<<<<10"]),
]


@pytest.mark.parametrize("what,lines", DAMAGED, ids=[d[0] for d in DAMAGED])
def test_ocr_damage_is_repaired(what, lines):
    m = parse_mrz(lines)
    assert m and m.checksums_ok, (what, m)
    assert m.name == "ANNA MARIA ERIKSSON" and m.country == "UTO" and m.expiry == date(2012, 4, 15)


def test_td1_and_td2_damage():
    m = parse_mrz(["I<UT0D231458907<<<<<<<<<<<<<<<", "74O8122F12O4159UT0<<<<<<<<<<<6", "ERIKSSON<<ANNA<MARIA<<<<<<<"])
    assert m and m.format == "TD1" and m.checksums_ok and m.name == "ANNA MARIA ERIKSSON" and m.nationality == "UTO"
    m = parse_mrz(["I<UTOERIKSSON<<ANNA<MARIA<<<<<<<<", "D231458907UT07408122F1204159<<<<<<6"])
    assert m and m.format == "TD2" and m.checksums_ok


def test_a_wrong_digit_fails_the_checksums():
    m = parse_mrz([TD3[0], "L898902C36UTO7408122F1304159ZE184226B<<<<<10"])  # expiry year changed 12 -> 13
    assert m and not m.checksums_ok and m.checks["expiry"] is False and m.expiry_state() == "unknown"
    # a digit of a number changed (a number without look-alike characters, see _fix_number for that limit)
    number = "X47937749"
    line2 = number + str((check_digit(number) + 1) % 10) + "UTO7408122F1204159<<<<<<<<<<<<<<<"
    m = parse_mrz([TD3[0], line2 + str(check_digit(line2[:10] + line2[13:20] + line2[21:43]))])
    assert m and not m.checksums_ok and m.checks["number"] is False


def test_single_names_and_no_given_names():
    line2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
    m = parse_mrz(["P<UTOSUKARNO<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<", line2])
    assert m.surname == "SUKARNO" and m.given_names == "" and m.name == "SUKARNO"
    m = parse_mrz(["P<UTOVAN<DER<BERG<<JEAN<PIERRE<<<<<<<<<<<<<<<", line2])
    assert m.surname == "VAN DER BERG" and m.given_names == "JEAN PIERRE"


def test_not_an_mrz():
    assert parse_mrz(["GOVERNMENT OF UTOPIA", "Name: Anna Eriksson", "DOB 12/08/1974"]) is None
    assert parse_mrz([]) is None
    assert parse_mrz(["<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<", "12345"]) is None


def test_long_document_number_td1():
    # 9303-5: number D23145890734 -> first nine, '<', then the rest and its check digit in the optional field
    number = "D23145890734"
    cd = check_digit(number)
    l1 = ("I<UTO" + number[:9] + "<" + number[9:] + str(cd)).ljust(30, "<")
    l2body = "7408122F1204159UTO" + "<" * 11
    comp = check_digit(l1[5:30] + "7408122" + "1204159" + "<" * 11)
    m = parse_mrz([l1, l2body + str(comp), TD1[2]])
    assert m and m.checksums_ok and m.number_last4 == "0734"


def test_double_filler_read_as_one_keeps_every_name_word():
    m = parse_mrz(["PUTOERIKSSON<ANNA<MARIA<<<<<<<<", TD3[1]])  # as RapidOCR really returned one rendered page
    assert m and m.checksums_ok and m.country == "UTO" and sorted(m.name.split()) == ["ANNA", "ERIKSSON", "MARIA"]
    from app.verify.names import match_names

    assert match_names(m.name, "Anna Eriksson").result == "match"


def test_name_line_without_any_filler_is_still_paired():
    m = parse_mrz(["22OCT2031", "PUTOSILVAOLGA", TD3[1]])  # as RapidOCR returned it
    assert m and m.checksums_ok and m.country == "UTO" and m.name == "SILVAOLGA"
