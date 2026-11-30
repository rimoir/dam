#!/usr/bin/env python3
"""제안 묶음은 항목 형식과 숫자 작업 순서를 지킨다."""

import unittest
from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
UNDO = "상태만 바꾸고 폴더는 지우지 않으며 이슈는 다시 열면 된다"


def task(path: str, *criteria: str) -> str:
    lines = ["## 완료 기준", ""]
    for item in criteria:
        lines.append(f"- {item}")
    lines.extend(["", "## 계획", f"단위 | 없음 | {path} | 시험"])
    return "\n".join(lines) + "\n"


def stall_log() -> str:
    stamp = (NOW - timedelta(hours=24, seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"{stamp} Codex 시작 그대로\n"


def fail_log() -> str:
    return (
        "2026-11-30T01:00:00Z Codex 종료 판정 실패\n"
        "2026-11-30T02:00:00Z Codex 종료 판정 실패\n"
    )


def fresh_log() -> str:
    return NOW.strftime("%Y-%m-%dT%H:%M:%SZ") + " Codex 시작 방금\n"


class ProposalBundleTest(unittest.TestCase):
    def test_three_kinds_keep_words_and_numeric_order(self) -> None:
        from review_candidates import OpenWork, proposal_text

        works = (
            OpenWork("10", task("scripts/a.py", "기준 하나"), stall_log()),
            OpenWork("9", task("scripts"), fail_log()),
        )
        text = proposal_text(works, NOW)
        again = proposal_text((works[1], works[0]), NOW)
        self.assertEqual(text, again)
        self.assertLess(text.index("작업 9"), text.index("작업 10"))
        self.assertIn("종류: 합치기", text)
        self.assertIn("종류: 버리기", text)
        self.assertIn("종류: 재계획", text)
        self.assertIn("신호 근거: 파일 겹침", text)
        self.assertIn("신호 근거: 24시간 정체", text)
        self.assertIn("신호 근거: 실패 2회", text)
        self.assertIn("이유:", text)
        self.assertIn(f"되돌리는 법: {UNDO}", text)
        self.assertIn("넓어지는 범위:", text)
        self.assertIn("옮겨 오는 완료 기준", text)
        self.assertIn("기준 하나", text)
        for line in text.splitlines():
            if line.startswith("이유:") or line.startswith("되돌리는 법:"):
                self.assertEqual(line.count("이유:") + line.count("되돌리는 법:"), 1)

    def test_empty_scope_drops_only_that_merge(self) -> None:
        from review_candidates import OpenWork, proposal_text

        alone = proposal_text(
            (
                OpenWork("10", task("scripts/a.py"), fresh_log()),
                OpenWork("9", task("scripts"), fresh_log()),
            ),
            NOW,
        )
        self.assertEqual(alone, "")
        kept = proposal_text(
            (
                OpenWork("10", task("scripts/a.py"), stall_log()),
                OpenWork("9", task("scripts"), fresh_log()),
            ),
            NOW,
        )
        self.assertNotIn("종류: 합치기", kept)
        self.assertIn("종류: 버리기", kept)
        self.assertIn("작업 10", kept)

    def test_replan_undo_rewrites_the_recorded_plan(self) -> None:
        from review_candidates import OpenWork, proposal_text

        text = proposal_text((OpenWork("9", task("a.py"), fail_log()),), NOW)
        undo = [line for line in text.splitlines() if line.startswith("되돌리는 법:")]
        self.assertEqual(
            undo,
            [
                "되돌리는 법: 재계획 전 커밋의 `.team/sessions/<작업>/task.md`에서 `## 계획` 칸을 다시 쓴다. 완료 기준은 그대로다."
            ],
        )
        self.assertNotIn("기록에 남은 이전 계획 단위", text)


if __name__ == "__main__":
    unittest.main()
