#!/usr/bin/env python3
"""같은 에픽 겹침은 빼고, 정체와 실패와 겹침은 경계값으로 가른다."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def log_at(when: datetime) -> str:
    return f"{stamp(when)} Codex 시작 기록\n"


def task(path: str, epic: str | None = None, words: str = "Part of") -> str:
    head = f"{words} #{epic}\n\n" if epic else ""
    return head + f"## 계획\n단위 | 없음 | {path} | 시험\n"


def failure_log(count: int) -> str:
    lines = [stamp(NOW) + " Codex 시작 기록"]
    for index in range(count):
        lines.append(f"{stamp(NOW)} Codex 종료 판정 실패 {index}")
    return "\n".join(lines) + "\n"


class ReviewThresholdTest(unittest.TestCase):
    def test_same_epic_overlap_is_not_a_merge_signal(self) -> None:
        from review_candidates import OpenWork, find_signals

        fresh = log_at(NOW)
        same = find_signals(
            (
                OpenWork("177", task("scripts/a.py", "162"), fresh),
                OpenWork("178", task("scripts/a.py", "162", words="part of"), fresh),
            ),
            NOW,
        )
        self.assertEqual(same.overlaps, ())

    def test_other_epics_and_works_without_a_parent_still_overlap(self) -> None:
        from review_candidates import OpenWork, find_signals

        fresh = log_at(NOW)
        different = find_signals(
            (
                OpenWork("113", task("scripts/a.py", "113"), fresh),
                OpenWork("178", task("scripts/a.py", "162"), fresh),
            ),
            NOW,
        )
        self.assertEqual(different.overlaps, (("113", "178"),))
        one = find_signals(
            (
                OpenWork("10", task("scripts/a.py", "162"), fresh),
                OpenWork("11", task("scripts/a.py"), fresh),
            ),
            NOW,
        )
        self.assertEqual(one.overlaps, (("10", "11"),))
        neither = find_signals(
            (
                OpenWork("10", task("scripts/a.py"), fresh),
                OpenWork("11", task("scripts/a.py"), fresh),
            ),
            NOW,
        )
        self.assertEqual(neither.overlaps, (("10", "11"),))

    def test_stall_includes_72_hours_and_drops_the_minute_before(self) -> None:
        from review_candidates import OpenWork, find_signals, proposal_text

        under = find_signals(
            (OpenWork("1", task("a.py"), log_at(NOW - timedelta(hours=71, minutes=59))),),
            NOW,
        )
        exact = find_signals(
            (OpenWork("1", task("a.py"), log_at(NOW - timedelta(hours=72))),),
            NOW,
        )
        self.assertEqual(under.stalled, ())
        self.assertEqual(exact.stalled, ("1",))
        text = proposal_text(
            (OpenWork("1", task("a.py"), log_at(NOW - timedelta(hours=72))),),
            NOW,
        )
        self.assertIn("72시간 정체", text)
        self.assertNotIn("24시간", text)

    def test_two_failures_count_and_one_does_not(self) -> None:
        from review_candidates import OpenWork, find_signals

        one = find_signals((OpenWork("9", task("a.py"), failure_log(1)),), NOW)
        two = find_signals((OpenWork("9", task("a.py"), failure_log(2)),), NOW)
        self.assertEqual(one.failed, ())
        self.assertEqual(two.failed, ("9",))

    def test_one_shared_path_counts_and_zero_does_not(self) -> None:
        from review_candidates import OpenWork, find_signals

        fresh = log_at(NOW)
        none = find_signals(
            (
                OpenWork("1", task("a.py"), fresh),
                OpenWork("2", task("b.py"), fresh),
            ),
            NOW,
        )
        one = find_signals(
            (
                OpenWork("1", task("a.py"), fresh),
                OpenWork("2", task("a.py"), fresh),
            ),
            NOW,
        )
        self.assertEqual(none.overlaps, ())
        self.assertEqual(one.overlaps, (("1", "2"),))

    def test_spec_records_the_thresholds_and_why(self) -> None:
        spec = (ROOT / "docs" / "spec.md").read_text(encoding="utf-8")
        self.assertIn("72시간", spec)
        self.assertIn("같은 부모 에픽", spec)
        self.assertIn("113", spec)


if __name__ == "__main__":
    unittest.main()
