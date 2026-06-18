#!/usr/bin/env python3
"""ARDEA entry point.

    python run.py --country SG --pillar 6

Thin wrapper over the Typer CLI so the mandated one-command invocation works
from a fresh clone (`pip install -e .` then `python run.py ...`).
"""

from __future__ import annotations

from ardea.cli import app

if __name__ == "__main__":
    app()
