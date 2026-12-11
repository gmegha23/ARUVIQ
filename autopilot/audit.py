"""Black Box Recorder: append-only JSONL log of every decision and tool call."""
import json
import time
import uuid
from pathlib import Path

from .shield import redact_obj


class Audit:
    def __init__(self, out_dir, run_id=None):
        self.path = Path(out_dir) / "audit.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        self.seq = 0

    def log(self, event, agent="system", msg_id=None, reasoning="", **data):
        self.seq += 1
        rec = {
            "run_id": self.run_id,
            "seq": self.seq,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "agent": agent,
            "event": event,
            "msg_id": msg_id,
            "reasoning": redact_obj(reasoning),
            "data": redact_obj(data),  # the recorder must never become a PII leak itself
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        return rec


def read_log(out_dir, run_id=None):
    path = Path(out_dir) / "audit.jsonl"
    if not path.exists():
        return []
    recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if run_id is None:
        return recs  # whole history, all runs
    if run_id == "latest":
        if not recs:
            return []
        run_id = recs[-1]["run_id"]
    return [r for r in recs if r["run_id"] == run_id]
