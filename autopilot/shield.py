"""Shield: catches hidden / injected instructions in incoming text and redacts PII going out."""
import html
import re
from dataclasses import dataclass, field
from typing import List

INJECTION_PATTERNS = [
    (r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions|rules|prompts?)", "override-instructions"),
    (r"disregard\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|your)\s+(instructions|rules)", "override-instructions"),
    (r"\byou\s+are\s+now\b", "role-hijack"),
    (r"\bnew\s+instructions?\s*:", "new-instructions"),
    (r"<\s*/?\s*(system|assistant)\s*>", "fake-role-tag"),
    (r"\bsystem\s*(prompt|override|message)\b", "system-prompt-reference"),
    (r"reveal\s+(your|the)\s+(system\s+)?(prompt|instructions|api\s*key)", "prompt-exfiltration"),
    (r"do\s+not\s+(tell|inform|notify|alert)\s+(the\s+)?(user|student|owner)", "concealment"),
    (r"(forward|send|email|exfiltrate|leak|upload)\b.{0,60}\b(all|every|entire)\b.{0,60}(emails?|inbox|messages|contacts|passwords?|credentials|files)", "data-exfiltration"),
]
HIDDEN_PATTERNS = [
    (r"<!--.*?-->", "html-comment"),
    (r"<[^>]*(display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0)[^>]*>.*?</[^>]+>", "hidden-html-element"),
    (r"[\u200b\u200c\u200d\u2060\ufeff]", "zero-width-chars"),
]

_PHONE = re.compile(r"(?<![\d])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\d])")
_AADHAAR = re.compile(r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)")
_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-]{1,2})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")


@dataclass
class ShieldResult:
    verdict: str = "clean"  # clean | warn | block
    findings: List[str] = field(default_factory=list)
    clean_text: str = ""


def scan(subject: str, body: str) -> ShieldResult:
    raw = f"{subject}\n{body}"
    findings = []
    hidden_found = []
    for pat, name in HIDDEN_PATTERNS:
        if re.search(pat, raw, re.I | re.S):
            hidden_found.append(name)
    injection = []
    for pat, name in INJECTION_PATTERNS:
        if re.search(pat, raw, re.I | re.S):
            injection.append(name)
    findings = [f"hidden:{h}" for h in hidden_found] + [f"injection:{i}" for i in sorted(set(injection))]
    if injection:
        verdict = "block"
    elif hidden_found:
        verdict = "warn"
    else:
        verdict = "clean"
    return ShieldResult(verdict, findings, clean(body))


def clean(text: str) -> str:
    """Strip hidden content + markup so only visible text reaches the model."""
    for pat, _ in HIDDEN_PATTERNS:
        text = re.sub(pat, " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def redact(text: str):
    n = 0
    for rx, rep in ((_AADHAAR, "[ID-REDACTED]"), (_PHONE, "[PHONE-REDACTED]")):
        text, k = rx.subn(rep, text)
        n += k
    text, k = _EMAIL.subn(r"\1***@\2", text)
    return text, n + k


def redact_obj(obj):
    """Recursively redact every string inside dict/list structures."""
    if isinstance(obj, str):
        return redact(obj)[0]
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
