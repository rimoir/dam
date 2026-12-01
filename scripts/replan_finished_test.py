#!/usr/bin/env python3
"""결과가 나온 단위는 재계획으로 바꾸거나 빼지 않고 새 단위로 더한다."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
sys.path.insert(0, str(ROOT / "scripts"))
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


class FinishedUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-b", "feature/126")
        self.folder = self.root / ".team" / "sessions" / "126"
        self.folder.mkdir(parents=True)
        self.write_plan(PLAN)
        (self.folder / "state.md").write_text(
            "모드: 기능\n\n# 상태 126\n\n## 지금 상태\n\n시작\n\n"
            "## 결정\n\n- (아직 없음)\n\n## 다음 할 일\n\n기다린다.\n",
            encoding="utf-8",
        )
        (self.folder / "log.md").write_text("# 로그 126\n", encoding="utf-8")
        (self.root / ".team" / "board.md").write_text(
            "- 126: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "기준")
        approved = run(self.root, "go", "126", "--tool", "Codex")
        self.assertEqual(approved.returncode, 0, approved.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_plan(self, plan: str) -> None:
        text = f"# 작업 126\n\n## 완료 기준\n\n- 그대로\n\n## 계획\n\n{plan}"
        (self.folder / "task.md").write_text(text, encoding="utf-8")

    def mark(self, unit: str, judgment: str = "성공", tool: str = "Codex") -> None:
        from orchestrator import end_judgment_line

        line = end_judgment_line("2026-11-26T00:00:00Z", tool, judgment, unit)
        path = self.folder / "log.md"
        text = path.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
        path.write_text(text + line + "\n", encoding="utf-8")

    def assert_kept(self, log: str, state: str, task: bytes) -> None:
        self.assertEqual((self.folder / "log.md").read_text(encoding="utf-8"), log)
        self.assertEqual((self.folder / "state.md").read_text(encoding="utf-8"), state)
        self.assertEqual((self.folder / "task.md").read_bytes(), task)

    def test_finished_unit_fields_and_removal_are_refused(self) -> None:
        self.mark("하나")
        cases = (
            "- 하나 | 앞 | a.py | python3 a_test.py\n- 둘 | 없음 | b.py | python3 b_test.py\n",
            "- 하나 | 없음 | z.py | python3 a_test.py\n- 둘 | 없음 | b.py | python3 b_test.py\n",
            "- 하나 | 없음 | a.py | python3 z_test.py\n- 둘 | 없음 | b.py | python3 b_test.py\n",
            "- 둘 | 없음 | b.py | python3 b_test.py\n",
            "- 다른 | 없음 | a.py | python3 a_test.py\n- 둘 | 없음 | b.py | python3 b_test.py\n",
        )
        for plan in cases:
            self.write_plan(plan)
            log = (self.folder / "log.md").read_text(encoding="utf-8")
            state = (self.folder / "state.md").read_text(encoding="utf-8")
            task = (self.folder / "task.md").read_bytes()
            done = run(self.root, "replan", "126", "--reason", "끝난 단위를 고친다")
            self.assertNotEqual(done.returncode, 0, plan)
            self.assertIn("하나", done.stderr)
            self.assertIn("새 단위로 더해라", done.stderr)
            self.assert_kept(log, state, task)

    def test_failure_end_and_claude_code_name_the_same_unit(self) -> None:
        self.mark("하나", "실패", "Claude Code")
        self.write_plan(
            "- 하나 | 없음 | z.py | python3 a_test.py\n"
            "- 둘 | 없음 | b.py | python3 b_test.py\n"
        )
        done = run(self.root, "replan", "126", "--reason", "파일을 바꾼다")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("하나", done.stderr)
        self.assertIn("새 단위로 더해라", done.stderr)

    def test_new_unit_and_unfinished_edit_and_reorder_pass(self) -> None:
        self.mark("하나")
        self.write_plan(PLAN + "- 셋 | 없음 | c.py | python3 c_test.py\n")
        added = run(self.root, "replan", "126", "--reason", "새 단위를 더한다")
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertIn("추가 셋", (self.folder / "log.md").read_text(encoding="utf-8"))

        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "새 단위")
        self.write_plan(
            "- 하나 | 없음 | a.py | python3 a_test.py\n"
            "- 둘 | 앞 | z.py | python3 b_test.py\n"
            "- 셋 | 없음 | c.py | python3 c_test.py\n"
        )
        edited = run(self.root, "replan", "126", "--reason", "안 끝난 단위의 칸을 바꾼다")
        self.assertEqual(edited.returncode, 0, edited.stderr)
        log = (self.folder / "log.md").read_text(encoding="utf-8")
        self.assertIn("파일 둘", log)
        self.assertIn("의존 둘", log)

        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "파일")
        self.write_plan(
            "- 둘 | 앞 | z.py | python3 b_test.py\n"
            "- 하나 | 없음 | a.py | python3 a_test.py\n"
            "- 셋 | 없음 | c.py | python3 c_test.py\n"
        )
        ordered = run(self.root, "replan", "126", "--reason", "순서만 바꾼다")
        self.assertEqual(ordered.returncode, 0, ordered.stderr)
        self.assertIn("순서 둘,하나,셋", (self.folder / "log.md").read_text(encoding="utf-8"))

    def test_end_line_without_a_unit_does_not_freeze_the_work(self) -> None:
        from orchestrator import end_judgment_line

        line = end_judgment_line("2026-11-26T00:00:00Z", "Codex", "성공", "")
        path = self.folder / "log.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text + line + "\n", encoding="utf-8")
        self.write_plan(
            "- 하나 | 없음 | z.py | python3 a_test.py\n"
            "- 둘 | 없음 | b.py | python3 b_test.py\n"
        )
        done = run(self.root, "replan", "126", "--reason", "작업 전체가 끝난 것이 아니다")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("파일 하나", (self.folder / "log.md").read_text(encoding="utf-8"))


class StartCollectFinishedTest(unittest.TestCase):
    def test_start_collect_records_the_unit_and_replan_keeps_it(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        work = "126001"
        bindir = root / "bin"
        bindir.mkdir()
        claude = bindir / "claude"
        claude.write_text(
            "#!/bin/sh\n"
            'printf \'%s\\n\' \'{"type":"system","subtype":"init"}\'\n'
            "exit 0\n",
            encoding="utf-8",
        )
        claude.chmod(0o755)
        try:
            git(root, "init", "-b", "feature/126")
            folder = root / ".team" / "sessions" / work
            folder.mkdir(parents=True)
            (folder / "task.md").write_text(
                "# 작업\n\n## 완료 기준\n\n- 그대로\n\n## 계획\n\n"
                "- 검증용 | 없음 | a.py | python3 a_test.py\n",
                encoding="utf-8",
            )
            (folder / "state.md").write_text(
                "모드: 기능\n\n# 상태\n\n## 지금 상태\n\n시작\n\n## 결정\n\n"
                "- (아직 없음)\n\n## 다음 할 일\n\n결과를 적었다\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text("# 로그\n", encoding="utf-8")
            (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
            (root / ".team" / "board.md").write_text(
                f"- {work}: 상태 시작, 담당 미정, 막힘 없음\n",
                encoding="utf-8",
            )
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-m", "기준")
            approved = run(root, "go", work, "--tool", "Codex")
            self.assertEqual(approved.returncode, 0, approved.stderr)
            dest = root.resolve().parent / f"dam-{work}"
            if dest.exists():
                self.skipTest("작업 폴더가 이미 있다")
            dest.mkdir()
            env = os.environ.copy()
            env["TEAM_ROOT"] = str(root)
            env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
            env["ORCH_CLAUDE"] = str(claude)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env.pop("GITHUB_HEAD_REF", None)
            orch = ROOT / "scripts" / "orchestrator.py"

            def orch_run(*args: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [sys.executable, str(orch), *args],
                    cwd=root,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=False,
                )

            started = orch_run("start", "--unit", "검증용")
            self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
            handle = ""
            for line in started.stdout.splitlines():
                if line.startswith("handle:"):
                    handle = line.split(":", 1)[1].strip()
            self.assertTrue(handle)
            stored = (root / ".team" / "orchestrator" / f"{handle}.json").read_text(encoding="utf-8")
            self.assertIn('"unit": "검증용"', stored)
            seen = ""
            for _ in range(40):
                polled = orch_run("poll", "--handle", handle)
                self.assertEqual(polled.returncode, 0, polled.stderr)
                for line in polled.stdout.splitlines():
                    if line.startswith("state:"):
                        seen = line.split(":", 1)[1].strip()
                if seen == "끝":
                    break
                time.sleep(0.05)
            self.assertEqual(seen, "끝")
            collected = orch_run("collect", "--handle", handle)
            self.assertEqual(collected.returncode, 0, collected.stdout + collected.stderr)
            log = (folder / "log.md").read_text(encoding="utf-8")
            self.assertIn("단위 검증용", log)
            task = (folder / "task.md").read_text(encoding="utf-8")
            (folder / "task.md").write_text(
                task.replace("a.py", "z.py"),
                encoding="utf-8",
            )
            before_log = (folder / "log.md").read_bytes()
            before_state = (folder / "state.md").read_bytes()
            before_task = (folder / "task.md").read_bytes()
            refused = run(root, "replan", work, "--reason", "끝난 단위의 파일을 바꾼다")
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("검증용", refused.stderr)
            self.assertIn("새 단위로 더해라", refused.stderr)
            self.assertEqual((folder / "log.md").read_bytes(), before_log)
            self.assertEqual((folder / "state.md").read_bytes(), before_state)
            self.assertEqual((folder / "task.md").read_bytes(), before_task)
        finally:
            shutil.rmtree(root.resolve().parent / "dam-126001", ignore_errors=True)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
