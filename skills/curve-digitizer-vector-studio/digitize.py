#!/usr/bin/env python3
"""Root-level CLI entry point forwarding `digitize.py <image> <meta.json> <output_dir>` to scripts/digitize.py."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import pathlib

SCRIPTS = pathlib.Path(__file__).resolve().parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from digitize import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
