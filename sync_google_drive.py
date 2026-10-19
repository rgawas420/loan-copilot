"""Run one read-only Google Drive download/index pass, or inspect the last report."""
import argparse
import json
from app.core.config import BASE_DIR

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.status:
        path = BASE_DIR / "var/drive_sync/last_report.json"
        print(path.read_text() if path.exists() else '{"status": "not_run"}')
    else:
        from app.services.drive_sync import sync_once
        report = sync_once()
        print(json.dumps(report, indent=2))
        raise SystemExit(0 if report["status"] == "complete" else 1)
