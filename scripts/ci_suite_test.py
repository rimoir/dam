#!/usr/bin/env python3
"""CI python test가 저장소의 모든 검사 파일을 도는지 본다."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"


def test_files(root: Path) -> set[Path]:
    found: set[Path] = set()
    for path in root.rglob("*_test.py"):
        if any(part in {".git", "__pycache__"} for part in path.parts):
            continue
        found.add(path.resolve())
    return found


def python_test_script(text: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != "run: |":
            continue
        body: list[str] = []
        indent = len(lines[index + 1]) - len(lines[index + 1].lstrip(" "))
        for later in lines[index + 1 :]:
            if later.strip() and (len(later) - len(later.lstrip(" "))) < indent:
                break
            body.append(later.strip())
        return "\n".join(body)
    raise AssertionError("python test 실행 줄이 없다")


def _flag(line: str, name: str) -> str | None:
    match = re.search(rf"{name}\s+('(?:[^']*)'|\"(?:[^\"]*)\"|\S+)", line)
    if match is None:
        return None
    return match.group(1).strip("'\"")


def covered_by(script: str, root: Path) -> set[Path]:
    covered: set[Path] = set()
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for name in re.findall(r"(?:^|\s)(\S+_test\.py)", line):
            path = Path(name)
            if not path.is_absolute():
                path = root / path
            if path.is_file():
                covered.add(path.resolve())
        if "unittest" in line and "discover" in line:
            start = _flag(line, "-s") or "."
            pattern = _flag(line, "-p") or "test*.py"
            base = (root / start).resolve()
            if base.is_dir():
                covered.update(
                    path.resolve()
                    for path in base.rglob(pattern)
                    if path.stem.isidentifier()
                )
        if re.search(r"(?:^|\s)scripts/run_tests\.py(?:\s|$)", line):
            from run_tests import test_files as listed

            covered.update(path.resolve() for path in listed(root))
    return covered


class CiSuiteTest(unittest.TestCase):
    def test_ci_runs_every_test_file(self) -> None:
        script = python_test_script(CI.read_text(encoding="utf-8"))
        missing = sorted(
            path.relative_to(ROOT).as_posix()
            for path in test_files(ROOT) - covered_by(script, ROOT)
        )
        self.assertEqual(missing, [], "CI python test가 빠뜨린 검사: " + ", ".join(missing))


if __name__ == "__main__":
    unittest.main()
