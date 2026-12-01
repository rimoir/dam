#!/usr/bin/env python3
"""완료 기준이 바뀌면 재계획은 쓰지 않고 승인 기록 줄을 다시 남기게 한다."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
sys.path.insert(0, str(ROOT / "scripts"))
PLAN = (
    "- 하나 | 없음 | a.py | python3 a_test.py\n"
    "- 둘 | 없음 | b.py | python3 b_test.py\n"
)
ASK = "python3 scripts/team-session.py go 125 --tool Codex"


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("GITHUB_HEAD_REF", None)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def git(root: Path, *args: str) -> None:
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "Test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr or done.stdout)


class ReplanScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-b", "feature/125")
        self.folder = self.root / ".team" / "sessions" / "125"
        self.folder.mkdir(parents=True)
        self.write_criteria("- 하나\n- 둘\n")
        (self.folder / "state.md").write_text(
            "모드: 기능\n\n# 상태 125\n\n## 지금 상태\n\n시작\n\n"
            "## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n기다린다.\n",
            encoding="utf-8",
        )
        (self.folder / "log.md").write_text("# 로그 125\n", encoding="utf-8")
        (self.root / ".team" / "board.md").write_text(
            "- 125: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "기준")
        approved = run(self.root, "go", "125", "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_criteria(self, criteria: str, plan: str = PLAN) -> None:
        text = f"# 작업 125\n\n## 완료 기준\n\n{criteria}\n## 계획\n\n{plan}"
        (self.folder / "task.md").write_text(text, encoding="utf-8")

    def assert_refused(self, stderr: str, *needles: str) -> None:
        self.assertIn("HR P 승인이 필요하다", stderr)
        self.assertIn(ASK, stderr)
        for needle in needles:
            self.assertIn(needle, stderr)

    def assert_unwritten(self, log: str, state: str, task: bytes) -> None:
        self.assertEqual((self.folder / "log.md").read_text(encoding="utf-8"), log)
        self.assertEqual((self.folder / "state.md").read_text(encoding="utf-8"), state)
        self.assertEqual((self.folder / "task.md").read_bytes(), task)
        self.assertNotIn("재계획", log)

    def test_one_character_criteria_change_asks_and_writes_nothing(self) -> None:
        self.write_criteria("- 한개\n- 둘\n")
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        state = (self.folder / "state.md").read_text(encoding="utf-8")
        task = (self.folder / "task.md").read_bytes()
        done = run(self.root, "replan", "125", "--reason", "글자를 고친다")
        self.assertNotEqual(done.returncode, 0)
        self.assert_refused(done.stderr, "빠진 줄: - 하나", "더한 줄: - 한개")
        self.assert_unwritten(log, state, task)

    def test_added_and_removed_criteria_lines_are_named(self) -> None:
        self.write_criteria("- 하나\n- 둘\n- 셋\n")
        added = run(self.root, "replan", "125", "--reason", "기준을 더한다")
        self.assertNotEqual(added.returncode, 0)
        self.assert_refused(added.stderr, "더한 줄: - 셋")
        self.assertNotIn("재계획", (self.folder / "log.md").read_text(encoding="utf-8"))
        self.write_criteria("- 둘\n")
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        state = (self.folder / "state.md").read_text(encoding="utf-8")
        task = (self.folder / "task.md").read_bytes()
        removed = run(self.root, "replan", "125", "--reason", "기준을 뺀다")
        self.assertNotEqual(removed.returncode, 0)
        self.assert_refused(removed.stderr, "빠진 줄: - 하나")
        self.assert_unwritten(log, state, task)

    def test_crlf_criteria_still_asks_without_writing(self) -> None:
        path = self.folder / "task.md"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        state = (self.folder / "state.md").read_text(encoding="utf-8")
        task = path.read_bytes()
        done = run(self.root, "replan", "125", "--reason", "줄끝만 바꾼다")
        self.assertNotEqual(done.returncode, 0)
        self.assert_refused(done.stderr, "완료 기준 바이트가 기준선과 다르다")
        self.assert_unwritten(log, state, task)

    def test_go_after_the_refusal_records_the_new_baseline(self) -> None:
        self.write_criteria("- 한개\n- 둘\n", PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        refused = run(self.root, "replan", "125", "--reason", "범위가 바뀐다")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("HR P 승인이 필요하다", refused.stderr)
        approved = run(self.root, "go", "125", "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)
        done = run(self.root, "replan", "125", "--reason", "단위를 더한다")
        self.assertEqual(done.returncode, 0, done.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count(" 기준선 "), 2)
        self.assertEqual(log.count(" 종료 재계획 "), 1)

    def test_outside_plan_dirty_code_and_unknown_unit_still_stop(self) -> None:
        self.write_criteria(
            "- 하나\n- 둘\n",
            PLAN + "\n## 계획 밖\n\n- 새단위 | 없음 | b.py | python3 b_test.py\n",
        )
        outside = run(self.root, "plan-check", "125")
        self.assertNotEqual(outside.returncode, 0)
        self.assertIn("계획 밖 단위다: 새단위", outside.stderr)

        fresh = Path(tempfile.mkdtemp())
        try:
            git(fresh, "init", "-b", "feature/125")
            (fresh / "a.py").write_text("x = 1\n", encoding="utf-8")
            folder = fresh / ".team" / "sessions" / "125"
            folder.mkdir(parents=True)
            (folder / "task.md").write_text(
                "# 작업\n\n## 완료 기준\n\n- 하나\n\n## 계획\n\n"
                "- 읽기 | 없음 | a.py | python3 a_test.py\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text("# 로그\n", encoding="utf-8")
            git(fresh, "add", ".")
            git(fresh, "commit", "-m", "기준")
            (fresh / "a.py").write_text("x = 2\n", encoding="utf-8")
            dirty = run(fresh, "plan-check", "125")
            self.assertNotEqual(dirty.returncode, 0)
            self.assertIn("go 전에 코드가 바뀌었다: a.py", dirty.stderr)
        finally:
            subprocess.run(["rm", "-rf", str(fresh)], check=False)

        from orchestrator import admit_work

        self.write_criteria("- 하나\n- 둘\n")
        decision = admit_work(self.root, "125", selected=["없는단위"])
        self.assertIn("계획에 없는 단위다: 없는단위", decision["reason"])


if __name__ == "__main__":
    unittest.main()
