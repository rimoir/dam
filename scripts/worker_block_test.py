#!/usr/bin/env python3
"""도는 워커가 있으면 합치기와 버리기를 거부하고 파일은 그대로 둔다."""

import json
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


class WorkerBlockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for work_id in ("12", "15"):
            folder = self.root / ".team" / "sessions" / work_id
            folder.mkdir(parents=True)
            (folder / "log.md").write_text(f"# 로그\n{LINE}\n", encoding="utf-8")
            (folder / "task.md").write_text("# 작업\n", encoding="utf-8")
            (folder / "result.md").write_text("# 결과\n\n## 결과\n\n(아직 없음)\n", encoding="utf-8")
        (self.root / ".team" / "board.md").write_text(
            "- 12: 상태 진행, 담당 미정, 막힘 없음\n"
            "- 15: 상태 시작, 담당 미정, 막힘 없음\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def handle(self, name: str, work_id: str, state: str) -> None:
        folder = self.root / ".team" / "orchestrator"
        folder.mkdir(parents=True, exist_ok=True)
        payload = {
            "ok": "예",
            "handle": name,
            "state": state,
            "line": "",
            "reason": "",
            "work": work_id,
        }
        (folder / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")

    def snapshot(self) -> dict[str, bytes]:
        found = {}
        for path in (self.root / ".team").rglob("*"):
            if path.is_file():
                found[str(path.relative_to(self.root))] = path.read_bytes()
        return found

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
            "오래 멈췄다",
            "--link",
            "https://example.invalid/12",
        )

    def test_running_worker_refuses_and_idle_passes(self) -> None:
        self.handle("fake-1", "12", "진행")
        before = self.snapshot()
        running = self.discard()
        self.assertNotEqual(running.returncode, 0)
        self.assertIn("12", running.stderr)
        self.assertIn("워커", running.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.root / ".team" / "orchestrator" / "fake-1.json").write_text(
            json.dumps(
                {
                    "ok": "예",
                    "handle": "fake-1",
                    "state": "끝",
                    "line": "",
                    "reason": "",
                    "work": "12",
                }
            ),
            encoding="utf-8",
        )
        idle = self.discard()
        self.assertEqual(idle.returncode, 0, idle.stderr)
        self.assertIn("통과", idle.stdout)

    def test_unknown_record_and_one_side_refuse_without_writing(self) -> None:
        folder = self.root / ".team" / "orchestrator"
        folder.mkdir()
        (folder / "native-1.json").write_text("{", encoding="utf-8")
        before = self.snapshot()
        unknown = self.discard()
        self.assertNotEqual(unknown.returncode, 0)
        self.assertIn("알 수 없음", unknown.stderr)
        self.assertIn("12", unknown.stderr)
        self.assertEqual(self.snapshot(), before)
        (folder / "native-1.json").unlink()
        self.handle("fake-2", "15", "대기")
        before = self.snapshot()
        half = run(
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
        self.assertNotEqual(half.returncode, 0)
        self.assertIn("15", half.stderr)
        self.assertNotIn("12에서", half.stderr)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
