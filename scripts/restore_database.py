"""Restore a Sunspot Monitor handover archive into an empty Atlas database."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import certifi
from dotenv import dotenv_values
from pymongo import MongoClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Path to the shared .archive.gz")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    archive = args.archive.expanduser().resolve()
    if not archive.is_file() or archive.stat().st_size == 0:
        raise SystemExit("Archive is missing or empty.")
    if not shutil.which("mongorestore"):
        raise SystemExit("Install MongoDB Database Tools and add mongorestore to PATH.")

    settings = dotenv_values(root / ".env")
    uri = settings.get("MONGODB_URI")
    target = settings.get("MONGODB_DB")
    if not uri or not target or not re.fullmatch(r"[A-Za-z0-9_-]+", target):
        raise SystemExit("Set your own MONGODB_URI and a valid MONGODB_DB in root .env.")
    if target in {"admin", "local", "config", "sunspot_test"}:
        raise SystemExit("Choose a new application database such as sunspot.")

    print(f"Target database: {target}")
    print("Use your own Atlas cluster. This operation imports into an empty database.")
    if input(f"Type {target} to confirm: ").strip() != target:
        raise SystemExit("Restore cancelled.")

    with MongoClient(uri, authSource="admin", tlsCAFile=certifi.where(),
                     serverSelectionTimeoutMS=20000) as client:
        db = client[target]
        if db.list_collection_names():
            raise SystemExit("Target database already contains collections. Restore stopped.")

        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "mongo-config.yml"
            config.write_text("uri: " + json.dumps(uri) + "\n", encoding="utf-8")
            subprocess.run([
                "mongorestore",
                f"--config={config}",
                "--authenticationDatabase=admin",
                f"--archive={archive}",
                "--gzip",
                "--nsInclude=sunspot_test.*",
                "--nsFrom=sunspot_test.*",
                f"--nsTo={target}.*",
                "--stopOnError",
            ], check=True)

        counts = {name: db[name].count_documents({})
                  for name in sorted(db.list_collection_names())}
        if not counts.get("daily") or not counts.get("validation"):
            raise SystemExit("Restore did not yield the expected daily/validation data. Inspect logs.")
        print(f"\nRESTORE COMPLETE: {target}")
        for name, count in counts.items():
            print(f"{name}: {count} documents")
        print("Verify these counts against your backup before starting the application.")


if __name__ == "__main__":
    main()
