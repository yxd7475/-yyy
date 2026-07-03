"""一键构建脚本：清理 → pyinstaller → 输出目录。

用法:
    python build.py
    python build.py --clean       # 强制清理后构建
    python build.py --onefile     # 单文件模式 (慢但单 exe)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
SPEC = ROOT / "build.spec"
ONEFILE_SPEC = ROOT / "build.onefile.spec"


def clean() -> None:
    for d in (BUILD_DIR, DIST_DIR):
        if d.exists():
            print(f"[clean] removing {d}")
            shutil.rmtree(d, ignore_errors=True)


def run_pyinstaller(spec: Path) -> int:
    cmd = [sys.executable, "-m", "PyInstaller",
           "--noconfirm",
           "--distpath", str(DIST_DIR),
           "--workpath", str(BUILD_DIR),
           str(spec)]
    print("[run]", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true", help="清理后构建")
    parser.add_argument("--onefile", action="store_true", help="单文件 exe (慢)")
    args = parser.parse_args()

    if args.clean:
        clean()

    spec = SPEC
    if args.onefile:
        if not ONEFILE_SPEC.exists():
            print(f"[err] {ONEFILE_SPEC} 不存在；请先用 --onedir 构建。")
            return 1
        spec = ONEFILE_SPEC

    rc = run_pyinstaller(spec)
    if rc != 0:
        print(f"[err] PyInstaller 失败 (exit={rc})")
        return rc

    out_dir = DIST_DIR / "GlassTranslator"
    print("[ok] 产物目录:", out_dir)
    if (out_dir / "GlassTranslator.exe").exists():
        print("[ok] exe:", out_dir / "GlassTranslator.exe")
    return 0


if __name__ == "__main__":
    sys.exit(main())
