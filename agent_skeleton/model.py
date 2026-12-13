"""The model interface. This is a stub: connect the model you choose.
Keep keys in .env (never in the code or in GitHub), decide what personal data may be sent, and count tokens."""
from service import setting


class ModelUnavailable(Exception):
    pass


def complete(system, messages, timeout=20):
    """messages: [{"role": "user" | "assistant", "content": str}]
    Returns (text, {"input_tokens": int, "output_tokens": int}). Raise ModelUnavailable on any failure."""
    if not setting("MODEL_API_KEY"):
        raise ModelUnavailable("no model is configured yet")
    raise ModelUnavailable("write the call to your model here")
