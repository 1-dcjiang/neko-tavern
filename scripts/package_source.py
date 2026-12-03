"""打包源码归档：dist/neko_tavern-<version>.zip + sha256 校验和。

用法：

    python scripts/package_source.py <version>

注意：`.neko-plugin` 交付产物需由官方打包工具链（`neko-plugin build`）生成，
本脚本只打包源码归档，供备份 / 审阅 / 后续打包使用。
"""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

EXCLUDE_DIRS = {".git", ".github", ".venv", "dist", "__pycache__",
                ".pytest_cache", ".ruff_cache", ".mypy_cache", ".idea", ".vscode"}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".egg-info"}


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python scripts/package_source.py <version>")
        return 1
    version = sys.argv[1]

    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in EXCLUDE_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix in EXCLUDE_SUFFIX:
            continue
        files.append(path)
    files.sort(key=lambda p: p.relative_to(ROOT).as_posix())

    DIST.mkdir(exist_ok=True)
    archive = DIST / f"neko_tavern-{version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, path.relative_to(ROOT).as_posix())

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sidecar = archive.with_suffix(".zip.sha256")
    sidecar.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")

    print(f"打包完成: {archive.relative_to(ROOT)}")
    print(f"sha256: {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
