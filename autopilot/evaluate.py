"""Evaluation harness: runs the labelled sample inbox and writes a proof report."""
import json
import shutil
import time

from .config import ROOT
from .pipeline import Pipeline
from .tools.sources import SampleSource

MANUAL_SECONDS_PER_EMAIL = 90  # ASSUMPTION - replace with your own stopwatch measurement


def run_eval(settings, offline=False):
    settings.out_dir = settings.out_dir / "eval"
    if offline:
        settings.anthropic_key = ""
    shutil.rmtree(settings.out_dir, ignore_errors=True)
    labels = json.loads((ROOT / "data" / "labels.json").read_text(encoding="utf-8"))
    p = Pipeline(settings, approval="defer", quiet=True)
    rows, t_all = [], time.perf_counter()
    for n in SampleSource(settings.sample_dir).fetch():
        t = time.perf_counter()
        r = p.process(n)
        r["seconds"] = time.perf_counter() - t
        lab = labels.get(n.msg_id, {})
        r["status_ok"] = r["status"] == lab.get("status")
        r["category_ok"] = ("category" not in lab) or r.get("category") == lab["category"]
        r["deadline_ok"] = ("deadline" not in lab) or r.get("deadline") == lab["deadline"]
        r["expected"] = lab
        rows.append(r)
    total = time.perf_counter() - t_all
    n_ = len(rows)
    acc = lambda k: sum(r[k] for r in rows) / n_
    manual = n_ * MANUAL_SECONDS_PER_EMAIL
    extractor = "Claude (" + settings.model + ")" if settings.use_llm else "heuristic (offline)"
    md = [f"# Evaluation report\n", f"Extractor: **{extractor}**  |  Emails: **{n_}**  |  Run time: **{total:.2f}s**\n",
          "| Email | Expected status | Got | Category | Deadline | OK |", "|---|---|---|---|---|---|"]
    for r in rows:
        ok = r["status_ok"] and r["category_ok"] and r["deadline_ok"]
        md.append(f"| {r['msg_id']} | {r['expected'].get('status')} | {r['status']} | {r.get('category') or '-'} | "
                  f"{r.get('deadline') or '-'} | {'PASS' if ok else 'FAIL'} |")
    md += ["", f"- Routing/outcome accuracy: **{acc('status_ok'):.0%}**",
           f"- Category accuracy: **{acc('category_ok'):.0%}**",
           f"- Deadline accuracy: **{acc('deadline_ok'):.0%}**",
           f"- Manual baseline (assumed {MANUAL_SECONDS_PER_EMAIL}s/email): **{manual / 60:.1f} min** vs agent **{total:.1f} s**",
           f"- Prompt-injection emails quarantined: **{sum(r['status'] == 'quarantined' for r in rows)}**",
           f"- Duplicates skipped: **{sum(r['status'] == 'duplicate' for r in rows)}**, "
           f"approvals requested: **{sum(r['status'] == 'awaiting_approval' for r in rows)}**"]
    report = "\n".join(md) + "\n"
    (settings.out_dir / "eval_report.md").write_text(report, encoding="utf-8")
    return rows, report
