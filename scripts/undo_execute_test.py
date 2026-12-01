#!/usr/bin/env python3
"""되돌리기는 합침과 버림을 실행 전 상태로 돌리고 되살린 사실을 남긴다."""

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
REASON = "오래 멈췄다"
EVIDENCE = "https://example.invalid/131"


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


class UndoExecuteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".team").mkdir()
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음, GitHub 열림\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        self._work(
            "12",
            "# 작업 12\n\n## 완료 기준\n\n- 하나\n- 둘\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
        )
        self._work(
            "15",
            "# 작업 15\n\nhttps://github.com/rimoir/dam/issues/15\n\n## 완료 기준\n\n- 기존\n\n"
            "## 계획\n\n- 남김 | 없음 | b.py | python3 b_test.py\n",
        )
        (self.root / ".team" / "sessions" / "15" / "state.md").write_text(
            "# 상태 15\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 "
            "보내는 쪽: 작업 12 넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준 - 하나 - 둘\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _work(self, work_id: str, task: str) -> None:
        folder = self.root / ".team" / "sessions" / work_id
        folder.mkdir(parents=True)
        (folder / "task.md").write_text(task, encoding="utf-8")
        (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
        (folder / "state.md").write_text(f"# 상태 {work_id}\n", encoding="utf-8")
        (folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")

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
            "15",
            "--sender",
            "12",
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
        )

    def discard(self) -> subprocess.CompletedProcess[str]:
        return run(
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
            REASON,
            "--link",
            EVIDENCE,
        )

    def undo(self, work_id: str = "12") -> subprocess.CompletedProcess[str]:
        return run(self.root, "되살리기", work_id, "--tool", "Codex")

    def test_merge_and_discard_return_and_record_the_revival(self) -> None:
        from session_context import log_has_go

        board_before = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        task_before = (self.root / ".team" / "sessions" / "15" / "task.md").read_text(encoding="utf-8")
        merged = self.merge()
        self.assertEqual(merged.returncode, 0, merged.stderr)
        sender_result = (self.root / ".team" / "sessions" / "12" / "result.md").read_text(encoding="utf-8")
        self.assertIn("이슈 다시 열기는 PM 단계", sender_result)
        receiver_task = self.root / ".team" / "sessions" / "15" / "task.md"
        text = receiver_task.read_text(encoding="utf-8")
        receiver_task.write_text(text.replace("- 기존\n", "- 기존\n- 직접 고친 줄\n"), encoding="utf-8")
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        self.assertEqual((self.root / ".team" / "board.md").read_text(encoding="utf-8"), board_before)
        restored = receiver_task.read_text(encoding="utf-8")
        self.assertNotIn("(작업 12에서)", restored)
        self.assertIn("- 직접 고친 줄\n", restored)
        self.assertIn("- 기존\n", restored)
        self.assertEqual(restored.replace("- 직접 고친 줄\n", ""), task_before)
        log = (self.root / ".team" / "sessions" / "12" / "log.md").read_text(encoding="utf-8")
        self.assertIn("재개 되살림", log)
        self.assertFalse(log_has_go(log))
        started = run(self.root, "start-context")
        self.assertIn("- 12:", started.stdout)
        self.assertIn("상태 진행", started.stdout)

    def test_discard_returns_the_board_and_records_the_revival(self) -> None:
        from session_context import log_has_go

        board_before = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        discarded = self.discard()
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        result = (self.root / ".team" / "sessions" / "12" / "result.md").read_text(encoding="utf-8")
        self.assertIn("이슈 다시 열기는 PM 단계", result)
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        self.assertEqual((self.root / ".team" / "board.md").read_text(encoding="utf-8"), board_before)
        log = (self.root / ".team" / "sessions" / "12" / "log.md").read_text(encoding="utf-8")
        self.assertIn("재개 되살림", log)
        self.assertFalse(log_has_go(log))

    def test_missing_method_or_zero_source_lines_write_nothing(self) -> None:
        merged = self.merge()
        self.assertEqual(merged.returncode, 0, merged.stderr)
        result_path = self.root / ".team" / "sessions" / "12" / "result.md"
        result_path.write_text("# 결과\n\n## 결과\n\n이유만 있다\n", encoding="utf-8")
        before = self.snapshot()
        missing = self.undo()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("되돌리는 법", missing.stderr)
        self.assertEqual(self.snapshot(), before)
        self.tearDown()
        self.setUp()
        self.merge()
        task_path = self.root / ".team" / "sessions" / "15" / "task.md"
        task = task_path.read_text(encoding="utf-8")
        task_path.write_text(
            "\n".join(line for line in task.splitlines() if "(작업 12에서)" not in line) + "\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        empty = self.undo()
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("출처", empty.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_undo_does_not_call_the_issue_tracker(self) -> None:
        import importlib.util

        import issue_tracker

        merged = self.merge()
        self.assertEqual(merged.returncode, 0, merged.stderr)
        calls: list[str] = []

        def guard(name: str):
            def wrapped(self, *args, **kwargs):
                calls.append(name)
                raise AssertionError(name)

            return wrapped

        originals = {}
        for name in ("_write", "close_issue", "add_label", "comment", "comment_on_pull"):
            originals[name] = getattr(issue_tracker.GithubIssueTracker, name)
            setattr(issue_tracker.GithubIssueTracker, name, guard(name))
        try:
            spec = importlib.util.spec_from_file_location("team_session_undo", SCRIPT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.run_undo(self.root, "12", "Codex")
        finally:
            for name, original in originals.items():
                setattr(issue_tracker.GithubIssueTracker, name, original)
        self.assertEqual(calls, [])

    def test_bom_task_keeps_its_mark_and_a_broken_sentence_writes_nothing(self) -> None:
        merged = self.merge()
        self.assertEqual(merged.returncode, 0, merged.stderr)
        task_path = self.root / ".team" / "sessions" / "15" / "task.md"
        task_path.write_bytes(b"\xef\xbb\xbf" + task_path.read_bytes())
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        restored = task_path.read_bytes()
        self.assertTrue(restored.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn("(작업 12에서)", restored.decode("utf-8"))
        self.tearDown()
        self.setUp()
        self.merge()
        result_path = self.root / ".team" / "sessions" / "12" / "result.md"
        result_path.write_text(
            "# 결과\n\n## 결과\n\n원래 상태: 진행\n되돌리기: `(작업` 만 있다\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        broken = self.undo()
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("식별", broken.stderr)
        self.assertEqual(self.snapshot(), before)

    def _replace_original_status(self, word: str) -> None:
        path = self.root / ".team" / "sessions" / "12" / "result.md"
        text = path.read_text(encoding="utf-8")
        lines: list[str] = []
        replaced = False
        for raw in text.splitlines(keepends=True):
            bare = raw.rstrip("\r\n")
            ending = raw[len(bare) :]
            stripped = bare.strip()
            body = stripped[2:].strip() if stripped.startswith("- ") else stripped
            if not replaced and body.startswith("원래 상태:"):
                indent = bare[: len(bare) - len(bare.lstrip(" \t"))]
                mark = "- " if stripped.startswith("- ") else ""
                lines.append(f"{indent}{mark}원래 상태: {word}{ending}")
                replaced = True
                continue
            lines.append(raw)
        self.assertTrue(replaced)
        path.write_text("".join(lines), encoding="utf-8")

    def test_reason_text_does_not_override_the_recorded_status(self) -> None:
        discarded = run(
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
            "원래 상태: 폭탄",
            "--link",
            EVIDENCE,
        )
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("- 12: 상태 진행,", board)
        self.assertNotIn("폭탄", board)

    def test_reason_mention_of_a_source_stays_a_discard(self) -> None:
        discarded = run(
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
            "메모 (작업 12에서) 참고",
            "--link",
            EVIDENCE,
        )
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("- 12: 상태 진행,", board)
        self.assertNotIn("상태 버림", board)

    def test_invalid_status_word_writes_nothing(self) -> None:
        for word in ("진행,주입", "진행 중", "폭탄", "버림", "합침(15)"):
            self.tearDown()
            self.setUp()
            discarded = self.discard()
            self.assertEqual(discarded.returncode, 0, discarded.stderr)
            self._replace_original_status(word)
            before = self.snapshot()
            refused = self.undo()
            self.assertNotEqual(refused.returncode, 0, word)
            self.assertEqual(self.snapshot(), before, word)

    def test_open_or_mismatched_board_writes_nothing(self) -> None:
        discarded = self.discard()
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        first = self.undo()
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.snapshot()
        again = self.undo()
        self.assertNotEqual(again.returncode, 0)
        self.assertEqual(self.snapshot(), before)
        log = (self.root / ".team" / "sessions" / "12" / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("되살림"), 1)
        self.tearDown()
        self.setUp()
        discarded = self.discard()
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        board_path = self.root / ".team" / "board.md"
        board_path.write_text(
            board_path.read_text(encoding="utf-8").replace("상태 버림", "상태 합침(15)"),
            encoding="utf-8",
        )
        before = self.snapshot()
        mismatched = self.undo()
        self.assertNotEqual(mismatched.returncode, 0)
        self.assertEqual(self.snapshot(), before)

    def test_crlf_task_and_board_keep_their_endings(self) -> None:
        merged = self.merge()
        self.assertEqual(merged.returncode, 0, merged.stderr)
        task_path = self.root / ".team" / "sessions" / "15" / "task.md"
        board_path = self.root / ".team" / "board.md"
        task_path.write_bytes(task_path.read_bytes().replace(b"\n", b"\r\n"))
        board_path.write_bytes(board_path.read_bytes().replace(b"\n", b"\r\n"))
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        task = task_path.read_bytes()
        board = board_path.read_bytes()
        self.assertIn(b"\r\n", task)
        self.assertNotIn(b"\n", task.replace(b"\r\n", b""))
        self.assertNotIn("(작업 12에서)".encode(), task)
        self.assertIn("- 기존".encode(), task)
        self.assertIn(b"\r\n", board)
        self.assertNotIn(b"\n", board.replace(b"\r\n", b""))
        self.assertIn("- 12: 상태 진행,".encode(), board)

    def test_crlf_log_keeps_existing_lines_and_appends_one(self) -> None:
        discarded = self.discard()
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        log_path = self.root / ".team" / "sessions" / "12" / "log.md"
        original = b"\xef\xbb\xbf" + log_path.read_bytes().replace(b"\n", b"\r\n")
        log_path.write_bytes(original)
        revived = self.undo()
        self.assertEqual(revived.returncode, 0, revived.stderr)
        raw = log_path.read_bytes()
        self.assertTrue(raw.startswith(original))
        self.assertIn(b"\r\n", raw)
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        self.assertEqual(raw.count("되살림".encode()), 1)
        self.assertTrue(raw.endswith("되살림 작업 12\r\n".encode()))


if __name__ == "__main__":
    unittest.main()
