"""Small JSON state file: processed ids, dedup keys, pending approvals (pause/resume)."""
import json
from pathlib import Path


class State:
    def __init__(self, out_dir):
        self.path = Path(out_dir) / "state.json"
        self.data = {"processed": [], "seen": {}, "pending": {}}
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
