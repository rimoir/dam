#!/usr/bin/env python3
"""완료 기준이 그대로인 단위 조정은 승인 대상이 아니라는 문장을 규칙과 ADR에 둔다."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE = ROOT / ".rulesync" / "rules" / "dam.md"
ADR = ROOT / "docs" / "adr" / "0002-subagent-driven-development.md"
STOP = "계획에 없는 단위나 범위 변경은 멈추고 사람에게 묻는다"
EXEMPT = "완료 기준 목록이 한 글자도 안 바뀐 단위 조정은 승인 대상이 아니고 이유만 기록한다"
TYPO = "오타 수정도 범위 변경으로 보고 묻는다"


class ReplanRuleSentenceTest(unittest.TestCase):
    def test_rule_keeps_one_line_and_separates_the_exemption(self) -> None:
        text = RULE.read_text(encoding="utf-8")
        self.assertEqual(len(text.splitlines()), 44)
        self.assertLessEqual(len(text.splitlines()), 50)
        line = next(item for item in text.splitlines() if STOP in item)
        self.assertIn(EXEMPT, line)
        self.assertIn(TYPO, line)
        self.assertNotIn("0015-merge-approve-scope", text)
        for name in ("AGENTS.md", "CLAUDE.md"):
            generated = (ROOT / name).read_text(encoding="utf-8")
            generated_line = next(item for item in generated.splitlines() if STOP in item)
            self.assertIn(EXEMPT, generated_line)
            self.assertIn(TYPO, generated_line)

    def test_adr_adds_the_sentence_without_rewriting_the_decision(self) -> None:
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("## go의 범위", text)
        self.assertIn(
            "계획에 없는 단위를 더하거나 범위를 바꾸면 다시 멈추고 사람에게 묻는다",
            text,
        )
        self.assertIn(EXEMPT, text)
        self.assertIn(TYPO, text)
        self.assertIn("ADR 0015", text)
        self.assertIn("거짓 이유", text)


if __name__ == "__main__":
    unittest.main()
