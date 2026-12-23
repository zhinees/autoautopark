#!/usr/bin/env python3
"""Copy the integration into the Hermes skill, which must be complete on its own."""

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "custom_components" / "autoautopark"
TARGET = ROOT / "skills" / "autoautopark" / "assets" / "autoautopark"

if TARGET.exists():
    shutil.rmtree(TARGET)
shutil.copytree(SOURCE, TARGET, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(
    ROOT / "apple-shortcuts" / "README.md",
    ROOT / "skills" / "autoautopark" / "references" / "iphone.md",
)
print(f"copied {sum(1 for p in TARGET.rglob('*') if p.is_file())} files")
