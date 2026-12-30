"""Files that more than one machine needs, in the private R2 bucket (docs/database.md, "The index is built once").

Today that is the feed's index snapshot. It is a pickle: loading one runs whatever it says. So it travels with an HMAC made from
INDEX_SIGNING_KEY, and a file without a matching one is never opened. Without the key, or without the bucket, both ways do nothing
and every machine uses its own disk.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os

log = logging.getLogger("job_scraper.blobs")
PREFIX = "index"


def _key() -> bytes:
    return os.getenv("INDEX_SIGNING_KEY", "").encode("utf-8")


def _store():
    """(filesystem, "bucket/prefix"), or None when storage is not set up."""
    import corpus_archive
    cfg = corpus_archive.private_r2()
    if not cfg or not _key():
        return None
    from pyarrow import fs
    return (fs.S3FileSystem(access_key=cfg["key"], secret_key=cfg["secret"], region="auto", endpoint_override="https://" + cfg["endpoint"],
                            connect_timeout=30, request_timeout=300), f"{cfg['bucket']}/{PREFIX}")


def _digest(path: str) -> str:
    h = hmac.new(_key(), digestmod=hashlib.sha256)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def send_snapshot(path: str, store=None) -> bool:
    """Copy the snapshot and then its description, so a reader that sees the description finds the file."""
    store = store or _store()
    if not store:
        return False
    fsys, root = store
    try:
        with open(path + ".json") as f:
            info = json.load(f)
        info["hmac"] = _digest(path)
        info["file"] = f"{info['key'][:12]}-{int(info['built_at'])}.idx"
        with open(path, "rb") as src, fsys.open_output_stream(f"{root}/{info['file']}") as dst:
            for b in iter(lambda: src.read(1 << 20), b""):
                dst.write(b)
        with fsys.open_output_stream(f"{root}/latest.json") as dst:
            dst.write(json.dumps(info).encode("utf-8"))
        _keep_newest(fsys, root, info["file"])
        return True
    except Exception as e:
        log.warning("the index snapshot was not stored remotely: %s", e)
        return False


def _keep_newest(fsys, root: str, newest: str, keep: int = 3):
    from pyarrow import fs
    files = sorted((f.path for f in fsys.get_file_info(fs.FileSelector(root)) if f.path.endswith(".idx")),
                   key=lambda p: int(p.rsplit("-", 1)[1][:-4]), reverse=True)
    for p in files[keep:]:
        if not p.endswith(newest):
            fsys.delete_file(p)


def fetch_snapshot(path: str, key: str, store=None) -> bool:
    """Bring the stored snapshot here when it was built by the same code (`key`), is newer than the one on disk, and its HMAC
    matches."""
    store = store or _store()
    if not store:
        return False
    fsys, root = store
    tmp = f"{path}.{os.getpid()}.part"
    try:
        with fsys.open_input_stream(f"{root}/latest.json") as f:
            info = json.loads(f.read())
        if info.get("key") != key:
            return False
        try:
            with open(path + ".json") as f:
                on_disk = json.load(f)
            have = float(on_disk.get("built_at") or 0) if on_disk.get("key") == key else 0.0
        except (OSError, ValueError):
            have = 0.0
        if float(info["built_at"]) <= have:
            return False
        name = str(info["file"])
        if "/" in name or not name.endswith(".idx"):
            raise ValueError("unexpected file name")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with fsys.open_input_stream(f"{root}/{name}") as src, open(tmp, "wb") as dst:
            for b in iter(lambda: src.read(1 << 20), b""):
                dst.write(b)
        if not hmac.compare_digest(_digest(tmp), str(info.get("hmac") or "")):
            raise ValueError("its signature does not match")
        os.replace(tmp, path)
        with open(tmp, "w") as f:
            json.dump({k: info[k] for k in ("key", "built_at", "rows")}, f)
        os.replace(tmp, path + ".json")
        return True
    except Exception as e:
        log.warning("the stored index snapshot was not used: %s", e)
        return False
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
