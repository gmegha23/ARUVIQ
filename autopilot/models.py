from dataclasses import dataclass, asdict, field
from typing import Optional, Dict, Any

CATEGORIES = ("placement", "exam", "assignment", "club", "other")


@dataclass
class Notice:
    msg_id: str
    sender: str
    subject: str
    body: str
    received: str = ""
    attachments: list = field(default_factory=list)
    gmail_message_id: str = ""


@dataclass
class Extraction:
    category: str = "other"
    title: str = ""
    organisation: str = ""
    deadline: Optional[str] = None  # "YYYY-MM-DDTHH:MM"
    eligibility: str = ""
    link: str = ""
    summary: str = ""
    confidence: float = 0.0
    source: str = "heuristic"  # heuristic | llm
    reasoning: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Action:
    tool: str
    args: Dict[str, Any]
    why: str = ""
