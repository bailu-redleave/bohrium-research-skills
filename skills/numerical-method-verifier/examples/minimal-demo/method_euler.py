#!/usr/bin/env python3
"""Synthetic candidate solver B: Explicit Euler for dy/dt = -y."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json


def run_euler(dt: float = 0.1, t_end: float = 1.0) -> float:
    y = 1.0
    steps = int(round(t_end / dt))
    for _ in range(steps):
        y += dt * (-y)
    return y


def main() -> int:
    p = argparse.ArgumentParser(description="Synthetic Explicit Euler solver demo")
    p.add_argument("--dt", type=float, default=0.1)
    args = p.parse_args()
    y_final = round(run_euler(dt=args.dt), 6)
    print(json.dumps({"method": "euler", "dt": args.dt, "y_final": y_final}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
