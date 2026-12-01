#!/usr/bin/env python3
"""완료 기준이 그대로인 계획 단위 변경은 승인 없이 이유 한 줄로 진행한다."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
PLAN = (
    "- 하나 | 없음 | a.py | python3 a_test.py\n"
    "- 둘 | 없음 | b.py | python3 b_test.py\n"
)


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


class ReplanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-b", "feature/124")
        self.folder = self.root / ".team" / "sessions" / "124"
        self.folder.mkdir(parents=True)
        self.write_plan(PLAN)
        (self.folder / "state.md").write_text(
            "모드: 기능\n\n# 상태 124\n\n## 지금 상태\n\n시작\n\n"
            "## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n기다린다.\n",
            encoding="utf-8",
        )
        (self.folder / "log.md").write_text("# 로그 124\n", encoding="utf-8")
        board = self.root / ".team" / "board.md"
        board.write_text("- 124: 상태 시작, 담당 미정, 막힘 없음\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "기준")
        approved = run(self.root, "go", "124", "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_plan(self, plan: str) -> None:
        text = f"# 작업 124\n\n## 완료 기준\n\n- 그대로\n\n## 계획\n\n{plan}"
        (self.folder / "task.md").write_text(text, encoding="utf-8")

    def test_adding_a_unit_records_one_line_without_asking(self) -> None:
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        done = run(self.root, "replan", "124", "--reason", "단위를 나눈다")
        self.assertEqual(done.returncode, 0, done.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        recorded = [line for line in log.splitlines() if " 종료 재계획 " in line]
        self.assertEqual(len(recorded), 1)
        self.assertIn("이유 단위를 나눈다", recorded[0])
        self.assertIn("추가 셋", recorded[0])
        self.assertEqual(recorded[0].split()[2], "종료")

    def test_removing_a_unit_names_it(self) -> None:
        self.write_plan("- 둘 | 없음 | b.py | python3 b_test.py\n")
        removed = run(self.root, "replan", "124", "--reason", "하나를 뺀다")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("빼기 하나", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_reordering_units_names_the_new_order(self) -> None:
        self.write_plan(
            "- 둘 | 없음 | b.py | python3 b_test.py\n"
            "- 하나 | 없음 | a.py | python3 a_test.py\n"
        )
        ordered = run(self.root, "replan", "124", "--reason", "순서를 바꾼다")
        self.assertEqual(ordered.returncode, 0, ordered.stderr)
        self.assertIn("순서 둘,하나", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_changing_a_unit_file_names_it(self) -> None:
        self.write_plan(
            "- 하나 | 없음 | z.py | python3 a_test.py\n"
            "- 둘 | 없음 | b.py | python3 b_test.py\n"
        )
        files = run(self.root, "replan", "124", "--reason", "파일을 바꾼다")
        self.assertEqual(files.returncode, 0, files.stderr)
        self.assertIn("파일 하나", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_empty_or_broken_reason_does_not_proceed(self) -> None:
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        before_log = (self.folder / "log.md").read_text(encoding="utf-8")
        before_state = (self.folder / "state.md").read_text(encoding="utf-8")
        before_task = (self.folder / "task.md").read_bytes()
        empty = run(self.root, "replan", "124", "--reason", "  ")
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("이유가 없다", empty.stderr)
        broken = run(self.root, "replan", "124", "--reason", "첫 줄\n둘째 줄")
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("줄바꿈", broken.stderr)
        for mark in ("\u2028", "\u2029", "\v", "\f", "\x85", "\x1c", "\x1d", "\x1e"):
            reason = f"이{mark}유"
            done = run(self.root, "replan", "124", "--reason", reason)
            self.assertNotEqual(done.returncode, 0, repr(mark))
            self.assertIn("줄바꿈", done.stderr)
            again = run(self.root, "replan", "124", "--reason", reason)
            self.assertNotEqual(again.returncode, 0, repr(mark))
        self.assertEqual((self.folder / "log.md").read_text(encoding="utf-8"), before_log)
        self.assertEqual((self.folder / "state.md").read_text(encoding="utf-8"), before_state)
        self.assertEqual((self.folder / "task.md").read_bytes(), before_task)
        self.assertNotIn("재계획", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_issue_one_line_flattens_the_same_breaks(self) -> None:
        from issue_tracker import one_line

        self.assertEqual(one_line("a\r\nb"), "a  b")
        for mark in ("\u2028", "\u2029", "\v", "\f", "\x85", "\x1c", "\x1d", "\x1e"):
            flat = one_line(f"이{mark}유")
            self.assertEqual(flat.splitlines(), ["이 유"], repr(mark))

    def test_same_input_twice_stays_one_line(self) -> None:
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        first = run(self.root, "replan", "124", "--reason", "단위를 나눈다")
        second = run(self.root, "replan", "124", "--reason", "단위를 나눈다")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count(" 종료 재계획 "), 1)

    def test_changed_criteria_or_missing_plan_does_not_record(self) -> None:
        task = self.folder / "task.md"
        original = task.read_text(encoding="utf-8")
        task.write_text(original.replace("- 그대로", "- 달라짐"), encoding="utf-8")
        changed = run(self.root, "replan", "124", "--reason", "기준도 고친다")
        self.assertNotEqual(changed.returncode, 0)
        self.assertIn("완료 기준", changed.stderr)
        self.assertNotIn("재계획", (self.folder / "log.md").read_text(encoding="utf-8"))
        task.write_text(original, encoding="utf-8")
        git(self.root, "rm", "-q", ".team/sessions/124/task.md")
        git(self.root, "commit", "-m", "계획을 지운 기록")
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        missing = run(self.root, "replan", "124", "--reason", "이전을 못 읽는다")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("이전 계획", missing.stderr)
        self.assertNotIn("재계획", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_reason_secret_is_redacted_and_scope_stays(self) -> None:
        from orchestrator import is_failure_end
        from session_context import criteria_scope, log_has_go

        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        task_before = (self.folder / "task.md").read_bytes()
        done = run(self.root, "replan", "124", "--reason", "token=supersecretvalue")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.folder / "task.md").read_bytes(), task_before)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        state = (self.folder / "state.md").read_text(encoding="utf-8")
        self.assertNotIn("supersecretvalue", log)
        self.assertNotIn("supersecretvalue", state)
        self.assertIn("token=***", log)
        self.assertTrue(log_has_go(log))
        self.assertEqual(criteria_scope(task_before.decode("utf-8"), log), "그대로")
        recorded = [line for line in log.splitlines() if " 종료 재계획 " in line]
        self.assertEqual(len(recorded), 1)
        self.assertFalse(is_failure_end(recorded[0]))
        self.assertIn("Codex", recorded[0])
        started = run(self.root, "start-context")
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertIn("재계획", started.stdout)
        self.assertIn("token=***", started.stdout)
        self.assertNotIn("supersecretvalue", started.stdout)


if __name__ == "__main__":
    unittest.main()
