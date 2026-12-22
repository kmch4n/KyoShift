"""Run the same non-mutating verification steps locally and in CI."""

import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PYTHON = (sys.executable, "-m")
# About half of the test time. The other pytest run takes every file not named here.
SEARCH_TESTS = ("tests/test_journeys.py", "tests/test_reference.py")
# Each group stops at its first failure. The groups share nothing, so they run together.
GROUPS = (
    (
        ROOT,
        (
            (*PYTHON, "ruff", "check", "."),
            (*PYTHON, "ruff", "format", "--check", "."),
            (*PYTHON, "mypy"),
            (*PYTHON, "pytest", *(f"--ignore={name}" for name in SEARCH_TESTS)),
        ),
    ),
    (ROOT, ((*PYTHON, "pytest", "-p", "no:cacheprovider", *SEARCH_TESTS),)),
    (
        WEB,
        (
            ("pnpm", "run", "format:check"),
            ("pnpm", "run", "types"),
            ("pnpm", "run", "build"),
            # Without pnpm in between, so that stopping it also stops its browsers.
            ("node_modules/.bin/playwright", "test"),
        ),
    ),
)


class Group:
    """Steps run one after another, with their output kept until the end."""

    def __init__(self, folder: Path, steps: tuple[tuple[str, ...], ...]) -> None:
        self.folder = folder
        self.steps = list(steps)
        self.output: IO[bytes] = tempfile.TemporaryFile()
        self.process: subprocess.Popen[bytes] | None = None
        self.code: int | None = None

    def advance(self) -> None:
        """Start the next step once the current one has passed."""
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            if code or not self.steps:
                self.code = code
                return
        step = self.steps.pop(0)
        shown = " ".join(Path(word).name for word in step)
        self.output.write(f"Running: {shown}\n".encode())
        self.output.flush()
        try:
            self.process = subprocess.Popen(
                step,
                cwd=self.folder,
                stdin=subprocess.DEVNULL,
                stdout=self.output,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            self.output.write(f"cannot run {step[0]}: {error.strerror}\n".encode())
            self.code = 1

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)  # Playwright cleans up on this.
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:  # Started where SIGINT is ignored.
                self.process.terminate()
                self.process.wait()

    def text(self) -> bytes:
        self.output.seek(0)
        return self.output.read()


def interrupted(signum: int, frame: object) -> None:
    raise SystemExit(128 + signum)


def main() -> int:
    signal.signal(signal.SIGTERM, interrupted)  # So that the groups are stopped too.
    if not (WEB / "node_modules").is_dir():
        print("web tools missing; run: pnpm --dir web install --frozen-lockfile")
        return 1
    groups = [Group(folder, steps) for folder, steps in GROUPS]
    try:
        while any(group.code is None for group in groups):
            for group in groups:
                if group.code is None:
                    group.advance()
            time.sleep(0.05)
    finally:
        for group in groups:
            group.stop()
    # A failure goes last, where a shortened log still shows it.
    for group in sorted(groups, key=lambda group: group.code != 0):
        sys.stdout.buffer.write(group.text())
    sys.stdout.flush()
    return next((group.code for group in groups if group.code), 0)


if __name__ == "__main__":
    raise SystemExit(main())
