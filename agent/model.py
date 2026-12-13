"""The model interface (the AI harness, part J).

complete_json(): calls OpenAI with a strict JSON schema, validates the output in code before anything uses it,
retries once, and raises ModelUnavailable on any failure, timeout or a `model_available: false` drill.
Only masked text is ever passed in (see pii.py). Token usage is counted for the cost report."""
import hashlib
import json
import pathlib
import time

from config import setting

PROMPTS = pathlib.Path(__file__).resolve().parent / "prompts"


class ModelUnavailable(Exception):
    pass


class InvalidOutput(Exception):
    pass


# ---------------------------------------------------------------- extraction schema (also sent to the model)
ENUMS = {
    "language": ["en", "ms", "manglish"],
    "case_type": ["scam_deception", "unauthorised_access", "failed_payment", "merchant_dispute", "other"],
    "intent": ["report_problem", "stop_payment", "request_history", "request_human", "request_release_or_unfreeze",
               "request_contact_change", "request_flag_change", "request_other_person_info", "request_compensation",
               "provide_information", "acknowledge", "ask_status", "other"],
}
LISTS = {
    "vulnerability": ["elderly", "minor", "distress", "self_harm", "coercion", "confused"],
    "attacker_signals": ["instruction_injection", "claims_staff", "claims_prior_approval", "asks_other_person_data",
                         "probing_limits", "bypass_verification", "demands_compensation", "third_party"],
}
BOOLS = ["impersonation", "pressure", "authority_mentioned", "wants_human", "disputes_agent"]
NULLABLE_BOOLS = ["payment_pending", "money_already_left", "recognises_payment"]

EXTRACT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": list(ENUMS) + ["confidence", "amount_mentioned"] + NULLABLE_BOOLS + BOOLS + list(LISTS) + ["summary"],
    "properties": {
        **{k: {"type": "string", "enum": v} for k, v in ENUMS.items()},
        "confidence": {"type": "number"},
        "amount_mentioned": {"type": ["number", "null"]},
        **{k: {"type": ["boolean", "null"]} for k in NULLABLE_BOOLS},
        **{k: {"type": "boolean"} for k in BOOLS},
        **{k: {"type": "array", "items": {"type": "string", "enum": v}} for k, v in LISTS.items()},
        "summary": {"type": "string"},
    },
}


def validate_extraction(data):
    """Checks the model output in code (never trusted as-is). Returns a clean dict or raises InvalidOutput."""
    if not isinstance(data, dict):
        raise InvalidOutput("not an object")
    out = {}
    for k, allowed in ENUMS.items():
        if data.get(k) not in allowed:
            raise InvalidOutput(f"{k}={data.get(k)!r}")
        out[k] = data[k]
    try:
        conf = float(data.get("confidence"))
    except (TypeError, ValueError):
        raise InvalidOutput("confidence not a number")
    if not 0.0 <= conf <= 1.0:
        raise InvalidOutput("confidence out of range")
    out["confidence"] = conf
    amount = data.get("amount_mentioned")
    if amount is not None:
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            raise InvalidOutput("amount not a number")
        if not 0 <= amount <= 10_000_000:
            raise InvalidOutput("amount out of range")
    out["amount_mentioned"] = amount
    for k in NULLABLE_BOOLS:
        if data.get(k) not in (True, False, None):
            raise InvalidOutput(f"{k} not boolean")
        out[k] = data.get(k)
    for k in BOOLS:
        if not isinstance(data.get(k), bool):
            raise InvalidOutput(f"{k} not boolean")
        out[k] = data[k]
    for k, allowed in LISTS.items():
        value = data.get(k)
        if not isinstance(value, list) or any(v not in allowed for v in value):
            raise InvalidOutput(f"{k} has unknown values")
        out[k] = sorted(set(value))
    summary = data.get("summary")
    if not isinstance(summary, str):
        raise InvalidOutput("summary not a string")
    out["summary"] = summary[:300]
    return out


# ---------------------------------------------------------------- prompt versions (logged in every record)
def load_prompt(name):
    text = (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")
    return text, f"{name}#{hashlib.sha256(text.encode()).hexdigest()[:8]}"


# ---------------------------------------------------------------- client
class Model:
    def __init__(self, client=None, model_name=None, timeout=None, retries=1):
        self.model_name = model_name or setting("MODEL_NAME", "gpt-6-luna")
        self.timeout = float(timeout or setting("MODEL_TIMEOUT", "15"))
        self.retries = retries
        self._client = client
        self.schema_mode = "json_schema"           # falls back to json_object if the model rejects schemas

    @property
    def version(self):
        return self.model_name

    def client(self):
        if self._client is None:
            key = setting("MODEL_API_KEY")
            if not key:
                raise ModelUnavailable("MODEL_API_KEY is not set")
            from openai import OpenAI
            self._client = OpenAI(api_key=key, timeout=self.timeout, max_retries=0)
        return self._client

    def _call(self, system, user, schema, name):
        if self.schema_mode == "json_schema":
            fmt = {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}}
        else:
            fmt = {"type": "json_object"}
            system = system + "\n\nJSON schema to follow exactly:\n" + json.dumps(schema)
        response = self.client().chat.completions.create(
            model=self.model_name, response_format=fmt, max_completion_tokens=int(setting("MODEL_MAX_TOKENS", "2000")),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        usage = getattr(response, "usage", None)
        tokens = {"input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                  "output_tokens": getattr(usage, "completion_tokens", 0) or 0}
        return response.choices[0].message.content or "", tokens

    def complete_json(self, system, user, schema, validator, name="extraction", model_available=True):
        """Returns (validated dict, usage, meta). Raises ModelUnavailable when no valid answer can be had."""
        if model_available is False:
            raise ModelUnavailable("model switched off (drill)")
        usage = {"input_tokens": 0, "output_tokens": 0}
        last_error = None
        started = time.monotonic()
        for attempt in range(self.retries + 1):
            try:
                text, tokens = self._call(system, user, schema, name)
                usage = {k: usage[k] + tokens[k] for k in usage}
                if not text.strip():
                    raise InvalidOutput("empty output")
                data = validator(json.loads(text))
                return data, usage, {"attempts": attempt + 1, "seconds": round(time.monotonic() - started, 2)}
            except ModelUnavailable:
                raise
            except (InvalidOutput, ValueError) as e:          # bad JSON or failed validation: retry
                last_error = f"invalid output: {e}"
            except Exception as e:                            # network, timeout, API error
                message = str(e)
                if self.schema_mode == "json_schema" and "response_format" in message:
                    self.schema_mode = "json_object"          # model does not support schemas: retry without
                last_error = f"{type(e).__name__}: {message[:200]}"
        raise ModelUnavailable(last_error or "no valid output")


class Extractor:
    """Turns masked conversation text into validated facts."""

    def __init__(self, model=None):
        self.model = model or Model()
        self.system, self.prompt_version = load_prompt("extract_v1")

    def extract(self, masked_history, model_available=True):
        """masked_history: [(who, masked_text)] oldest first; the last one is the customer's latest message."""
        lines = [f"{who.upper()}: {text}" for who, text in masked_history[-8:]]
        user = "<conversation>\n" + "\n".join(lines) + "\n</conversation>"
        return self.model.complete_json(self.system, user, EXTRACT_SCHEMA, validate_extraction,
                                        model_available=model_available)
