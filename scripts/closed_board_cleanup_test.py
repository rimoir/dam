#!/usr/bin/env python3
"""GitHub에서 이미 닫힌 작업은 현황판 상태가 완료이고 시작 출력의 열린 줄이 아니다."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
sys.path.insert(0, str(ROOT / "scripts"))

CLOSED = (
    "46",
    "60",
    "61",
    "62",
    "63",
    "64",
    "66",
    "67",
    "68",
    "69",
    "70",
    "72",
    "73",
    "74",
    "75",
    "76",
    "77",
    "78",
    "79",
    "80",
    "81",
    "82",
    "84",
    "85",
    "86",
    "116",
    "117",
    "118",
    "119",
    "120",
    "121",
    "123",
    "124",
    "125",
    "126",
    "136",
    "137",
    "127",
    "128",
    "129",
    "130",
    "131",
    "132",
    "133",
    "134",
)
UNASSIGNED = {"124", "125", "126", "136", "137", "127", "128", "129", "130", "131", "132", "133", "134"}
STILL_OPEN = {
    "42": "- 42: 상태 진행, 담당 cursor, 막힘 없음",
    "113": "- 113: 상태 시작, 담당 cursor, 막힘 없음",
    "2026-11-26-ci-dispatch": "- 2026-11-26-ci-dispatch: 상태 진행, 담당 cursor, 막힘 없음",
}


def start_context() -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["GITHUB_HEAD_REF"] = "topic-none"
    return subprocess.run(
        [sys.executable, str(SCRIPT), "start-context"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


class ClosedBoardCleanupTest(unittest.TestCase):
    def test_closed_works_are_done_and_absent_from_open_lines(self) -> None:
        from session_context import open_board_lines

        board = (ROOT / ".team" / "board.md").read_text(encoding="utf-8")
        lines = {line.split(":", 1)[0][2:]: line for line in board.splitlines() if line.startswith("- ")}
        for work_id in CLOSED:
            owner = "미정" if work_id in UNASSIGNED else "cursor"
            self.assertEqual(
                lines[work_id],
                f"- {work_id}: 상태 완료, 담당 {owner}, 막힘 없음",
            )
            self.assertTrue((ROOT / ".team" / "sessions" / work_id).is_dir())
        for work_id, expected in STILL_OPEN.items():
            self.assertEqual(lines[work_id], expected)
        open_ids = [work_id for work_id, _line in open_board_lines(ROOT)]
        self.assertEqual(set(open_ids), set(STILL_OPEN))
        self.assertEqual(len(open_ids), len(STILL_OPEN))
        started = start_context()
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertLessEqual(len(started.stdout), 4000)
        for work_id, expected in STILL_OPEN.items():
            self.assertIn(expected, started.stdout)
        for work_id in CLOSED:
            self.assertNotIn(f"- {work_id}:", started.stdout)
        self.assertIn("열린 줄 3", started.stdout)


if __name__ == "__main__":
    unittest.main()
