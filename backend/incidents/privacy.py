"""Line-preserving guards for credentials in mixed text and structured logs."""

import json
import re

SECRET_KEY = re.compile(
    r"^(?:password|passwd|secret|privatekey|clientsecret|authorization|proxyauthorization|"
    r"(?:x)?apikey|(?:access|refresh|auth|session|id)?token|cookie|setcookie|sessionid|idempotencykey)$"
)
PEM_START = re.compile(r"-----BEGIN [ A-Z0-9]*PRIVATE KEY-----")
PEM_END = re.compile(r"-----END [ A-Z0-9]*PRIVATE KEY-----")
TOKEN = "[REDACTED_TOKEN]"
KEY = "[REDACTED_KEY]"
MANUAL = "[MANUALLY_REDACTED]"


def _filter(node):
    if isinstance(node, list):
        return [_filter(item) for item in node]
    if not isinstance(node, dict):
        return node
    filtered = {}
    for key, value in node.items():
        field = re.sub("[^a-z0-9]", "", key.lower())
        if SECRET_KEY.fullmatch(field) and value not in (TOKEN, KEY, MANUAL):
            filtered[key] = KEY if field.endswith("key") else TOKEN
        else:
            filtered[key] = _filter(value)
    return filtered


def structured(text):
    """Filter nested headers and multline keys without shifting physical citations."""
    masked = []
    in_key = False
    for line in text.split("\n"):
        start = PEM_START.search(line)
        if in_key or start:
            prefix = "" if in_key else line[:start.start()]
            in_key = PEM_END.search(line) is None
            masked.append(prefix + KEY)
            continue
        if line.lstrip().startswith(("{", "[")):
            try:
                item = json.loads(line)
                safe = _filter(item)
                if safe != item:
                    line = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
            except (ValueError, RecursionError):
                # Non-JSON log lines continue through text masking.
                pass
        masked.append(line)
    return "\n".join(masked)
