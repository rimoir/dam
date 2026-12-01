#!/usr/bin/env python3
"""합치기와 버리기는 이슈를 닫지 않고 PM이 읽을 한 줄만 남긴다."""

import importlib.util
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
LINK = "https://github.com/rimoir/dam/issues/15"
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


def load_team_session():
    spec = importlib.util.spec_from_file_location("team_session_pm", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def first_text_line(text: str) -> str:
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.splitlines()[0]


class PmCloseNoteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".team").mkdir()
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        self._work(
            "12",
            "# 작업 12\n\n## 완료 기준\n\n- 하나\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
        )
        self._work(
            "15",
            f"# 작업 15\n\n{LINK}\n\n## 완료 기준\n\n- 기존\n\n## 계획\n\n"
            "- 남김 | 없음 | a.py | python3 a_test.py\n",
        )
        (self.root / ".team" / "sessions" / "15" / "state.md").write_text(
            "# 상태 15\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 "
            "보내는 쪽: 작업 12 넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준 - 하나\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _work(self, work_id: str, task: str) -> None:
        folder = self.root / ".team" / "sessions" / work_id
        folder.mkdir(parents=True)
        (folder / "task.md").write_text(task, encoding="utf-8")
        (folder / "result.md").write_text(
            "# 결과\n\n## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- 남김\n",
            encoding="utf-8",
        )
        (folder / "state.md").write_text(f"# 상태 {work_id}\n", encoding="utf-8")
        (folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")

    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for path in (self.root / ".team").rglob("*"):
            if path.is_file():
                found[str(path.relative_to(self.root))] = path.read_bytes()
        return found

    def test_merge_and_discard_leave_a_pm_line_and_do_not_write_github(self) -> None:
        import issue_tracker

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
            module = load_team_session()
            moment = module.datetime.strptime(NOW, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=module.timezone.utc
            )
            module.run_execute(
                self.root,
                "합치기",
                receiver="15",
                sender="12",
                work="",
                proposal="3",
                item="1",
                now=moment,
            )
        finally:
            for name, original in originals.items():
                setattr(issue_tracker.GithubIssueTracker, name, original)
        result = (self.root / ".team" / "sessions" / "12" / "result.md").read_text(encoding="utf-8")
        self.assertEqual(calls, [])
        self.assertIn(LINK, first_text_line(result))
        self.assertIn("## 교훈 후보", result)
        self.assertIn("- 남김", result)
        (self.root / ".team" / "sessions" / "12" / "result.md").write_text(
            "\ufeff## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- 남김\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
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
            REASON,
            "--link",
            EVIDENCE,
        )
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        text = (self.root / ".team" / "sessions" / "12" / "result.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("\ufeff"))
        self.assertIn(REASON, first_text_line(text))
        self.assertIn(EVIDENCE, first_text_line(text))
        self.assertEqual(text.count("## 결과"), 1)
        self.assertIn("## 교훈 후보", text)
        self.assertIn("- 남김", text)

    def test_receiver_link_prefers_the_work_number_and_keeps_another_repo(self) -> None:
        module = load_team_session()
        epic_first = (
            "https://github.com/rimoir/dam/issues/114\n"
            "https://github.com/rimoir/dam/issues/15\n"
        )
        self.assertEqual(
            module._receiver_issue_link(epic_first, "15"),
            "https://github.com/rimoir/dam/issues/15",
        )
        other_first = (
            "https://github.com/other/proj/issues/9\n"
            "https://github.com/rimoir/dam/issues/15\n"
        )
        self.assertEqual(
            module._receiver_issue_link(other_first, "15"),
            "https://github.com/rimoir/dam/issues/15",
        )
        fragment = "메모 https://github.com/other/proj/issues/15#issuecomment-1 끝\n"
        self.assertEqual(
            module._receiver_issue_link(fragment, "15"),
            "https://github.com/other/proj/issues/15",
        )
        listed = "- 이슈 https://github.com/other/proj/issues/15 참고\n"
        self.assertEqual(
            module._receiver_issue_link(listed, "15"),
            "https://github.com/other/proj/issues/15",
        )
        epic_only = "https://github.com/other/proj/issues/114\n"
        self.assertEqual(
            module._receiver_issue_link(epic_only, "15"),
            "https://github.com/rimoir/dam/issues/15",
        )
        dated = "설명 https://github.com/other/proj/issues/9 더\n"
        self.assertEqual(
            module._receiver_issue_link(dated, "2026-12-01-note"),
            "https://github.com/other/proj/issues/9",
        )
        self.assertEqual(
            module._receiver_issue_link("링크 없음\n", "2026-12-01-note"),
            "받는 쪽 작업 2026-12-01-note",
        )
        (self.root / ".team" / "sessions" / "15" / "task.md").write_text(
            "# 작업 15\n\nhttps://github.com/rimoir/dam/issues/114\n"
            "https://github.com/rimoir/dam/issues/15\n\n## 완료 기준\n\n- 기존\n\n"
            "## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "sessions" / "12" / "result.md").write_text(
            "# 결과\n\n## 결과\n\n(아직 없음)\n",
            encoding="utf-8",
        )
        done = run(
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
        self.assertEqual(done.returncode, 0, done.stderr)
        top = first_text_line(
            (self.root / ".team" / "sessions" / "12" / "result.md").read_text(encoding="utf-8")
        )
        self.assertIn("https://github.com/rimoir/dam/issues/15", top)
        self.assertNotIn("issues/114", top)


if __name__ == "__main__":
    unittest.main()
