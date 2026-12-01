#!/usr/bin/env python3
"""합치기와 버리기는 승인 기록이 있을 때만 통과하고 없으면 파일을 그대로 둔다."""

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


class ExecutionApprovalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for work_id in ("12", "15"):
            folder = self.root / ".team" / "sessions" / work_id
            folder.mkdir(parents=True)
            (folder / "task.md").write_text("# 작업\n", encoding="utf-8")
            (folder / "log.md").write_text("# 로그\n", encoding="utf-8")
            (folder / "state.md").write_text("# 상태\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_log(self, work_id: str, line: str) -> None:
        path = self.root / ".team" / "sessions" / work_id / "log.md"
        path.write_text(f"# 로그\n{line}\n", encoding="utf-8")

    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for path in (self.root / ".team").rglob("*"):
            if path.is_file():
                found[str(path.relative_to(self.root))] = path.read_bytes()
        return found

    def test_complete_records_pass_and_a_go_line_does_not_count(self) -> None:
        from session_context import log_has_go

        self.write_log("12", LINE)
        self.write_log("15", LINE)
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "sessions" / "12" / "result.md").write_text(
            "# 결과\n\n## 결과\n\n(아직 없음)\n",
            encoding="utf-8",
        )
        kept = run(
            self.root,
            "execute",
            "버리기",
            "--work",
            "12",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
            "--reason",
            "오래 멈췄다",
            "--link",
            "https://example.invalid/12",
        )
        self.assertEqual(kept.returncode, 0, kept.stderr)
        self.assertIn("통과", kept.stdout)
        self.assertIn("버림", (self.root / ".team" / "board.md").read_text(encoding="utf-8"))
        self.assertFalse(log_has_go((self.root / ".team" / "sessions" / "12" / "log.md").read_text(encoding="utf-8")))
        self.write_log("12", f"{NOW} Codex go 승인 기준선 abcdef123456")
        only_go = run(
            self.root,
            "execute",
            "버리기",
            "--work",
            "12",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
            "--reason",
            "오래 멈췄다",
            "--link",
            "https://example.invalid/12",
        )
        self.assertNotEqual(only_go.returncode, 0)
        self.assertIn("승인 기록", only_go.stderr)
        self.assertTrue(log_has_go((self.root / ".team" / "sessions" / "12" / "log.md").read_text(encoding="utf-8")))

    def test_each_missing_field_and_one_side_refuse_without_writing(self) -> None:
        gaps = {
            f"{NOW} Codex 재개 승인 시각 {NOW} 제안 3 항목 1": "사람",
            f"{NOW} Codex 재개 승인 사람 홍길동 제안 3 항목 1": "시각",
            f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 항목 1": "제안",
            f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 제안 3": "항목",
        }
        for line, needle in gaps.items():
            self.write_log("12", line)
            self.write_log("15", line)
            before = self.snapshot()
            done = run(
                self.root,
                "execute",
                "버리기",
                "--work",
                "12",
                "--proposal",
                "3",
                "--item",
                "1",
                "--now",
                NOW,
                "--reason",
                "오래 멈췄다",
                "--link",
                "https://example.invalid/12",
            )
            self.assertNotEqual(done.returncode, 0, line)
            self.assertIn(needle, done.stderr)
            self.assertIn("12", done.stderr)
            self.assertEqual(self.snapshot(), before)
        self.write_log("12", LINE)
        self.write_log("15", "# 로그만")
        before = self.snapshot()
        half = run(
            self.root,
            "execute",
            "합치기",
            "--receiver",
            "12",
            "--sender",
            "15",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
        )
        self.assertNotEqual(half.returncode, 0)
        self.assertIn("보내는 쪽", half.stderr)
        self.assertNotIn("받는 쪽", half.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_a_later_complete_line_passes(self) -> None:
        incomplete = f"{NOW} Codex 재개 승인 시각 {NOW} 제안 3 항목 1"
        self.write_log("12", incomplete + "\n" + LINE)
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "sessions" / "12" / "result.md").write_text(
            "# 결과\n\n## 결과\n\n(아직 없음)\n",
            encoding="utf-8",
        )
        done = run(
            self.root,
            "execute",
            "버리기",
            "--work",
            "12",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
            "--reason",
            "오래 멈췄다",
            "--link",
            "https://example.invalid/12",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("통과", done.stdout)
        self.assertIn("버림", (self.root / ".team" / "board.md").read_text(encoding="utf-8"))

    def test_empty_proposal_or_item_does_not_match_a_blank_field(self) -> None:
        before_cases = (
            (
                f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 항목 1",
                ("--proposal", "", "--item", "1"),
            ),
            (
                f"{NOW} Codex 재개 승인 사람 홍길동 시각 {NOW} 제안 3",
                ("--proposal", "3", "--item", ""),
            ),
        )
        for line, extra in before_cases:
            self.write_log("12", line)
            before = self.snapshot()
            done = run(
                self.root,
                "execute",
                "버리기",
                "--work",
                "12",
                *extra,
                "--now",
                NOW,
                "--reason",
                "오래 멈췄다",
                "--link",
                "https://example.invalid/12",
            )
            self.assertNotEqual(done.returncode, 0, extra)
            self.assertIn("12", done.stderr)
            self.assertEqual(self.snapshot(), before)

    def test_future_time_is_not_called_missing(self) -> None:
        self.write_log("12", LINE)
        before = self.snapshot()
        done = run(
            self.root,
            "execute",
            "버리기",
            "--work",
            "12",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            "2026-11-30T00:00:00Z",
            "--reason",
            "오래 멈췄다",
            "--link",
            "https://example.invalid/12",
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("아직", done.stderr)
        self.assertNotIn("시각이 없다", done.stderr)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
