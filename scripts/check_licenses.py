"""Fail if an installed runtime dependency has a licence outside the allowed list.

Runs offline against the packages in the environment. Development tools are checked too,
because they are installed by ``make install``. The inventory with versions is written to
``var/licenses.json``; the reviewed copy is ``docs/provenance.md``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# Permissive licences and the weak-copyleft ones whose terms are met by unmodified use.
ALLOWED = (
    "MIT",
    "BSD",
    "Apache",
    "ISC",
    "Python Software Foundation",
    "PSF",
    "Mozilla Public License 2.0",
    "MPL-2.0",
    "Unlicense",
    "CC0",
    "Zlib",
    "HPND",
    "LGPL",
)
# Packages whose metadata has no usable licence field. Each was checked by hand.
REVIEWED = {
    "fgw-demo-mobility-lab": "Apache-2.0 (this project)",
}


def main() -> int:
    raw = subprocess.run(
        [sys.executable, "-m", "piplicenses", "--format=json", "--with-system"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    rows = sorted(json.loads(raw), key=lambda r: r["Name"].lower())
    problems = []
    for row in rows:
        licence = row["License"]
        if row["Name"] in REVIEWED:
            row["License"] = REVIEWED[row["Name"]]
            continue
        if not any(token.lower() in licence.lower() for token in ALLOWED):
            problems.append(f"{row['Name']} {row['Version']}: {licence}")
    out = Path("var/licenses.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows)} packages checked, inventory written to {out}")
    if problems:
        print("Licences outside the allowed list:")
        for line in problems:
            print("  " + line)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
