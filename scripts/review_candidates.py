#!/usr/bin/env python3
"""열린 작업의 정체와 파일 겹침을 같은 입력이면 같은 순서로 낸다."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orchestrator import is_failure_end, last_log_stamp, paths_overlap
from session_context import open_board_lines, read_plan_units

STALL_HOURS = 24
FAIL_COUNT = 2


@dataclass(frozen=True)
class OpenWork:
    work_id: str
    task: str
    log: str


@dataclass(frozen=True)
class Signals:
    stalled: tuple[str, ...]
    overlaps: tuple[tuple[str, str], ...]
    failed: tuple[str, ...] = ()


def _files(task: str) -> tuple[str, ...]:
    found: list[str] = []
    for _name, _dep, files, _check in read_plan_units(task):
        found.extend(piece for piece in files.replace(",", " ").split() if piece)
    return tuple(found)


def _parsed_stamp(text: str) -> datetime | None:
    raw = last_log_stamp(text)
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def find_signals(works: tuple[OpenWork, ...] | list[OpenWork], now: datetime) -> Signals:
    ordered = tuple(sorted(works, key=lambda item: item.work_id))
    limit = timedelta(hours=STALL_HOURS)
    stalled: list[str] = []
    for work in ordered:
        seen = _parsed_stamp(work.log)
        if seen is None:
            continue
        if now - seen > limit:
            stalled.append(work.work_id)
    failed = [
        work.work_id
        for work in ordered
        if sum(1 for line in work.log.splitlines() if is_failure_end(line)) >= FAIL_COUNT
    ]
    overlaps: list[tuple[str, str]] = []
    for index, left in enumerate(ordered):
        left_files = _files(left.task)
        for right in ordered[index + 1 :]:
            right_files = _files(right.task)
            if any(paths_overlap(one, other) for one in left_files for other in right_files):
                overlaps.append(tuple(sorted((left.work_id, right.work_id))))
    overlaps.sort()
    return Signals(tuple(stalled), tuple(overlaps), tuple(failed))


def signals_from_root(root: Path, now: datetime) -> Signals:
    works: list[OpenWork] = []
    for work_id, _line in open_board_lines(root):
        folder = root / ".team" / "sessions" / work_id
        task_path = folder / "task.md"
        log_path = folder / "log.md"
        task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
        log = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
        works.append(OpenWork(work_id, task, log))
    return find_signals(works, now)
