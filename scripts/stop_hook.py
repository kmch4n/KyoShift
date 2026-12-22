"""Claude Code Stop hook: return gate failures to the session, within a limit.

Verifies the checkout that contains this script. Writes only under .run/hook/.
"""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".run" / "hook"
PASSED = STATE / "passed"
# Markdown is documentation, which the spec leaves to CI.
GATED = (".", ":(exclude)*.md")
# A Git hook or wrapper may point these at another repository.
ENV = {key: value for key, value in os.environ.items() if key[:4] != "GIT_"}
MAX_BLOCKS = 3
GATE_SECONDS = 240
EXCERPT_CHARS = 4000


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        env=ENV,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def paths(*args: str) -> set[str]:
    return set(filter(None, git(*args, "-z", "--", *GATED).split("\0")))


def merge_base() -> str:
    """Prefer the remote branch so unpushed commits on main are verified too."""
    for branch in ("origin/main", "main"):
        try:
            return git("merge-base", "HEAD", branch).strip()
        except subprocess.CalledProcessError:
            continue
    raise RuntimeError("no main branch to compare with")


def has_gated_changes() -> bool:
    return bool(
        paths("diff", "--name-only", merge_base())
        or paths("ls-files", "--others", "--exclude-standard")
    )


def content_hash() -> str:
    digest = hashlib.sha256()
    names = paths("ls-files", "--cached", "--others", "--exclude-standard")
    for name in sorted(names):
        path = ROOT / name
        content = path.read_bytes() if path.is_file() else b"<absent>"
        digest.update(f"{name}\0{len(content)}\0".encode() + content)
    return digest.hexdigest()


def parked_status() -> str | None:
    """Return the status of this branch's task when it may stop unverified."""
    branch = git("branch", "--show-current").strip()
    for record in sorted((ROOT / ".run" / "tasks").glob("*.md")):
        text = record.read_text(encoding="utf-8")
        fields: dict[str, str] = {}
        for key, value in re.findall(
            r"^(Branch|Status):[ \t]*(\S+)", text, re.MULTILINE
        ):
            fields.setdefault(key, value)
        status = fields.get("Status")
        if fields.get("Branch") == branch and status in ("waiting", "blocked"):
            return status
    return None


def interrupted(signum: int, frame: object) -> None:
    raise SystemExit(128 + signum)


def run_gate() -> str | None:
    """Return None on success, otherwise the end of the gate's output."""
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, interrupted)
    late = ""
    with subprocess.Popen(
        [sys.executable, "scripts/check.py"],
        cwd=ROOT,
        env=ENV,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    ) as gate:
        try:
            output, _ = gate.communicate(timeout=GATE_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(gate.pid, signal.SIGKILL)
            output, _ = gate.communicate()
            late = f"\nThe gate did not finish within {GATE_SECONDS} seconds."
        except BaseException:
            os.killpg(gate.pid, signal.SIGKILL)
            raise
    if gate.returncode == 0:
        return None
    return output[-EXCERPT_CHARS:] + (late or f"\nExit code {gate.returncode}.")


def decide(event: dict[str, Any]) -> dict[str, str]:
    if not has_gated_changes():
        return {}
    content = content_hash()
    if PASSED.exists() and PASSED.read_text() == content:
        return {}
    if status := parked_status():
        return {"systemMessage": f"Task is {status}; current changes not verified."}

    STATE.mkdir(parents=True, exist_ok=True)
    session = hashlib.sha256(str(event.get("session_id")).encode()).hexdigest()[:16]
    counter = STATE / f"blocks-{session}"
    failure = run_gate()
    if failure is None:
        counter.unlink(missing_ok=True)
        if content_hash() != content:
            return {
                "systemMessage": "Files changed during verification; the current "
                "content is not verified."
            }
        PASSED.write_text(content)
        return {}

    continuing = bool(event.get("stop_hook_active")) and counter.exists()
    blocks = int(counter.read_text()) if continuing else 0
    if blocks >= MAX_BLOCKS:
        counter.unlink()
        return {
            "systemMessage": "scripts/check.py still fails after "
            f"{MAX_BLOCKS} returns to the session:\n{failure}"
        }
    counter.write_text(str(blocks + 1))
    return {
        "decision": "block",
        "reason": f"scripts/check.py fails ({blocks + 1}/{MAX_BLOCKS}). Fix the "
        "cause without weakening checks. If the task cannot continue, "
        "record it in .run/tasks/<task>.md with the lines 'Branch: <name>' and "
        f"'Status: blocked' or 'Status: waiting'.\n\n{failure}",
    }


def main() -> int:
    try:
        output = decide(json.load(sys.stdin))
    except Exception as error:  # A broken hook must be visible, not trap a session.
        output = {
            "systemMessage": f"Stop hook could not verify: {type(error).__name__}"
        }
    if output:
        print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
