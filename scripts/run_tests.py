#!/usr/bin/env python3
"""저장소의 *_test.py를 빠짐없이 실행한다. 로컬과 CI가 이 명령을 같이 쓴다."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


def test_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for path in root.rglob("*_test.py"):
        if not path.is_file():
            continue
        if any(part in {".git", "__pycache__"} for part in path.parts):
            continue
        found.append(path)
    return sorted(found)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    total = 0
    for path in test_files(root):
        shown = path.relative_to(root).as_posix()
        print(shown, flush=True)
        result = subprocess.run(
            [sys.executable, str(path), "-v"],
            cwd=root,
            capture_output=True,
            text=True,
        )
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        match = re.search(r"Ran (\d+) test", result.stdout + result.stderr)
        if match:
            total += int(match.group(1))
        if result.returncode != 0:
            print(f"합계 {total}", flush=True)
            return result.returncode
    print(f"합계 {total}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
