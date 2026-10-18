"""Import configured external deliveries without overwrites; optionally run the existing RAG sync.

    python import_data_deliveries.py --sync

Sources are registered in <STRUCTURED_DATA_DIR>/delivery_sources.json.
The same import also runs during the existing startup / manual KB sync.
"""
import argparse
import json

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="also extract, embed and index policy documents and structured rows")
    args = parser.parse_args()
    if args.sync:
        from app.services.knowledge_base import sync
    else:
        from app.services.delivery_import import sync
    result = sync()
    print(json.dumps(result, indent=2, default=str))
    failures = (result or {}).get("failed", []) or (result or {}).get("failures", [])
    failures = failures or ((result or {}).get("delivery_import") or {}).get("failures", [])
    raise SystemExit(1 if failures else 0)
