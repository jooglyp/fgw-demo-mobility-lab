"""Remove local run outputs, traces and demo databases. Downloaded models are kept.

Only fixed paths under ``var/`` inside this repository are touched.
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ["var/runs", "var/traces", "var/demo", "var/load-test"]

for rel in TARGETS:
    path = ROOT / rel
    if path.is_dir():
        shutil.rmtree(path)
        print("removed", rel)
for path in (ROOT / "var").glob("demo.db*"):
    path.unlink()
    print("removed", path.relative_to(ROOT))
