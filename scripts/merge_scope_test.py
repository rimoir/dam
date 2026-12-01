#!/usr/bin/env python3
"""합치기는 승인된 제안의 넓어지는 범위와 같은 완료 기준만 옮긴다."""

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
SENDER = "12"
RECEIVER = "15"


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


def proposal(*items: str) -> str:
    scope = " - ".join(items)
    body = (
        "종류: 합치기 받는 쪽: 작업 15 보내는 쪽: 작업 12 "
        "넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준"
    )
    if scope:
        body = f"{body} - {scope}"
    return f"# 상태 15\n\n## 결정\n\n- 재검토 제안: {body}\n"


class MergeScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".team").mkdir()
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        self.sender = self._work(SENDER, "- 하나\n- 둘\n")
        self.receiver = self._work(RECEIVER, "- 기존\n")
        (self.sender / "memo.txt").write_text("보존\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _work(self, work_id: str, criteria: str) -> Path:
        folder = self.root / ".team" / "sessions" / work_id
        folder.mkdir(parents=True)
        (folder / "task.md").write_text(
            f"# 작업 {work_id}\n\n## 완료 기준\n\n{criteria}\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
        (folder / "state.md").write_text(f"# 상태 {work_id}\n", encoding="utf-8")
        (folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
        return folder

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
            RECEIVER,
            "--sender",
            SENDER,
            "--proposal",
            "3",
            "--item",
            "1",
            "--now",
            NOW,
        )

    def test_exact_scope_passes_and_an_extra_line_refuses_everything(self) -> None:
        (self.receiver / "state.md").write_text(proposal("하나", "둘"), encoding="utf-8")
        done = self.merge()
        self.assertEqual(done.returncode, 0, done.stderr)
        moved = (self.receiver / "task.md").read_text(encoding="utf-8")
        self.assertIn("- (작업 12에서) 하나\n", moved)
        self.assertIn("- (작업 12에서) 둘\n", moved)
        (self.sender / "task.md").write_text(
            "# 작업 12\n\n## 완료 기준\n\n- 하나\n- 셋\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.receiver / "task.md").write_text(
            "# 작업 15\n\n## 완료 기준\n\n- 기존\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        refused = self.merge()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("제안에 없는 줄: 셋", refused.stderr)
        self.assertIn("새 제안", refused.stderr)
        self.assertIn("승인", refused.stderr)
        self.assertNotIn("(작업 12에서) 하나", (self.receiver / "task.md").read_text(encoding="utf-8"))
        self.assertEqual(self.snapshot(), before)

    def test_empty_scope_and_spaced_line_refuse_without_writing(self) -> None:
        (self.receiver / "state.md").write_text(
            "# 상태 15\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 보내는 쪽: 작업 12\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        empty = self.merge()
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("제안에 없는 줄: 하나", empty.stderr)
        self.assertIn("제안에 없는 줄: 둘", empty.stderr)
        self.assertIn("새 제안", empty.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.sender / "task.md").write_text(
            "# 작업 12\n\n## 완료 기준\n\n- 하나 \n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.receiver / "state.md").write_text(proposal("하나"), encoding="utf-8")
        before = self.snapshot()
        spaced = self.merge()
        self.assertNotEqual(spaced.returncode, 0)
        self.assertIn("제안에 없는 줄: 하나 ", spaced.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_bom_heading_still_keeps_one_section_when_the_scope_matches(self) -> None:
        from session_context import criteria_section

        (self.sender / "task.md").write_text(
            "# 작업 12\n\n## 완료 기준\n\n- 하나\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.receiver / "task.md").write_text(
            "\ufeff## 완료 기준\n\n- 기존\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.receiver / "state.md").write_text(proposal("하나"), encoding="utf-8")
        done = self.merge()
        self.assertEqual(done.returncode, 0, done.stderr)
        text = (self.receiver / "task.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("## 완료 기준"), 1)
        section = criteria_section(text)
        self.assertIn("- (작업 12에서) 하나", section or "")

    def test_longer_work_ids_do_not_match_a_shorter_pair(self) -> None:
        (self.root / ".team" / "sessions" / "15" / "task.md").write_text(
            "# 작업 15\n\n## 완료 기준\n\n- 알파\n\n## 계획\n\n- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "sessions" / "12" / "state.md").write_text(
            "# 상태 12\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 120 "
            "보내는 쪽: 작업 150 넓어지는 범위: 받는 쪽 작업 120에 옮겨 오는 완료 기준 - 알파\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        done = run(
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
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("승인된 제안 항목이 이 합치기가 아니다", done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_item_comes_from_the_receiver_proposal_only(self) -> None:
        other = self.root / ".team" / "sessions" / "10"
        other.mkdir()
        (other / "state.md").write_text(
            "# 상태 10\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 15 "
            "보내는 쪽: 작업 12 넓어지는 범위: 받는 쪽 작업 15에 옮겨 오는 완료 기준 - 하나 - 둘\n",
            encoding="utf-8",
        )
        (self.receiver / "state.md").write_text(proposal("하나"), encoding="utf-8")
        before = self.snapshot()
        done = self.merge()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("제안에 없는 줄: 둘", done.stderr)
        self.assertIn("새 제안", done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_generator_keeps_a_criterion_that_contains_separators(self) -> None:
        from datetime import datetime, timezone

        from review_candidates import OpenWork, proposal_text

        def task(*items: str) -> str:
            lines = ["## 완료 기준", ""]
            lines.extend(f"- {item}" for item in items)
            lines.extend(["", "## 계획", "단위 | 없음 | same.py | 시험"])
            return "\n".join(lines) + "\n"

        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for criterion in ("하나 - 둘", "하나; 둘"):
            text = proposal_text(
                (
                    OpenWork("12", task("기존"), "2026-12-01T00:00:00Z Codex 시작 방금\n"),
                    OpenWork("15", task(criterion), "2026-12-01T00:00:00Z Codex 시작 방금\n"),
                ),
                now,
            )
            flat = " ".join(part.strip() for part in text.splitlines() if part.strip())
            (self.root / ".team" / "board.md").write_text(
                "- 12: 상태 시작, 담당 미정, 막힘 없음\n"
                "- 15: 상태 진행, 담당 미정, 막힘 없음\n",
                encoding="utf-8",
            )
            (self.root / ".team" / "sessions" / "12" / "task.md").write_text(task("기존"), encoding="utf-8")
            (self.root / ".team" / "sessions" / "12" / "state.md").write_text(
                f"# 상태 12\n\n## 결정\n\n- 재검토 제안: {flat}\n",
                encoding="utf-8",
            )
            (self.root / ".team" / "sessions" / "15" / "task.md").write_text(task(criterion), encoding="utf-8")
            done = run(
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
            self.assertEqual(done.returncode, 0, done.stderr)
            moved = (self.root / ".team" / "sessions" / "12" / "task.md").read_text(encoding="utf-8")
            self.assertIn(f"- (작업 15에서) {criterion}\n", moved)

    def test_work_id_inside_a_criterion_is_not_the_field(self) -> None:
        criterion = "보내는 쪽: 작업 15 메모"
        (self.root / ".team" / "sessions" / "15" / "task.md").write_text(
            f"# 작업 15\n\n## 완료 기준\n\n- {criterion}\n\n## 계획\n\n"
            "- 남김 | 없음 | a.py | python3 a_test.py\n",
            encoding="utf-8",
        )
        (self.root / ".team" / "sessions" / "12" / "state.md").write_text(
            "# 상태 12\n\n## 결정\n\n- 재검토 제안: 종류: 합치기 받는 쪽: 작업 12 "
            "보내는 쪽: 작업 150 넓어지는 범위: 받는 쪽 작업 12에 옮겨 오는 완료 기준 "
            f"- {criterion}\n",
            encoding="utf-8",
        )
        before = self.snapshot()
        done = run(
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
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("승인된 제안 항목이 이 합치기가 아니다", done.stderr)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
