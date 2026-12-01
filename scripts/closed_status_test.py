#!/usr/bin/env python3
"""합침과 버림은 닫힌 상태라 시작 출력의 열린 줄이 아니다."""

import importlib.util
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

OPEN = "- 11: 상태 시작, 담당 dev, 막힘 없음"
CLOSED_LINES = (
    "- 12: 상태 완료, 담당 dev, 막힘 없음",
    "- 13: 상태 닫힘, 담당 dev, 막힘 없음",
    "- 14: 상태 합침(받는 쪽), 담당 dev, 막힘 없음",
    "- 15: 상태 합침(12), 담당 dev, 막힘 없음",
    "- 16: 상태 합침(), 담당 dev, 막힘 없음",
    "- 17: 상태 합침(합침(12)), 담당 dev, 막힘 없음",
    "- 18: 상태 합침( 12 ), 담당 dev, 막힘 없음",
    "- 19: 상태 버림, 담당 dev, 막힘 없음",
)
STILL_OPEN = "- 20: 상태 합침, 담당 dev, 막힘 없음"


def run(root: Path, *args: str, head: str = "") -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if head:
        env["GITHUB_HEAD_REF"] = head
    else:
        env.pop("GITHUB_HEAD_REF", None)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def board_command():
    spec = importlib.util.spec_from_file_location(
        "board_helpers", ROOT / "scripts" / "team-session_test.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.board_cmd


class ClosedBoardStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        team = self.root / ".team"
        team.mkdir()
        lines = [OPEN, *CLOSED_LINES, STILL_OPEN]
        (team / "board.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        folder = team / "sessions" / "11"
        folder.mkdir(parents=True)
        (folder / "state.md").write_text(
            "모드: 기능\n\n# 상태 11\n\n## 지금 상태\n\n시작\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_start_hides_merged_and_discarded_lines(self) -> None:
        done = run(self.root, "start-context", head="cursor/11")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(OPEN, done.stdout)
        self.assertIn(STILL_OPEN, done.stdout)
        self.assertIn("시작", done.stdout)
        for line in CLOSED_LINES:
            self.assertNotIn(line, done.stdout)
        self.assertNotIn("열린 줄 10", done.stdout)
        self.assertLessEqual(len(done.stdout), 4000)

    def test_refresh_keeps_merged_and_discarded_words(self) -> None:
        board_cmd = board_command()
        spec = {
            "issues": {str(number): {"state": "CLOSED"} for number in range(11, 21)},
            "prs": [],
        }
        (self.root / "gh-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        done = board_cmd(self.root, spec)
        self.assertEqual(done.returncode, 0, done.stderr)
        text = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("상태 합침(받는 쪽),", text)
        self.assertIn("상태 합침(12),", text)
        self.assertIn("상태 합침(),", text)
        self.assertIn("상태 합침(합침(12)),", text)
        self.assertIn("상태 합침( 12 ),", text)
        self.assertIn("상태 버림,", text)
        self.assertIn("상태 완료,", text)
        self.assertIn("상태 닫힘,", text)
        self.assertIn("상태 시작,", text)
        self.assertNotIn("상태 완료, 담당 dev, 막힘 없음\n- 14:", text)
        for number in range(11, 21):
            self.assertIn(f"- {number}:", text)
            self.assertIn("GitHub 닫힘", text)
        again = run(self.root, "start-context", head="cursor/11")
        self.assertEqual(again.returncode, 0, again.stderr)
        for line in CLOSED_LINES:
            self.assertNotIn(line.split(", 담당", 1)[0], again.stdout)


if __name__ == "__main__":
    unittest.main()
