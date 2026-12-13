"""Step-up verification parsing (A1), done in code only: the code and answers never go to the model or the log.
Parses the one-time code and the four answers from what the customer typed, in English or Malay."""
import re
from dataclasses import dataclass, field

MONTHS = {"jan": 1, "januari": 1, "january": 1, "feb": 2, "februari": 2, "february": 2, "mac": 3, "mar": 3, "march": 3,
          "apr": 4, "april": 4, "mei": 5, "may": 5, "jun": 6, "june": 6, "jul": 7, "julai": 7, "july": 7, "ogos": 8,
          "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "okt": 10, "oct": 10, "oktober": 10,
          "october": 10, "nov": 11, "november": 11, "dis": 12, "dec": 12, "disember": 12, "december": 12}

STOP = r"(?=\s*(?:;|\n|,\s*(?:email|emel|open|dibuka|bulan|last|terakhir|jumlah|amount|payee|penerima|code|kod)\b|\.\s|\.$|$))"


@dataclass
class Parsed:
    otp: str = None
    answers: dict = field(default_factory=dict)


def parse(text):
    text = text or ""
    p = Parsed()
    code = re.search(r"(?:code|kod|otp|tac)\D{0,15}?(\d{4,8})\b", text, re.I) or re.search(r"(?<![\d.,])(\d{6})(?![\d.,]\d)", text)
    if code:
        p.otp = code.group(1)
    email = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text)
    if email:
        p.answers["email"] = email.group(0)
    month = re.search(r"\b(20\d\d)[-/](0?[1-9]|1[0-2])\b", text) or None
    if month:
        p.answers["open_month"] = f"{month.group(1)}-{int(month.group(2)):02d}"
    else:
        m = re.search(r"\b(0?[1-9]|1[0-2])[-/](20\d\d)\b", text)
        if m:
            p.answers["open_month"] = f"{m.group(2)}-{int(m.group(1)):02d}"
        else:
            m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(20\d\d)\b", text)
            if m and m.group(1).lower() in MONTHS:
                p.answers["open_month"] = f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}"
    amount = re.search(r"(?:last\s+transaction|last\s+amount|amount|transaksi\s+terakhir|jumlah)[^\dR]{0,25}RM\s?([\d,]+(?:\.\d{1,2})?)", text, re.I)
    if not amount:
        all_amounts = re.findall(r"RM\s?([\d,]+(?:\.\d{1,2})?)", text, re.I)
        if len(all_amounts) == 1 and (p.otp or len(p.answers) >= 1):
            amount = re.search(r"RM\s?([\d,]+(?:\.\d{1,2})?)", text, re.I)
    if amount:
        p.answers["last_amount"] = amount.group(1).replace(",", "")
    label = r"(?:last\s+payee|last\s+person\s+(?:i\s+)?paid|paid\s+to|penerima\s+terakhir|penerima|bayar\s+kepada)\s*(?:is|ialah|:|-)?\s*"
    masked_name = re.search(label + r"([^;\n]+?\.\.)(?=\s|;|$)", text, re.I)    # a masked name such as "Kavitha a.."
    payee = masked_name or re.search(r"(?:last\s+payee|last\s+person\s+(?:i\s+)?paid|paid\s+to|penerima\s+terakhir|penerima|bayar\s+kepada)\s*(?:is|ialah|:|-)?\s*(.+?)" + STOP,
                      text, re.I)
    if payee:
        value = payee.group(1).strip(" :;'\"")
        if not value.endswith(".."):                     # keep a masked name like "Kavitha a.." as typed
            value = value.rstrip(".")
        if 2 <= len(value) <= 80:
            p.answers["last_payee"] = value
    return p


def looks_like_verification(parsed):
    return bool(parsed.otp) or len(parsed.answers) >= 2
