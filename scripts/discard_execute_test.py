#!/usr/bin/env python3
"""승인된 버리기는 현황판을 버림으로 바꾸고 이유와 근거만 남긴다."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
NOW = "2026-12-01T00:00:00Z"
LINE = f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 제안 3 항목 1"
WORK = "12"
REASON = "오래 멈췄다"
LINK = "https://example.invalid/131"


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


class DiscardExecuteTest(unittest.TestCase):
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
        self.folder = self.root / ".team" / "sessions" / WORK
        self.folder.mkdir(parents=True)
        (self.folder / "task.md").write_text("# 작업 12\n\n## 완료 기준\n\n- 하나\n", encoding="utf-8")
        (self.folder / "state.md").write_text("# 상태 12\n", encoding="utf-8")
        (self.folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
        (self.folder / "result.md").write_text(
            "# 결과 12\n\n## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- (아직 없음)\n",
            encoding="utf-8",
        )
        (self.folder / "memo.txt").write_text("보존\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for path in (self.root / ".team").rglob("*"):
            if path.is_file():
                found[str(path.relative_to(self.root))] = path.read_bytes()
        return found

    def discard(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return run(
            self.root,
            "execute",
            "버리기",
            "--work",
            WORK,
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
            "--reason",
            REASON,
            "--link",
            LINK,
            *extra,
        )

    def test_discard_marks_board_and_keeps_the_folder(self) -> None:
        task = (self.folder / "task.md").read_bytes()
        state = (self.folder / "state.md").read_bytes()
        log = (self.folder / "log.md").read_bytes()
        memo = (self.folder / "memo.txt").read_bytes()
        done = self.discard()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("통과", done.stdout)
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("- 12: 상태 버림, 담당 미정, 막힘 없음, GitHub 열림\n", board)
        self.assertIn("- 15: 상태 시작, 담당 미정, 막힘 없음\n", board)
        result = (self.folder / "result.md").read_text(encoding="utf-8")
        self.assertIn(f"이유: {REASON}", result)
        self.assertIn(f"근거: {LINK}", result)
        self.assertIn("원래 상태: 진행", result)
        self.assertIn("되돌리기: 현황판 상태 칸을 진행", result)
        self.assertIn("## 교훈 후보", result)
        self.assertEqual((self.folder / "task.md").read_bytes(), task)
        self.assertEqual((self.folder / "state.md").read_bytes(), state)
        self.assertEqual((self.folder / "log.md").read_bytes(), log)
        self.assertEqual((self.folder / "memo.txt").read_bytes(), memo)
        self.assertTrue(self.folder.is_dir())
        started = run(self.root, "start-context")
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertNotIn("- 12:", started.stdout)
        self.assertIn("- 15:", started.stdout)

    def test_bom_result_keeps_one_section_and_the_old_text(self) -> None:
        original = "\ufeff## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- 남김\n"
        (self.folder / "result.md").write_text(original, encoding="utf-8")
        done = self.discard()
        self.assertEqual(done.returncode, 0, done.stderr)
        result = (self.folder / "result.md").read_text(encoding="utf-8")
        self.assertEqual(result.count("## 결과"), 1)
        self.assertTrue(result.startswith("\ufeff"))
        self.assertIn("PM 닫기:", result.splitlines()[0])
        self.assertIn(f"이유: {REASON}", result)
        self.assertIn(f"근거: {LINK}", result)
        self.assertIn("원래 상태: 진행", result)
        self.assertIn("## 교훈 후보", result)
        self.assertIn("- 남김", result)

    def test_missing_reason_link_approval_or_worker_writes_nothing(self) -> None:
        before = self.snapshot()
        missing_reason = self.discard("--reason", "  ")
        self.assertNotEqual(missing_reason.returncode, 0)
        self.assertIn("이유", missing_reason.stderr)
        self.assertEqual(self.snapshot(), before)
        missing_link = self.discard("--link", "")
        self.assertNotEqual(missing_link.returncode, 0)
        self.assertIn("근거", missing_link.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.folder / "log.md").write_text("# 로그\n", encoding="utf-8")
        before = self.snapshot()
        refused = self.discard()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("승인", refused.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
        folder = self.root / ".team" / "orchestrator"
        folder.mkdir()
        (folder / "fake-1.json").write_text(
            json.dumps(
                {
                    "ok": "예",
                    "handle": "fake-1",
                    "state": "대기",
                    "line": "",
                    "reason": "",
                    "work": WORK,
                }
            ),
            encoding="utf-8",
        )
        before = self.snapshot()
        running = self.discard()
        self.assertNotEqual(running.returncode, 0)
        self.assertIn("워커", running.stderr)
        self.assertIn("12", running.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_missing_or_short_board_line_names_the_target(self) -> None:
        (self.root / ".team" / "board.md").write_text(
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        missing = self.discard()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("대상 현황판 줄이 없다", missing.stderr)
        self.assertNotIn("보내는 쪽", missing.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.root / ".team" / "board.md").write_text("- 12: 상태 진행\n", encoding="utf-8")
        before = self.snapshot()
        short = self.discard()
        self.assertNotEqual(short.returncode, 0)
        self.assertIn("대상 현황판 줄을 상태만 바꿀 수 없다", short.stderr)
        self.assertNotIn("보내는 쪽", short.stderr)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
