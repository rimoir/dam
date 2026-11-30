#!/usr/bin/env python3
"""워커 종료 줄과 실패 2회 신호를 본다."""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
STAMP = datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc)


def plan(path: str) -> str:
    return f"## 계획\n단위 | 없음 | {path} | 시험\n"


def failure_log(count: int, success: bool = False) -> str:
    lines = ["2026-11-30T00:00:00Z Codex 시작 기록"]
    for index in range(count):
        lines.append(f"2026-11-30T01:00:0{index}Z Codex 종료 판정 실패")
    if success:
        lines.append("2026-11-30T02:00:00Z Codex 종료 판정 성공")
    return "\n".join(lines) + "\n"


class WorkerEndTest(unittest.TestCase):
    def test_two_failures_are_a_signal_and_one_is_not(self) -> None:
        from review_candidates import OpenWork, find_signals

        one = find_signals((OpenWork("9", plan("a.py"), failure_log(1)),), NOW)
        two = find_signals((OpenWork("9", plan("a.py"), failure_log(2)),), NOW)
        later = find_signals((OpenWork("9", plan("a.py"), failure_log(2, success=True)),), NOW)
        empty = find_signals((OpenWork("9", plan("a.py"), "2026-11-30T00:00:00Z Codex 시작 기록\n"),), NOW)
        self.assertEqual(one.failed, ())
        self.assertEqual(two.failed, ("9",))
        self.assertEqual(later.failed, ("9",))
        self.assertEqual(empty.failed, ())

    def test_same_collect_writes_one_end_line(self) -> None:
        from orchestrator import collect_work

        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "118"
            folder.mkdir(parents=True)
            (folder / "result.md").write_text(
                "# 결과\n\n## 결과\n\n(아직 없음)\n",
                encoding="utf-8",
            )
            (folder / "state.md").write_text(
                "# 상태\n\n## 다음 할 일\n\n남은 일\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text(
                "2026-11-30T00:00:00Z Codex 시작 기록\n",
                encoding="utf-8",
            )
            collect_work(root, "118", 2, now=STAMP)
            collect_work(root, "118", 2, now=STAMP)
            log = (folder / "log.md").read_text(encoding="utf-8")
        ends = [line for line in log.splitlines() if " 종료 " in line]
        self.assertEqual(ends, ["2026-11-30T01:00:00Z Codex 종료 판정 실패"])

    def test_end_line_hides_a_secret(self) -> None:
        from orchestrator import collect_work

        token = "ghp_" + ("A" * 36)
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "118"
            folder.mkdir(parents=True)
            (folder / "result.md").write_text(
                "# 결과\n\n## 결과\n\n(아직 없음)\n",
                encoding="utf-8",
            )
            (folder / "state.md").write_text(
                "# 상태\n\n## 다음 할 일\n\n남은 일\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text(
                "2026-11-30T00:00:00Z Codex 시작 기록\n",
                encoding="utf-8",
            )
            collect_work(root, "118", 2, unit=token, now=STAMP)
            log = (folder / "log.md").read_text(encoding="utf-8")
        self.assertNotIn(token, log)
        self.assertIn("판정 실패", log)

    def test_collect_handle_two_failures_signal(self) -> None:
        script = Path(__file__).resolve().parent / "orchestrator.py"
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "9"
            folder.mkdir(parents=True)
            (root / ".team" / "board.md").write_text(
                "- 9: 상태 시작, 담당 dev, 막힘 없음\n",
                encoding="utf-8",
            )
            (folder / "task.md").write_text(plan("a.py"), encoding="utf-8")
            (folder / "result.md").write_text(
                "# 결과\n\n## 결과\n\n(아직 없음)\n",
                encoding="utf-8",
            )
            (folder / "state.md").write_text(
                "# 상태\n\n## 다음 할 일\n\n남은 일\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text(
                "2026-11-30T00:00:00Z Codex 시작 기록\n",
                encoding="utf-8",
            )
            store = root / ".team" / "orchestrator"
            store.mkdir()
            for handle in ("fake-1", "fake-2"):
                (store / f"{handle}.json").write_text(
                    json.dumps(
                        {
                            "ok": "예",
                            "handle": handle,
                            "state": "끝",
                            "tool": "fake",
                            "work": "9",
                            "cwd": str(root),
                            "exit": "2",
                        }
                    ),
                    encoding="utf-8",
                )
            for handle in ("fake-1", "fake-2"):
                done = subprocess.run(
                    [sys.executable, str(script), "--root", str(root), "collect", "--handle", handle],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("state: 실패", done.stdout)
            log = (folder / "log.md").read_text(encoding="utf-8")
            self.assertEqual(log.count("종료 판정 실패"), 2)
            from review_candidates import signals_from_root

            signals = signals_from_root(root, datetime.now(timezone.utc))
            self.assertEqual(signals.failed, ("9",))
        self.assertEqual(signals.stalled, ())
        self.assertEqual(signals.overlaps, ())

    def test_same_handle_collect_twice_keeps_one_end_line(self) -> None:
        script = Path(__file__).resolve().parent / "orchestrator.py"
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / ".team" / "sessions" / "9"
            folder.mkdir(parents=True)
            (folder / "result.md").write_text(
                "# 결과\n\n## 결과\n\n(아직 없음)\n",
                encoding="utf-8",
            )
            (folder / "state.md").write_text(
                "# 상태\n\n## 다음 할 일\n\n남은 일\n",
                encoding="utf-8",
            )
            (folder / "log.md").write_text(
                "2026-11-30T00:00:00Z Codex 시작 기록\n",
                encoding="utf-8",
            )
            store = root / ".team" / "orchestrator"
            store.mkdir()
            (store / "fake-1.json").write_text(
                json.dumps(
                    {
                        "ok": "예",
                        "handle": "fake-1",
                        "state": "끝",
                        "tool": "fake",
                        "work": "9",
                        "cwd": str(root),
                        "exit": "2",
                    }
                ),
                encoding="utf-8",
            )
            for _ in range(2):
                done = subprocess.run(
                    [sys.executable, str(script), "--root", str(root), "collect", "--handle", "fake-1"],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("state: 실패", done.stdout)
            log = (folder / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("종료 판정 실패"), 1)


if __name__ == "__main__":
    unittest.main()
