#!/usr/bin/env python3
"""승인된 합치기는 보낸 쪽을 합침으로 바꾸고 완료 기준만 옮긴다."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
sys.path.insert(0, str(ROOT / "scripts"))
NOW = "2026-12-01T00:00:00Z"
LINE = f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 제안 3 항목 1"
SENDER = "12"
RECEIVER = "15"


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


class MergeExecuteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        board = self.root / ".team" / "board.md"
        board.parent.mkdir(parents=True)
        board.write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음, GitHub 열림\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        self.sender = self._work(
            SENDER,
            "# 작업 12\n\n## 완료 기준\n\n- 하나\n- 둘\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            "# 결과 12\n\n## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- (아직 없음)\n",
        )
        self.receiver = self._work(
            RECEIVER,
            "# 작업 15\n\n## 완료 기준\n\n- 기존\n\n## 계획\n\n- 남김 | 없음 | b.py | python3 b_test.py\n",
            "# 결과 15\n\n## 결과\n\n(아직 없음)\n",
        )
        (self.sender / "memo.txt").write_text("보존\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _work(self, work_id: str, task: str, result: str) -> Path:
        folder = self.root / ".team" / "sessions" / work_id
        folder.mkdir(parents=True)
        (folder / "task.md").write_text(task, encoding="utf-8")
        (folder / "result.md").write_text(result, encoding="utf-8")
        state = f"# 상태 {work_id}\n"
        if work_id == RECEIVER:
            state = (
                "# 상태 15\n\n## 결정\n\n"
                "- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 보내는 쪽: 작업 12 "
                "넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준 - 하나 - 둘\n"
            )
        (folder / "state.md").write_text(state, encoding="utf-8")
        (folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
        return folder

    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for path in (self.root / ".team").rglob("*"):
            if path.is_file():
                found[str(path.relative_to(self.root))] = path.read_bytes()
        return found

    def merge(self) -> subprocess.CompletedProcess[str]:
        return run(
            self.root,
            "execute",
            "합치기",
            "--receiver",
            RECEIVER,
            "--sender",
            SENDER,
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
        )

    def test_merge_moves_criteria_and_keeps_the_sender(self) -> None:
        from session_context import criteria_scope

        approved = run(self.root, "go", RECEIVER, "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)
        sender_task = (self.sender / "task.md").read_bytes()
        sender_state = (self.sender / "state.md").read_bytes()
        sender_log = (self.sender / "log.md").read_bytes()
        receiver_log = (self.receiver / "log.md").read_bytes()
        done = self.merge()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("통과", done.stdout)
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("- 12: 상태 합침(15), 담당 미정, 막힘 없음, GitHub 열림\n", board)
        self.assertIn("- 15: 상태 시작, 담당 미정, 막힘 없음\n", board)
        receiver_task = (self.receiver / "task.md").read_text(encoding="utf-8")
        self.assertIn("- 기존\n", receiver_task)
        self.assertIn("- (작업 12에서) 하나\n", receiver_task)
        self.assertIn("- (작업 12에서) 둘\n", receiver_task)
        self.assertIn("## 계획\n", receiver_task)
        self.assertEqual((self.sender / "task.md").read_bytes(), sender_task)
        self.assertEqual((self.sender / "state.md").read_bytes(), sender_state)
        self.assertEqual((self.sender / "log.md").read_bytes(), sender_log)
        self.assertEqual((self.sender / "memo.txt").read_text(encoding="utf-8"), "보존\n")
        self.assertTrue(self.sender.is_dir())
        result = (self.sender / "result.md").read_text(encoding="utf-8")
        self.assertIn("이유", result)
        self.assertIn("되돌리", result)
        self.assertIn("진행", result)
        self.assertIn("(작업 12에서)", result)
        self.assertIn("## 교훈 후보", result)
        self.assertEqual((self.receiver / "log.md").read_bytes(), receiver_log)
        self.assertEqual(criteria_scope(receiver_task, receiver_log.decode("utf-8")), "바뀜")
        started = run(self.root, "start-context")
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertNotIn("- 12:", started.stdout)
        self.assertIn("- 15:", started.stdout)

    def test_missing_approval_or_running_worker_writes_nothing(self) -> None:
        (self.sender / "log.md").write_text("# 로그\n", encoding="utf-8")
        before = self.snapshot()
        refused = self.merge()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("승인", refused.stderr)
        self.assertIn("12", refused.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.sender / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
        folder = self.root / ".team" / "orchestrator"
        folder.mkdir()
        (folder / "fake-1.json").write_text(
            json.dumps(
                {
                    "ok": "예",
                    "handle": "fake-1",
                    "state": "진행",
                    "line": "",
                    "reason": "",
                    "work": SENDER,
                }
            ),
            encoding="utf-8",
        )
        before = self.snapshot()
        running = self.merge()
        self.assertNotEqual(running.returncode, 0)
        self.assertIn("워커", running.stderr)
        self.assertIn("12", running.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_discard_still_writes_nothing(self) -> None:
        before = self.snapshot()
        done = run(
            self.root,
            "execute",
            "버리기",
            "--work",
            SENDER,
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("이유", done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_missing_sender_line_keeps_the_merge_wording(self) -> None:
        (self.root / ".team" / "board.md").write_text(
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        missing = self.merge()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("보내는 쪽 현황판 줄이 없다", missing.stderr)
        self.assertNotIn("대상 현황판", missing.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_bom_heading_stays_one_section_and_replan_refuses(self) -> None:
        from session_context import criteria_section

        task = "\ufeff## 완료 기준\n\n- 기존\n\n## 계획\n\n- 남김 | 없음 | b.py | python3 b_test.py\n"
        (self.receiver / "task.md").write_text(task, encoding="utf-8")
        (self.receiver / "state.md").write_text(
            "모드: 기능\n\n# 상태 15\n\n## 지금 상태\n\n시작\n\n"
            "## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 보내는 쪽: 작업 12 "
            "넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준 - 하나 - 둘\n\n"
            "## 다음 할 일\n\n기다린다.\n",
            encoding="utf-8",
        )
        git(self.root, "init", "-b", "feature/15")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "기준")
        approved = run(self.root, "go", RECEIVER, "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)
        done = self.merge()
        self.assertEqual(done.returncode, 0, done.stderr)
        merged = (self.receiver / "task.md").read_text(encoding="utf-8")
        self.assertEqual(merged.count("## 완료 기준"), 1)
        section = criteria_section(merged)
        self.assertIsNotNone(section)
        self.assertIn("- (작업 12에서) 하나", section or "")
        path = self.receiver / "task.md"
        path.write_text(
            merged.replace(
                "- 남김 | 없음 | b.py | python3 b_test.py\n",
                "- 남김 | 없음 | b.py | python3 b_test.py\n"
                "- 추가 | 없음 | c.py | python3 c_test.py\n",
            ),
            encoding="utf-8",
        )
        log_before = (self.receiver / "log.md").read_text(encoding="utf-8")
        refused = run(self.root, "replan", RECEIVER, "--reason", "단위를 더한다")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("HR P 승인이 필요하다", refused.stderr)
        self.assertNotIn("종료 재계획", (self.receiver / "log.md").read_text(encoding="utf-8"))
        self.assertEqual((self.receiver / "log.md").read_text(encoding="utf-8"), log_before)

    def test_undo_sentence_names_the_moved_line_prefix(self) -> None:
        done = self.merge()
        self.assertEqual(done.returncode, 0, done.stderr)
        result = (self.sender / "result.md").read_text(encoding="utf-8")
        self.assertIn("`- (작업 12에서)`로 시작하는 줄", result)
        moved = [
            line
            for line in (self.receiver / "task.md").read_text(encoding="utf-8").splitlines()
            if "하나" in line or "둘" in line
        ]
        self.assertTrue(moved)
        for line in moved:
            self.assertTrue(line.startswith("- (작업 12에서)"))


if __name__ == "__main__":
    unittest.main()
