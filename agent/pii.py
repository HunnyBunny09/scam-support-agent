"""Personal-data masking (NFR-04, FR-24).

Three jobs:
  1. CaseMasker.mask(text)   customer text -> text safe to send to the model. The same value gets the same
                             placeholder for the whole case (<EMAIL_1>), so the model can still reason about it.
  2. guard_reply(text)       the agent's reply -> no OTP, IC, card or full account number is ever repeated (A5).
  3. scrub(obj)              any value going to the audit log -> no raw personal data left in strings.

Detection: Microsoft Presidio with our own Malaysian pattern recognisers, plus values this case already knows
(the customer's email, payee names from tool results). spaCy's English name detector is not used: it misses Malay
names and mislabels Malay words. If Presidio is not installed or fails to load, the same regex recognisers run
without it, so masking never silently switches off."""
import os
import re
import threading

# spaCy/numpy use several CPU threads per call; with hundreds of chat threads that oversubscribes the CPU badly
# (load test: 20 chats took 30 s instead of 0.1 s). One thread per call, and one analysis at a time (about 15 ms).
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")
_ANALYZE_LOCK = threading.Lock()

CASE_SENSITIVE = {"MY_NAME"}          # names need their capital letters; Presidio ignores case by default

# ---------------------------------------------------------------- recognisers (shared by Presidio and fallback)
NAME_PARTICLE = r"(?:bin|binti|bt|bte|a/l|a/p|s/o|d/o)"
CAP = r"[A-Z][a-zA-Z'\-]+"

RECOGNISERS = [
    # entity, regex, score, context words (raise the score when nearby)
    ("MY_NRIC", r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[-\s]?\d{2}[-\s]?\d{4}(?!\d)", 0.9,
     ["ic", "mykad", "nric", "kad pengenalan", "identity"]),
    ("MY_PHONE", r"(?<![\w+])(?:\+?60[-\s]?|0)1\d[-\s]?\d{3,4}[-\s]?\d{4}(?!\d)", 0.85,
     ["phone", "telefon", "nombor", "number", "hp", "whatsapp", "call"]),
    ("CREDIT_CARD", r"(?<!\d)(?:\d[-\s]?){12,18}\d(?!\d)", 0.5, ["card", "kad", "visa", "mastercard", "debit"]),
    ("BANK_ACCOUNT", r"(?<![\w.,])\d{10,16}(?![\w]|[.,]\d)", 0.6, ["account", "akaun", "acc", "bank", "no akaun"]),
    ("OTP", r"(?<![\w.,/-])\d{6}(?![\w/-]|[.,]\d)", 0.7, ["code", "kod", "otp", "tac", "pin"]),
    ("EMAIL_ADDRESS", r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", 0.95, []),
    ("MY_NAME", rf"\b{CAP}(?:\s{CAP}){{0,3}}\s{NAME_PARTICLE}\s{CAP}(?:\s{CAP}){{0,3}}", 0.8, []),
]
PRIORITY = {"MY_NRIC": 7, "EMAIL_ADDRESS": 7, "MY_PHONE": 6, "CREDIT_CARD": 5, "KNOWN": 5, "MY_NAME": 4,
            "BANK_ACCOUNT": 3, "OTP": 2}


def luhn_ok(digits):
    digits = [int(d) for d in re.sub(r"\D", "", digits)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def _valid(entity, value):
    if entity == "CREDIT_CARD":
        return luhn_ok(value)
    return True


# ---------------------------------------------------------------- detection engine
class _Detector:
    def __init__(self, use_presidio=True):
        self.engine = None
        self.backend = "regex"
        if use_presidio:
            try:
                from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
                from presidio_analyzer.nlp_engine import NlpEngineProvider
                nlp = NlpEngineProvider(nlp_configuration={
                    "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]
                }).create_engine()
                try:                                   # only tokens and lemmas are needed (for context words)
                    nlp.nlp["en"].select_pipes(disable=[p for p in ("ner", "parser") if p in nlp.nlp["en"].pipe_names])
                except Exception:
                    pass
                registry = RecognizerRegistry()
                for entity, regex, score, context in RECOGNISERS:
                    flags = re.DOTALL | re.MULTILINE | (0 if entity in CASE_SENSITIVE else re.IGNORECASE)
                    registry.add_recognizer(PatternRecognizer(
                        supported_entity=entity, patterns=[Pattern(entity.lower(), regex, score)], context=context or None,
                        global_regex_flags=flags))
                self.engine = AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])
                self.entities = [r[0] for r in RECOGNISERS]
                self.backend = "presidio"
            except Exception:              # not installed or model missing: fall back, never switch masking off
                self.engine = None

    def find(self, text):
        """Returns [(start, end, entity)] without overlaps; higher priority wins."""
        hits = []
        if self.engine is not None:
            # Under heavy load, use the same recognisers as plain regex instead of queueing (same detection, no wait).
            if _ANALYZE_LOCK.acquire(timeout=0.05):
                try:
                    found = self.engine.analyze(text=text, language="en", entities=self.entities, score_threshold=0.4)
                finally:
                    _ANALYZE_LOCK.release()
                for r in found:
                    hits.append((r.start, r.end, r.entity_type))
            else:
                hits = fast_detector().find(text)
        else:
            for entity, regex, _score, _ctx in RECOGNISERS:
                for m in re.finditer(regex, text, 0 if entity in CASE_SENSITIVE else re.IGNORECASE):
                    hits.append((m.start(), m.end(), entity))
        hits = [h for h in hits if _valid(h[2], text[h[0]:h[1]])]
        return hits


_DETECTOR = None
_LOCK = threading.Lock()


_FAST = None


def fast_detector():
    """Regex-only detector (microseconds). Used for the audit log, where text is already masked: defence in depth."""
    global _FAST
    if _FAST is None:
        _FAST = _Detector(use_presidio=False)
    return _FAST


def detector():
    global _DETECTOR
    with _LOCK:
        if _DETECTOR is None:
            _DETECTOR = _Detector()
        return _DETECTOR


def _resolve(hits):
    chosen = []
    for h in sorted(hits, key=lambda h: (-PRIORITY.get(h[2], 0), -(h[1] - h[0]), h[0])):
        if all(h[1] <= c[0] or h[0] >= c[1] for c in chosen):
            chosen.append(h)
    return sorted(chosen)


# ---------------------------------------------------------------- per-case masker
class CaseMasker:
    """One per case. Keeps placeholder <-> value in memory only (never logged, never sent to the model)."""

    def __init__(self):
        self.by_value, self.by_placeholder, self.counts = {}, {}, {}
        self.known = []                      # (value, entity) learned from tools, e.g. payee names

    def add_known(self, value, entity="PERSON"):
        value = (value or "").strip()
        if len(value) >= 3 and (value, entity) not in self.known:
            self.known.append((value, entity))

    def _placeholder(self, value, entity):
        key = (entity, value.lower())
        if key not in self.by_value:
            self.counts[entity] = self.counts.get(entity, 0) + 1
            ph = f"<{entity}_{self.counts[entity]}>"
            self.by_value[key], self.by_placeholder[ph] = ph, value
        return self.by_value[key]

    def find(self, text, deep=True):
        hits = list((detector() if deep else fast_detector()).find(text))
        lowered = text.lower()
        for value, entity in self.known:
            start = lowered.find(value.lower())
            while start != -1:
                hits.append((start, start + len(value), "KNOWN:" + entity))
                start = lowered.find(value.lower(), start + 1)
        hits = [(s, e, "KNOWN" if t.startswith("KNOWN") else t, t) for s, e, t in hits]
        chosen = _resolve([(s, e, p) for s, e, p, _ in hits])
        names = {(s, e): t for s, e, _, t in hits}
        return [(s, e, names.get((s, e), p).replace("KNOWN:", "")) for s, e, p in chosen]

    def mask(self, text, deep=True):
        """deep=True (customer text): Presidio. deep=False (the agent's own template replies): regex and known values."""
        out, last = [], 0
        for start, end, entity in self.find(text or "", deep):
            out.append(text[last:start])
            out.append(self._placeholder(text[start:end], entity))
            last = end
        out.append((text or "")[last:])
        return "".join(out)

    def unmask(self, text):
        return re.sub(r"<[A-Z_]+_\d+>", lambda m: self.by_placeholder.get(m.group(), m.group()), text or "")


# ---------------------------------------------------------------- outgoing replies and logs
def _keep_last4(value):
    digits = re.sub(r"\D", "", value)
    return "****" + digits[-4:] if len(digits) >= 4 else "****"


REPLY_RULES = {
    "OTP": lambda v: "[code removed]",
    "MY_NRIC": lambda v: "[IC removed]",
    "CREDIT_CARD": _keep_last4,
    "BANK_ACCOUNT": _keep_last4,
}


def guard_reply(text):
    """A5: never repeat full account numbers, identity numbers or one-time codes. Returns (safe_text, findings)."""
    findings, out, last = [], [], 0
    for start, end, entity in _resolve(fast_detector().find(text or "")):     # replies are code templates
        if entity in REPLY_RULES:
            out.append(text[last:start])
            out.append(REPLY_RULES[entity](text[start:end]))
            findings.append(entity)
            last = end
    out.append((text or "")[last:])
    return "".join(out), findings


def scrub(obj, tokenize, det=None):
    """Replaces personal data inside any nested value with tokens. tokenize(value, entity) -> token string."""
    det = det or fast_detector()
    if isinstance(obj, str):
        if len(obj) < 6 or not any(ch.isdigit() or ch == "@" or ch.isupper() for ch in obj):
            return obj
        out, last = [], 0
        for start, end, entity in _resolve(det.find(obj)):
            out.append(obj[last:start])
            out.append(tokenize(obj[start:end], entity))
            last = end
        out.append(obj[last:])
        return "".join(out)
    if isinstance(obj, dict):
        return {k: scrub(v, tokenize, det) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v, tokenize, det) for v in obj]
    return obj
