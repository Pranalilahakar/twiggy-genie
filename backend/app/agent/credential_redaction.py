import re


_ASSIGNED_CREDENTIAL = re.compile(
    r"""(?ix)
    \b(?:[a-z0-9]+[_-])?(
        api[_\s-]?key|access[_\s-]?key(?:[_\s-]?id)?|
        access[_\s-]?token|refresh[_\s-]?token|token|
        client[_\s-]?secret|secret[_\s-]?access[_\s-]?key|
        secret[_\s-]?key|secret|password|passwd|pwd|authorization|
        database[_\s-]?url|connection[_\s-]?string|private[_\s-]?key
    )\b
    \s*(?:=|:|\bis\b)\s*
    (?:
        "(?:[^"\\]|\\.)*" |
        '(?:[^'\\]|\\.)*' |
        Bearer\s+[A-Za-z0-9._~+/=-]+ |
        [^\s,;]+
    )
    """
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_JWT = re.compile(
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b"
)
_CREDENTIAL_PREFIX = re.compile(
    r"\b(?:"
    r"AIza[0-9A-Za-z_-]{20,}|"
    r"sk-(?:live_)?[0-9A-Za-z]{16,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{20,}|"
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}"
    r")\b"
)
_DATABASE_URL = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|redis)://[^\s\"'<>]+",
    re.IGNORECASE,
)
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?"
    r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

_REDACTORS = (
    _PRIVATE_KEY,
    _ASSIGNED_CREDENTIAL,
    _BEARER_TOKEN,
    _JWT,
    _CREDENTIAL_PREFIX,
    _DATABASE_URL,
)


def redact_credential_like_text(text: str) -> str:
    """Remove common pasted credential formats before they enter prompts/history."""
    for pattern in _REDACTORS:
        text = pattern.sub("[REDACTED CREDENTIAL]", text)
    return text
