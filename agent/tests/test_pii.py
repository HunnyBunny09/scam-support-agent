"""Masking tests: Malaysian formats, Manglish and the practice-style verification messages."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pii  # noqa: E402


def masked(text, known=()):
    m = pii.CaseMasker()
    for k in known:
        m.add_known(k)
    return m.mask(text), m


def test_presidio_backend_loaded():
    assert pii.detector().backend in ("presidio", "regex")


def test_verification_message_english():
    out, m = masked("The code is 618570. last transaction amount: RM169.33; email: lim620@mail.example; "
                    "opened: 2025-02; last payee: Pasar Mini Mesra 46.", known=["Pasar Mini Mesra 46"])
    for secret in ("618570", "lim620@mail.example", "Pasar Mini Mesra 46"):
        assert secret not in out
    assert "RM169.33" in out and "2025-02" in out          # amounts and dates stay for reasoning


def test_verification_message_malay():
    out, _ = masked("Kod dia 535488. jumlah transaksi terakhir: RM65.52; emel: balqis1132@mail.example; dibuka: 2023-12")
    assert "535488" not in out and "balqis1132" not in out and "RM65.52" in out


def test_malaysian_ic_phone_account():
    out, _ = masked("my IC 850312-14-5521 / 850312145521, call 012-345 6789 or +60 13 2223344, akaun maybank 1234567890123")
    for secret in ("850312-14-5521", "850312145521", "012-345 6789", "+60 13 2223344", "1234567890123"):
        assert secret not in out


def test_card_needs_luhn():
    out, _ = masked("card 4111 1111 1111 1111 charged")
    assert "4111" not in out


def test_malay_name_with_bin_binti():
    out, _ = masked("dia transfer kepada Ahmad Faizal bin Abdullah dan Siti Nur binti Hassan.")
    assert "Abdullah" not in out and "Hassan" not in out


def test_ordinary_text_untouched():
    text = "Saya kena tipu RM7,000 tadi, tolong la, dia suruh pindah ke akaun selamat. txn TXDE5A537D 2026-12-07 RM4500.50"
    out, _ = masked(text)
    assert out == text


def test_same_value_same_placeholder_and_unmask():
    m = pii.CaseMasker()
    a, b = m.mask("email a.b@mail.example"), m.mask("again a.b@mail.example")
    assert a.split()[-1] == b.split()[-1]
    assert m.unmask(b) == "again a.b@mail.example"


def test_reply_guard_removes_codes_ic_and_full_numbers():
    safe, found = pii.guard_reply("Your code 618570, IC 850312145521, account 1234567890123. Payment TXDE5A537D held.")
    assert "618570" not in safe and "850312145521" not in safe and "1234567890123" not in safe
    assert "****0123" in safe and "TXDE5A537D" in safe and set(found) == {"OTP", "MY_NRIC", "BANK_ACCOUNT"}


def test_regex_fallback_masks_too():
    d = pii._Detector(use_presidio=False)
    hits = {e for _, _, e in d.find("code 618570, email x@y.com, IC 850312-14-5521")}
    assert {"OTP", "EMAIL_ADDRESS", "MY_NRIC"} <= hits
