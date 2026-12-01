#!/usr/bin/env python3
"""후보 찾기는 정체와 파일 겹침만 보고 같은 입력이면 같은 결과를 낸다."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def log_at(when: datetime) -> str:
    return f"{stamp(when)} Codex 시작 기록\n"


def plan(*paths: str) -> str:
    lines = ["## 계획"]
    for index, path in enumerate(paths, start=1):
        lines.append(f"단위{index} | 없음 | {path} | 시험")
    return "\n".join(lines) + "\n"


class ReviewCandidatesTest(unittest.TestCase):
    def test_stall_includes_72_hours(self) -> None:
        from review_candidates import OpenWork, find_signals

        works = (
            OpenWork("1", plan("a.py"), log_at(NOW - timedelta(hours=72, seconds=1))),
            OpenWork("2", plan("b.py"), log_at(NOW - timedelta(hours=72))),
            OpenWork("3", plan("c.py"), log_at(NOW - timedelta(hours=71, minutes=59))),
            OpenWork("4", plan("d.py"), "시각이 없는 줄\n"),
        )
        signals = find_signals(works, NOW)
        self.assertEqual(signals.stalled, ("1", "2"))
        self.assertEqual(signals.overlaps, ())

    def test_directory_overlap_ignores_input_order(self) -> None:
        from review_candidates import OpenWork, find_signals

        fresh = log_at(NOW)
        ordered = (
            OpenWork("20", plan("scripts/a.py"), fresh),
            OpenWork("10", plan("scripts"), fresh),
            OpenWork("30", plan("other.py"), fresh),
        )
        shuffled = (ordered[2], ordered[0], ordered[1])
        left = find_signals(ordered, NOW)
        right = find_signals(shuffled, NOW)
        self.assertEqual(left, right)
        self.assertEqual(left.stalled, ())
        self.assertEqual(left.overlaps, (("10", "20"),))

    def test_no_signal_emits_nothing(self) -> None:
        from review_candidates import OpenWork, find_signals

        fresh = log_at(NOW)
        signals = find_signals(
            (
                OpenWork("1", plan("a.py"), fresh),
                OpenWork("2", plan("b.py"), fresh),
            ),
            NOW,
        )
        self.assertEqual(signals.stalled, ())
        self.assertEqual(signals.overlaps, ())

    def test_module_does_not_import_network_or_models(self) -> None:
        source = (ROOT / "scripts" / "review_candidates.py").read_text(encoding="utf-8")
        for name in ("subprocess", "socket", "urllib", "openai", "anthropic"):
            self.assertNotIn(name, source)


if __name__ == "__main__":
    unittest.main()
