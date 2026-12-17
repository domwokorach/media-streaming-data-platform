"""Redact credentials and secrets from logs before they are stored or displayed."""

import re

REDACTED = "[REDACTED]"

_PATTERNS = [
    # PEM private keys, including multi-line blocks.
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    # GitHub tokens (classic, fine-grained, OAuth, app and refresh tokens).
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    # Google API keys and OAuth access tokens.
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\bya29\.[0-9A-Za-z_\-]+"),
    # AWS access key IDs.
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    # JSON Web Tokens.
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"),
    # URLs with embedded credentials: scheme://user:password@host
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
]
# key=value, key: value and "key": "value" where the key names a secret.
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (?P<key>["']?[\w.-]*(?:password|passwd|secret|token|api[_-]?key|private[_-]?key|
        client[_-]?secret|credentials?|authorization|access[_-]?key)[\w.-]*["']?)
    (?P<sep>\s*[:=]\s*)
    (?P<value>"[^"]*"|'[^']*'|(?:Bearer|Basic)\s+\S+|[^\s,;}]+)
    """
)


def sanitise(text: str) -> str:
    if not text:
        return text
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)

    def assignment(match: re.Match) -> str:
        value = match["value"]
        if value.startswith(('"', "'")):
            replacement = value[0] + REDACTED + value[0]
        else:
            replacement = REDACTED
        return f"{match['key']}{match['sep']}{replacement}"

    return _ASSIGNMENT.sub(assignment, text)
