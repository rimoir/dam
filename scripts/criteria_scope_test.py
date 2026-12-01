#!/usr/bin/env python3
"""완료 기준이 한 글자라도 다르면 범위가 바뀐 것으로 본다."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
TASK = "## 완료 기준\n\n- 하나\n\n## 계획\n"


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


class CriteriaScopeTest(unittest.TestCase):
    def test_same_list_is_unchanged_and_any_edit_is_changed(self) -> None:
        from session_context import criteria_baseline, criteria_scope, criteria_section

        base = criteria_baseline(criteria_section(TASK))
        log = f"2026-11-26T00:00:00Z Codex go 승인 기준선 {base}\n"
        self.assertEqual(criteria_scope(TASK, log), "그대로")
        self.assertEqual(criteria_scope(TASK.replace("하나", "한개"), log), "바뀜")
        self.assertEqual(criteria_scope(TASK.replace("- 하나\n", "- 하나\n- 셋\n"), log), "바뀜")
        self.assertEqual(criteria_scope("## 완료 기준\n\n## 계획\n", log), "바뀜")
        self.assertEqual(len(base), 12)

    def test_old_approval_without_baseline_is_changed(self) -> None:
        from session_context import criteria_scope, log_has_go

        log = "2026-11-26T00:00:00Z Codex go 계획 승인\n"
        self.assertTrue(log_has_go(log))
        self.assertEqual(criteria_scope(TASK, log), "바뀜")

    def test_go_command_records_baseline_in_the_existing_line(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "123"
            folder.mkdir(parents=True)
            (folder / "task.md").write_text(TASK, encoding="utf-8")
            (folder / "log.md").write_text("# 로그 123\n", encoding="utf-8")
            done = run(root, "go", "123", "--tool", "Codex")
            self.assertEqual(done.returncode, 0, done.stderr)
            log = (folder / "log.md").read_text(encoding="utf-8")
            self.assertIn(" Codex go 승인 기준선 ", log)
            from session_context import criteria_scope, log_has_go

            self.assertTrue(log_has_go(log))
            self.assertEqual(criteria_scope(TASK, log), "그대로")
            self.assertEqual(criteria_scope(TASK.replace("하나", "한개"), log), "바뀜")

    def test_crlf_line_endings_are_a_change(self) -> None:
        from session_context import criteria_baseline, criteria_scope, criteria_section

        crlf = TASK.replace("\n", "\r\n")
        self.assertIn("\r\n", criteria_section(crlf))
        base = criteria_baseline(criteria_section(TASK))
        log = f"2026-11-26T00:00:00Z Codex go 승인 기준선 {base}\n"
        self.assertEqual(criteria_scope(crlf, log), "바뀜")
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "123"
            folder.mkdir(parents=True)
            (folder / "task.md").write_bytes(crlf.encode("utf-8"))
            (folder / "log.md").write_text("# 로그 123\n", encoding="utf-8")
            done = run(root, "go", "123", "--tool", "Codex")
            self.assertEqual(done.returncode, 0, done.stderr)
            recorded = (folder / "log.md").read_text(encoding="utf-8")
            expect = criteria_baseline(criteria_section(crlf))
            self.assertIn(expect, recorded)
            self.assertEqual(criteria_scope(crlf, recorded), "그대로")
            self.assertEqual(criteria_scope(TASK, recorded), "바뀜")

    def test_bom_does_not_hide_a_criteria_edit(self) -> None:
        from session_context import criteria_scope

        bom = "\ufeff" + TASK
        edited = "\ufeff" + TASK.replace("하나", "한개")
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "123"
            folder.mkdir(parents=True)
            (folder / "task.md").write_bytes(bom.encode("utf-8"))
            (folder / "log.md").write_text("# 로그 123\n", encoding="utf-8")
            done = run(root, "go", "123", "--tool", "Codex")
            self.assertEqual(done.returncode, 0, done.stderr)
            recorded = (folder / "log.md").read_text(encoding="utf-8")
            self.assertEqual(criteria_scope(bom, recorded), "그대로")
            self.assertEqual(criteria_scope(edited, recorded), "바뀜")

    def test_missing_section_is_not_stored_as_an_empty_baseline(self) -> None:
        from session_context import criteria_baseline, criteria_scope

        bare = "# 작업\n\n본문만\n"
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "123"
            folder.mkdir(parents=True)
            (folder / "task.md").write_text(bare, encoding="utf-8")
            (folder / "log.md").write_text("# 로그 123\n", encoding="utf-8")
            done = run(root, "go", "123", "--tool", "Codex")
            self.assertNotEqual(done.returncode, 0)
            recorded = (folder / "log.md").read_text(encoding="utf-8")
            self.assertNotIn("기준선", recorded)
        empty_hash = criteria_baseline("")
        log = f"2026-11-26T00:00:00Z Codex go 승인 기준선 {empty_hash}\n"
        self.assertEqual(criteria_scope(bare, log), "바뀜")
        self.assertEqual(criteria_scope(bare.replace("본문만", "다른 본문"), log), "바뀜")


if __name__ == "__main__":
    unittest.main()
