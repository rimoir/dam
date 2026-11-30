#!/usr/bin/env python3
"""review 명령이 제안 한 줄을 결정 칸에 올린다."""

import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
REQUEST = "https://github.com/rimoir/dam/issues/3"


def stall_log() -> str:
    stamp = (NOW - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"{stamp} Codex 시작 그대로\n"


def fresh_log() -> str:
    return NOW.strftime("%Y-%m-%dT%H:%M:%SZ") + " Codex 시작 방금\n"


def task(path: str) -> str:
    return f"## 계획\n단위 | 없음 | {path} | 시험\n"


def layout(root: Path, works: dict[str, tuple[str, str]], state: str | None = None) -> None:
    team = root / ".team"
    team.mkdir()
    lines = ["# 작업 현황"]
    for work_id in works:
        lines.append(f"- {work_id}: 상태 시작, 담당 dev, 막힘 없음")
    (team / "board.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for work_id, (plan, log) in works.items():
        folder = team / "sessions" / work_id
        folder.mkdir(parents=True)
        (folder / "task.md").write_text(plan, encoding="utf-8")
        (folder / "log.md").write_text(log, encoding="utf-8")
        (folder / "state.md").write_text(
            state
            or (
                f"# 상태 {work_id}\n\n## 지금 상태\n\n시작\n\n"
                "## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n남은 일\n"
            ),
            encoding="utf-8",
        )


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def decision_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index("## 결정")
    found = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            found.append(line)
    return found


class ReviewCommandTest(unittest.TestCase):
    def test_request_lands_one_line_and_twice_stays_one(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            layout(root, {"9": (task("a.py"), stall_log())})
            first = run(root, "review", "9", "--request", REQUEST)
            self.assertEqual(first.returncode, 0, first.stderr)
            state = (root / ".team" / "sessions" / "9" / "state.md").read_text(encoding="utf-8")
            lines = [line for line in decision_lines(state) if line.startswith("- 재검토 제안:")]
            self.assertEqual(len(lines), 1)
            self.assertIn(REQUEST, lines[0])
            self.assertIn("새 요청", lines[0])
            self.assertIn("버리기", lines[0])
            self.assertNotIn("\n", lines[0])
            second = run(root, "review", "9", "--request", REQUEST)
            self.assertEqual(second.returncode, 0, second.stderr)
            again = (root / ".team" / "sessions" / "9" / "state.md").read_text(encoding="utf-8")
            self.assertEqual(
                [line for line in decision_lines(again) if line.startswith("- 재검토 제안:")],
                lines,
            )

    def test_no_signal_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            layout(
                root,
                {
                    "9": (task("a.py"), fresh_log()),
                    "10": (task("b.py"), fresh_log()),
                },
            )
            before = (root / ".team" / "sessions" / "9" / "state.md").read_bytes()
            done = run(root, "review", "9")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((root / ".team" / "sessions" / "9" / "state.md").read_bytes(), before)

    def test_bad_issue_link_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            layout(root, {"9": (task("a.py"), fresh_log())})
            before = (root / ".team" / "sessions" / "9" / "state.md").read_bytes()
            done = run(root, "review", "9", "--request", "https://example.com/issues/3")
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual((root / ".team" / "sessions" / "9" / "state.md").read_bytes(), before)

    def test_over_limit_trims_without_passing_the_cap(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            body = "가" * 1670
            state = f"# 상태 1\n\n## 지금 상태\n\n{body}\n\n## 결정\n\n- 기존\n\n## 다음 할 일\n\n남음\n"
            works = {str(index): (task(f"f{index}.py"), stall_log()) for index in (1, 2, 3)}
            layout(root, works, state=state)
            done = run(root, "review", "1")
            self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
            text = (root / ".team" / "sessions" / "1" / "state.md").read_text(encoding="utf-8")
            self.assertLessEqual(len(text), 2000)
            proposal = [line for line in decision_lines(text) if line.startswith("- 재검토 제안:")]
            self.assertEqual(len(proposal), 1)
            self.assertIn("외", proposal[0])

    def test_rule_mentions_review_without_growing_a_line(self) -> None:
        rule = (ROOT / ".rulesync" / "rules" / "dam.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(rule.splitlines()), 50)
        self.assertIn("team-session.py review", rule)


if __name__ == "__main__":
    unittest.main()
