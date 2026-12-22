"""Run the same non-mutating verification steps locally and in CI."""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    checks = (
        ("ruff", "check", "."),
        ("ruff", "format", "--check", "."),
        ("mypy",),
        ("pytest",),
    )
    for args in checks:
        print(f"Running: {' '.join(args)}", flush=True)
        result = subprocess.run([sys.executable, "-m", *args], cwd=root, check=False)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
