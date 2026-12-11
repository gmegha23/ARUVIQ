"""Sheet sink: local CSV (offline) or Google Sheets (gspread)."""
import csv
from pathlib import Path

COLUMNS = ["logged_at", "category", "title", "organisation", "deadline", "eligibility",
           "link", "summary", "confidence", "status_note", "source_email"]


class LocalSheet:
    def __init__(self, out_dir):
        self.out_dir = Path(out_dir)

    def append(self, tab, row):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"sheet_{tab.lower()}.csv"
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(COLUMNS)
            w.writerow([row.get(c, "") for c in COLUMNS])
        return f"{path.name} (+1 row)"


class GoogleSheet:
    def __init__(self, sheet_id, sa_file):
        import gspread  # lazy: optional dependency
        self.book = gspread.service_account(filename=sa_file).open_by_key(sheet_id)

    def append(self, tab, row):
        try:
            ws = self.book.worksheet(tab)
        except Exception:  # noqa: BLE001 - worksheet missing -> create with header
            ws = self.book.add_worksheet(title=tab, rows=500, cols=len(COLUMNS))
            ws.append_row(COLUMNS)
        ws.append_row([str(row.get(c, "")) for c in COLUMNS], value_input_option="USER_ENTERED")
        return f"google sheet tab '{tab}' (+1 row)"


def make_sheet(s):
    if s.sheet_id and s.sa_file:
        return GoogleSheet(s.sheet_id, s.sa_file)
    return LocalSheet(s.out_dir)
