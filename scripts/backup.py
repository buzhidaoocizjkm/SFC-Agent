"""Offline, checksummed backup/restore. Stop API/UI/Worker before running."""

import argparse, hashlib, json, shutil, sqlite3, tempfile, zipfile, time
from pathlib import Path


def backup(data_dir, output, include_secrets=False):
    data = Path(data_dir).resolve()
    output = Path(output).resolve()
    if output.is_relative_to(data):
        raise ValueError("备份文件不能放在被备份的数据目录中。")
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        for path in data.rglob("*"):
            if not path.is_file() or path.name.endswith(("-wal", "-shm")):
                continue
            relative = path.relative_to(data)
            if "secrets" in relative.parts and not include_secrets:
                continue
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix == ".sqlite3":
                with sqlite3.connect(path) as src, sqlite3.connect(target) as dst:
                    src.backup(dst)
                    if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("SQLITE_INTEGRITY_FAILED")
            else:
                shutil.copy2(path, target)
        files = {
            str(p.relative_to(stage))
            .replace("\\", "/"): hashlib.sha256(p.read_bytes())
            .hexdigest()
            for p in stage.rglob("*")
            if p.is_file()
        }
        manifest = {
            "format": "sfc-backup-1",
            "created": time.time(),
            "includes_secrets": include_secrets,
            "files": files,
        }
        (stage / "BACKUP_MANIFEST.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
            for p in stage.rglob("*"):
                if p.is_file():
                    z.write(p, str(p.relative_to(stage)))
    return manifest


def restore(archive, target):
    target = Path(target).resolve()
    if target.exists():
        raise ValueError("恢复目标必须为尚不存在的新目录，禁止覆盖当前运行数据。")
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("BACKUP_MANIFEST.json"))
        for name, h in manifest["files"].items():
            if not (target / name).resolve().is_relative_to(target) or name.startswith(
                ("/", "\\")
            ):
                raise ValueError("INVALID_ARCHIVE_PATH")
            raw = z.read(name)
            if hashlib.sha256(raw).hexdigest() != h:
                raise ValueError("BACKUP_HASH_MISMATCH")
        target.mkdir(parents=True)
        for name in manifest["files"]:
            p = target / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(name))
    return manifest


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation", choices=["backup", "restore"])
    p.add_argument("--data-dir", default=".data")
    p.add_argument("--archive", required=True)
    p.add_argument("--include-secrets", action="store_true")
    a = p.parse_args()
    result = (
        backup(a.data_dir, a.archive, a.include_secrets)
        if a.operation == "backup"
        else restore(a.archive, a.data_dir)
    )
    print(
        json.dumps(
            {
                "files": len(result["files"]),
                "includes_secrets": result["includes_secrets"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
