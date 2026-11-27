#!/usr/bin/env python3
"""
Release Packager for FlowQueue (`build_release.py`)

Builds clean, reproducible `.zip` and `.tar.gz` plugin release archives along with
`SHA256SUMS.txt` under `release/` ready for GitHub Releases or `agy plugin install`.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import tarfile
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RELEASE_DIR = REPO_ROOT / "release"

INCLUDE_ITEMS = [
    "plugin.json",
    "hooks.json",
    "mcp_config.json",
    "install.sh",
    "uninstall.sh",
    "LICENSE",
    "CHANGELOG.md",
    "README.md",
    "README.en.md",
    "assets",
    "scripts",
    "sidecars",
    "skills",
]

SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def iter_release_files():
    for rel_item in INCLUDE_ITEMS:
        target = REPO_ROOT / rel_item
        if not target.exists():
            continue
        if target.is_file():
            yield target, pathlib.PurePosixPath("flow-queue") / rel_item
        else:
            for p in sorted(target.rglob("*")):
                if any(part in SKIP_NAMES for part in p.parts):
                    continue
                if p.suffix in SKIP_SUFFIXES or p.name in SKIP_NAMES:
                    continue
                if p.is_file():
                    rel = p.relative_to(REPO_ROOT).as_posix()
                    yield p, pathlib.PurePosixPath("flow-queue") / rel


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    manifest = json.loads((REPO_ROOT / "plugin.json").read_text("utf-8"))
    version = manifest.get("version", "1.0.0")
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    zip_path = RELEASE_DIR / f"flow-queue-v{version}.zip"
    tgz_path = RELEASE_DIR / f"flow-queue-v{version}.tar.gz"
    sums_path = RELEASE_DIR / "SHA256SUMS.txt"

    entries = list(iter_release_files())

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arc in entries:
            zf.write(src, str(arc))

    with tarfile.open(tgz_path, "w:gz") as tf:
        for src, arc in entries:
            tf.add(src, arcname=str(arc))

    sums = [
        f"{sha256_file(zip_path)}  {zip_path.name}",
        f"{sha256_file(tgz_path)}  {tgz_path.name}",
    ]
    sums_path.write_text("\n".join(sums) + "\n", encoding="utf-8")

    print(f"Built {zip_path.name} ({zip_path.stat().st_size} bytes)")
    print(f"Built {tgz_path.name} ({tgz_path.stat().st_size} bytes)")
    print(sums_path.read_text("utf-8").strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
