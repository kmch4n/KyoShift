"""Decisions of the Stop hook, run against throwaway Git repositories."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "stop_hook.py"
PASSING = "import pathlib\npathlib.Path('.run/ran').open('a').write('x')\n"
FAILING = PASSING + "print('E   assert 1 == 2')\nraise SystemExit(1)\n"


ENV = {key: value for key, value in os.environ.items() if key[:4] != "GIT_"}


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=root,
        env=ENV,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for folder in ("scripts", "src", "docs", ".run"):
        (root / folder).mkdir(parents=True)
    (root / ".gitignore").write_text(".run/\n")
    (root / "scripts" / "stop_hook.py").write_bytes(SCRIPT.read_bytes())
    (root / "scripts" / "check.py").write_text(PASSING)
    (root / "src" / "a.py").write_text("a = 1\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    git(root, "switch", "-qc", "task")
    return root


def stop(
    root: Path, active: bool = False, session: str = "s1", **env: str
) -> dict[str, Any]:
    result = subprocess.run(
        [sys.executable, root / "scripts" / "stop_hook.py"],
        input=json.dumps({"session_id": session, "stop_hook_active": active}),
        env=ENV | env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    output: dict[str, Any] = json.loads(result.stdout) if result.stdout else {}
    return output


def runs(root: Path) -> int:
    path = root / ".run" / "ran"
    return len(path.read_text()) if path.exists() else 0


def break_gate(root: Path) -> None:
    (root / "scripts" / "check.py").write_text(FAILING)


def test_unchanged_checkout_does_not_run_gate(repo: Path) -> None:
    assert stop(repo) == {}
    assert runs(repo) == 0


def test_documentation_change_does_not_run_gate(repo: Path) -> None:
    (repo / "docs" / "note.md").write_text("note\n")
    assert stop(repo) == {}
    assert runs(repo) == 0


def test_passing_content_is_checked_once(repo: Path) -> None:
    (repo / "src" / "a.py").write_text("a = 2\n")
    assert stop(repo) == {}
    assert stop(repo) == {}
    assert runs(repo) == 1
    (repo / "src" / "b.py").write_text("b = 1\n")
    assert stop(repo) == {}
    assert runs(repo) == 2


def test_failure_blocks_with_excerpt(repo: Path) -> None:
    break_gate(repo)
    output = stop(repo)
    assert output["decision"] == "block"
    assert "assert 1 == 2" in output["reason"]


def test_committed_failure_still_blocks(repo: Path) -> None:
    break_gate(repo)
    git(repo, "commit", "-qam", "broken")
    assert stop(repo)["decision"] == "block"


def test_releases_after_third_block_and_reports(repo: Path) -> None:
    break_gate(repo)
    outputs = [stop(repo, active=index > 0) for index in range(4)]
    assert [item.get("decision") for item in outputs] == ["block"] * 3 + [None]
    assert "assert 1 == 2" in outputs[3]["systemMessage"]


def test_new_turn_and_other_session_start_counting_again(repo: Path) -> None:
    break_gate(repo)
    for index in range(4):
        stop(repo, active=index > 0)
    assert stop(repo, active=False)["decision"] == "block"
    assert stop(repo, active=True, session="s2")["decision"] == "block"


def test_pass_resets_count(repo: Path) -> None:
    break_gate(repo)
    stop(repo)
    stop(repo, active=True)
    (repo / "scripts" / "check.py").write_text(PASSING + "# fixed\n")
    assert stop(repo, active=True) == {}
    break_gate(repo)
    outputs = [stop(repo, active=True) for _ in range(3)]
    assert all(item["decision"] == "block" for item in outputs)


@pytest.mark.parametrize("status", ["waiting", "blocked"])
def test_parked_task_may_stop(repo: Path, status: str) -> None:
    break_gate(repo)
    (repo / ".run" / "tasks").mkdir()
    record = repo / ".run" / "tasks" / "t.md"
    record.write_text(f"Branch: other\nStatus: {status}\n")
    assert stop(repo)["decision"] == "block"
    record.write_text(f"Branch: task\nStatus: {status}\n")
    assert "not verified" in stop(repo)["systemMessage"]


def test_missing_gate_is_never_a_silent_pass(repo: Path) -> None:
    (repo / "scripts" / "check.py").unlink()
    assert stop(repo)["decision"] == "block"


def test_unusable_repository_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "plain"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "stop_hook.py").write_bytes(SCRIPT.read_bytes())
    assert "could not verify" in stop(root)["systemMessage"]


def test_session_id_cannot_leave_state_folder(repo: Path) -> None:
    break_gate(repo)
    assert stop(repo, session="../../escape")["decision"] == "block"
    assert not list(repo.parent.glob("escape*"))


@pytest.mark.parametrize(
    "name", ["ruff.toml", "pytest.ini", "conftest.py", "tool.py", "docs/日本語.py"]
)
def test_any_other_new_file_runs_gate(repo: Path, name: str) -> None:
    (repo / name).write_text("")
    assert stop(repo) == {}
    assert runs(repo) == 1


def test_new_root_configuration_invalidates_earlier_pass(repo: Path) -> None:
    (repo / "src" / "a.py").write_text("a = 2\n")
    stop(repo)
    (repo / "ruff.toml").write_text("")
    stop(repo)
    assert runs(repo) == 2


def test_deletion_rename_and_detached_head_run_gate(repo: Path) -> None:
    git(repo, "mv", "src/a.py", "docs/a.py")
    stop(repo)
    git(repo, "commit", "-qam", "moved")
    git(repo, "switch", "-q", "--detach")
    git(repo, "rm", "-q", "docs/a.py")
    stop(repo)
    assert runs(repo) == 2


def test_unpushed_commit_on_main_runs_gate(repo: Path) -> None:
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "switch", "-q", "main")
    break_gate(repo)
    git(repo, "commit", "-qam", "unpushed")
    assert stop(repo)["decision"] == "block"


def test_foreign_git_environment_is_ignored(repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    break_gate(repo)
    output = stop(repo, GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
    assert output["decision"] == "block"


def test_change_during_gate_is_not_reported_as_verified(repo: Path) -> None:
    (repo / "scripts" / "check.py").write_text(
        PASSING + "pathlib.Path('src/late.py').write_text('x = 1')\n"
    )
    assert "changed during verification" in stop(repo)["systemMessage"]
    assert not (repo / ".run" / "hook" / "passed").exists()


def test_timeout_blocks_with_output_and_stops_children(repo: Path) -> None:
    hook = repo / "scripts" / "stop_hook.py"
    text = hook.read_text()
    assert "GATE_SECONDS = 240" in text
    hook.write_text(text.replace("GATE_SECONDS = 240", "GATE_SECONDS = 1"))
    (repo / "scripts" / "check.py").write_text(
        "import subprocess, sys\n"
        "print('started', flush=True)\n"
        "child = 'import time, pathlib; time.sleep(2); '\n"
        "child += \"pathlib.Path('.run/late').touch()\"\n"
        "subprocess.run([sys.executable, '-c', child])\n"
    )
    reason = stop(repo)["reason"]
    assert "started" in reason
    assert "did not finish within 1 seconds" in reason
    time.sleep(1.5)
    assert not (repo / ".run" / "late").exists()


def test_first_status_in_record_wins(repo: Path) -> None:
    break_gate(repo)
    (repo / ".run" / "tasks").mkdir()
    (repo / ".run" / "tasks" / "t.md").write_text(
        "Branch: task\nStatus: active\n\nHistory\nStatus: blocked\n"
    )
    assert stop(repo)["decision"] == "block"
