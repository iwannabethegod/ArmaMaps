#!/usr/bin/env python3
"""Build maps.json from tracked files, without API calls or decoding maps. Stdlib only."""
import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

MAX_BYTES = 4 * 1024 * 1024
MAX_MAPS = 10000
MAX_JS_INTEGER = 9007199254740991


def build_manifest(root):
    root = Path(root).resolve()
    listed = subprocess.run(["git", "-c", f"safe.directory={root.as_posix()}", "-C", str(root), "ls-files", "--cached", "-z"],
                            check=True, stdout=subprocess.PIPE).stdout
    paths = sorted(set(p.decode("utf-8", errors="strict") for p in listed.split(b"\0") if p))
    maps = []
    for path in paths:
        if not path.lower().endswith(".armamap"):
            continue
        parts = path.split("/")
        if (len(path) > 2048 or any(not p or p in (".", "..") for p in parts)
                or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in path)
                or "\\" in path or ":" in path):
            raise ValueError(f"Unsupported map path: {path!r}")
        file = root.joinpath(*parts)
        # A symlink in any directory component may escape the repository.
        if any(parent.is_symlink() for parent in (file, *file.parents) if parent != root.parent):
            raise ValueError(f"Map path contains a symlink: {path!r}")
        info = file.stat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_JS_INTEGER:
            raise ValueError(f"Map is empty, not a regular file or too large: {path!r}")
        with file.open("rb") as stream:
            if stream.read(200).startswith(b"version https://git-lfs.github.com/spec/v1"):
                raise ValueError(f"Git LFS pointer is not a downloadable map: {path!r}")
        maps.append({"name": path, "path": path, "size": info.st_size})
    if len(maps) > MAX_MAPS:
        raise ValueError("More than 10000 maps")
    payload = (json.dumps({"formatVersion": 1, "maps": maps}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Manifest exceeds 4 MiB")
    return payload


def update(root):
    root = Path(root).resolve()
    payload = build_manifest(root)  # Validate everything before changing the previous catalogue.
    output = root / "maps.json"
    if output.is_file() and output.read_bytes() == payload:
        return False
    with tempfile.NamedTemporaryFile(dir=root, prefix=".maps-", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(payload)
    try:
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print("maps.json updated" if update(args.root) else "maps.json unchanged")
