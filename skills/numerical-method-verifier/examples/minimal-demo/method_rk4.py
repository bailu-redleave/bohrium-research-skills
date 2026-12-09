#!/usr/bin/env python3
"""Synthetic candidate solver A: 4th-order Runge-Kutta for dy/dt = -y."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json


def run_rk4(dt: float = 0.1, t_end: float = 1.0) -> float:
    y = 1.0
    steps = int(round(t_end / dt))
    for _ in range(steps):
        k1 = -y
        k2 = -(y + 0.5 * dt * k1)
        k3 = -(y + 0.5 * dt * k2)
        k4 = -(y + dt * k3)
        y += (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
    return y


def main() -> int:
    p = argparse.ArgumentParser(description="Synthetic RK4 solver demo")
    p.add_argument("--dt", type=float, default=0.1)
    args = p.parse_args()
    y_final = round(run_rk4(dt=args.dt), 6)
    print(json.dumps({"method": "rk4", "dt": args.dt, "y_final": y_final}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
