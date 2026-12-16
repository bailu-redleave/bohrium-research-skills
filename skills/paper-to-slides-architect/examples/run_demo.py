#!/usr/bin/env python3
"""Run the synthetic example end to end in a separate directory."""

from pathlib import Path
import argparse
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([sys.executable, "-B", *map(str, args)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New or empty directory for the example")
    parser.add_argument("--no-preview", action="store_true", help="Skip optional slide rendering")
    args = parser.parse_args()
    folder = args.destination.resolve()
    if folder.is_relative_to(ROOT) or (
        folder.exists() and (not folder.is_dir() or any(folder.iterdir()))
    ):
        parser.error("Choose a new or empty folder outside this package.")
    src, work, out = (folder / name for name in ("input", "work", "output"))
    shutil.copytree(ROOT / "examples" / "minimal-demo", src)

    engine = ROOT / "scripts" / "ppt_engine.py"
    spec = ROOT / "assets" / "deck-spec-template.json"
    opts = ["--case", src / "sample-case.json", "--input", src, "--work", work, "--output", out]
    run(engine, "init", *opts)
    build = ["build", *opts, "--spec", spec, "--strict"]
    build.extend(["--index", work / "material-index.json"])
    if args.no_preview:
        build.append("--no-preview")
    run(engine, *build)
    run(out / "verify_delivery.py", "--input-dir", src)
    run(out / "verify_pptx_deck.py", out, src)
    print("Synthetic example verified.", out)


if __name__ == "__main__":
    main()
