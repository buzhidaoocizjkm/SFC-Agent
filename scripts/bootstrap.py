import argparse
import json
import os
from pathlib import Path
from storage.database import Database

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", default=os.getenv("SFC_DATA_DIR", ".data"))
    p.add_argument("--key-file", default=".local_keys.json")
    p.add_argument("--name", default="researcher")
    args = p.parse_args()
    key_path = Path(args.key_file)
    if key_path.exists():
        raise SystemExit("Key file exists; refusing to overwrite. Use another path for a new user.")
    user = Database(args.data_dir).issue_user(args.name)
    with key_path.open("x", encoding="utf-8") as f:
        json.dump(user, f, ensure_ascii=False, indent=2)
    try:
        key_path.chmod(0o600)
    except OSError:
        pass
    print("Created user and local token file: " + str(key_path.resolve()))
