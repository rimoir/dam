#!/usr/bin/env python3
"""제안 한 줄 외에는 노트가 그대로이고 시작 출력이 상한 안이다."""

import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
REQUEST = "https://github.com/rimoir/dam/issues/3"
SHORTEN = "상한을 넘었다. 상태 파일 또는 시작 주입을 줄여라.\n"


def stall_log() -> str:
    stamp = (datetime.now(timezone.utc) - timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"{stamp} Codex 시작 그대로\n"


def digest(path: Path) -> str:
    if not path.is_file():
        return "없음"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(root: Path, *args: str, branch: str = "") -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if branch:
        env["GITHUB_HEAD_REF"] = branch
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


class ReviewGuardTest(unittest.TestCase):
    def _repo(self, kind: str = "small") -> tuple[Path, tempfile.TemporaryDirectory[str]]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        team = root / ".team"
        lines = ["# 작업 현황"]
        if kind == "small":
            lines.append("- 121: 상태 시작, 담당 dev, 막힘 없음")
            pad = 20
        else:
            # 제안 전 시작 출력은 4,000자 안이고, 제안 줄을 그대로 쓰면 넘는다.
            for index in range(1, 36):
                lines.append(f"- {index}: 상태 시작, 담당 dev, 막힘 없음, 여분 {'가' * 50}")
            lines.append("- 121: 상태 시작, 담당 dev, 막힘 없음, 여분 " + ("가" * 50))
            pad = 900 if kind == "boundary" else 1100
        team.mkdir()
        (team / "board.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        folder = team / "sessions" / "121"
        folder.mkdir(parents=True)
        (folder / "task.md").write_text("## 계획\n단위 | 없음 | a.py | 시험\n", encoding="utf-8")
        (folder / "log.md").write_text(stall_log(), encoding="utf-8")
        (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
        (folder / "state.md").write_text(
            f"# 상태 121\n\n## 지금 상태\n\n{'가' * pad}\n\n## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n남음\n",
            encoding="utf-8",
        )
        return root, tmp

    def test_review_changes_only_the_proposal_line_and_not_github(self) -> None:
        root, tmp = self._repo()
        try:
            watched = {
                "board": root / ".team" / "board.md",
                "task": root / ".team" / "sessions" / "121" / "task.md",
                "result": root / ".team" / "sessions" / "121" / "result.md",
                "log": root / ".team" / "sessions" / "121" / "log.md",
            }
            before = {name: digest(path) for name, path in watched.items()}
            state_before = (root / ".team" / "sessions" / "121" / "state.md").read_text(encoding="utf-8")
            spec = importlib.util.spec_from_file_location("team_session_guard", SCRIPT)
            assert spec is not None and spec.loader is not None
            team_session = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(team_session)
            calls: list[str] = []

            class Fake:
                def comment(self, *args, **kwargs) -> None:
                    calls.append("comment")

                def close_issue(self, *args, **kwargs) -> None:
                    calls.append("close")

                def comment_on_pull(self, *args, **kwargs) -> None:
                    calls.append("pull")

                def merge_squash(self, *args, **kwargs) -> None:
                    calls.append("merge")

            original = team_session.load_tracker
            team_session.load_tracker = lambda *args, **kwargs: Fake()
            try:
                os.environ["TEAM_ROOT"] = str(root)
                text = team_session.run_review(root, "121", REQUEST)
            finally:
                team_session.load_tracker = original
                os.environ.pop("TEAM_ROOT", None)
            self.assertEqual(calls, [])
            self.assertIn("재검토 제안", text)
            after = {name: digest(path) for name, path in watched.items()}
            self.assertEqual(after, before)
            state_after = (root / ".team" / "sessions" / "121" / "state.md").read_text(encoding="utf-8")
            self.assertNotEqual(state_after, state_before)
            self.assertIn("- 재검토 제안:", state_after)
            self.assertNotIn("- (아직 없음)", state_after)
        finally:
            tmp.cleanup()

    def test_start_output_stays_inside_the_limit_after_the_proposal(self) -> None:
        root, tmp = self._repo("boundary")
        try:
            before = run(root, "start-context", branch="cursor/121")
            self.assertEqual(before.returncode, 0, before.stderr)
            self.assertNotEqual(before.stdout, SHORTEN)
            self.assertLessEqual(len(before.stdout), 4000)
            done = run(root, "review", "121", "--request", REQUEST)
            self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
            self.assertIn("외", done.stdout)
            started = run(root, "start-context", branch="cursor/121")
            self.assertEqual(started.returncode, 0, started.stderr)
            self.assertNotEqual(started.stdout, SHORTEN)
            self.assertLessEqual(len(started.stdout), 4000)
            self.assertIn("재검토 제안", started.stdout)
        finally:
            tmp.cleanup()

    def _limit_repo(self, pad: int) -> tuple[Path, tempfile.TemporaryDirectory[str]]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        team = root / ".team"
        lines = ["# 작업 현황"]
        for index in range(1, 36):
            lines.append(f"- {index}: 상태 시작, 담당 dev, 막힘 없음, 여분 {'나' * 25}")
        lines.append("- 121: 상태 시작, 담당 dev, 막힘 없음, 여분 " + ("나" * 25))
        team.mkdir()
        (team / "board.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        folder = team / "sessions" / "121"
        folder.mkdir(parents=True)
        (folder / "task.md").write_text("## 계획\n단위 | 없음 | a.py | 시험\n", encoding="utf-8")
        (folder / "log.md").write_text(stall_log(), encoding="utf-8")
        (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
        (folder / "state.md").write_text(
            "# 상태 121\n\n## 지금 상태\n\n"
            + ("나" * pad)
            + "\n\n## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n남음\n",
            encoding="utf-8",
        )
        return root, tmp

    def test_shortest_line_over_only_the_start_limit_says_so(self) -> None:
        root, tmp = self._limit_repo(1840)
        try:
            before_start = run(root, "start-context", branch="cursor/121")
            self.assertNotEqual(before_start.stdout, SHORTEN)
            self.assertLessEqual(len(before_start.stdout), 4000)
            state_path = root / ".team" / "sessions" / "121" / "state.md"
            before = state_path.read_bytes()
            self.assertLessEqual(len(before.decode("utf-8")), 2000)
            done = run(root, "review", "121", "--request", REQUEST)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("시작 주입이 상한을 넘겨 제안을 쓰지 않았다", done.stderr)
            self.assertNotIn("상태 파일이 상한을 넘겨", done.stderr)
            self.assertEqual(state_path.read_bytes(), before)
        finally:
            tmp.cleanup()

    def test_already_over_the_start_limit_does_not_write(self) -> None:
        root, tmp = self._repo("already")
        try:
            before = (root / ".team" / "sessions" / "121" / "state.md").read_bytes()
            done = run(root, "review", "121", "--request", REQUEST)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("시작 주입이 상한을 넘겨 제안을 쓰지 않았다", done.stderr)
            self.assertEqual((root / ".team" / "sessions" / "121" / "state.md").read_bytes(), before)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
