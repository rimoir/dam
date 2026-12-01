#!/usr/bin/env python3
"""제안의 재계획 항목은 replan 한 건으로 이어지고 같은 규칙을 따른다."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
sys.path.insert(0, str(ROOT / "scripts"))
PLAN = "- 하나 | 없음 | a.py | python3 a_test.py\n"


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


class ProposalReplanTest(unittest.TestCase):
    def setUp(self) -> None:
        from orchestrator import end_judgment_line

        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-b", "feature/136")
        self.folder = self.root / ".team" / "sessions" / "136"
        self.folder.mkdir(parents=True)
        self.write_plan(PLAN)
        (self.folder / "state.md").write_text(
            "모드: 기능\n\n# 상태 136\n\n## 지금 상태\n\n시작\n\n"
            "## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n기다린다.\n",
            encoding="utf-8",
        )
        (self.folder / "log.md").write_text("# 로그 136\n", encoding="utf-8")
        (self.root / ".team" / "board.md").write_text(
            "- 136: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "기준")
        approved = run(self.root, "go", "136", "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        extra = "\n".join(
            end_judgment_line(f"2026-11-26T00:00:0{index}Z", "Codex", "실패", "")
            for index in (1, 2)
        )
        (self.folder / "log.md").write_text(log + extra + "\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_plan(self, plan: str, criteria: str = "- 그대로\n") -> None:
        text = f"# 작업 136\n\n## 완료 기준\n\n{criteria}\n## 계획\n\n{plan}"
        (self.folder / "task.md").write_text(text, encoding="utf-8")

    def test_review_prints_replan_and_does_not_change_task_or_log(self) -> None:
        task = (self.folder / "task.md").read_bytes()
        log = (self.folder / "log.md").read_bytes()
        reviewed = run(self.root, "review", "136")
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.assertIn("재계획", reviewed.stdout)
        self.assertEqual((self.folder / "task.md").read_bytes(), task)
        self.assertEqual((self.folder / "log.md").read_bytes(), log)

    def test_same_scope_proposal_runs_replan_with_its_reason(self) -> None:
        reviewed = run(self.root, "review", "136")
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        done = run(self.root, "replan", "136", "--proposal")
        self.assertEqual(done.returncode, 0, done.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        recorded = [line for line in log.splitlines() if " 종료 재계획 " in line]
        self.assertEqual(len(recorded), 1)
        self.assertIn("워커 실패가 2회다", recorded[0])
        self.assertEqual(log.count(" 기준선 "), 1)

    def test_changed_scope_proposal_asks_and_writes_nothing(self) -> None:
        reviewed = run(self.root, "review", "136")
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        self.write_plan(PLAN, "- 달라짐\n")
        log = (self.folder / "log.md").read_bytes()
        state = (self.folder / "state.md").read_bytes()
        task = (self.folder / "task.md").read_bytes()
        done = run(self.root, "replan", "136", "--proposal")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("HR P 승인이 필요하다", done.stderr)
        self.assertIn("python3 scripts/team-session.py go 136 --tool Codex", done.stderr)
        self.assertEqual((self.folder / "log.md").read_bytes(), log)
        self.assertEqual((self.folder / "state.md").read_bytes(), state)
        self.assertEqual((self.folder / "task.md").read_bytes(), task)
        self.assertNotIn("재계획 이유", log.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
