#!/usr/bin/env python3
"""열린 작업의 정체와 파일 겹침을 같은 입력이면 같은 순서로 낸다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from orchestrator import is_failure_end, last_log_stamp, paths_overlap
from session_context import open_board_lines, read_plan_units

STALL_HOURS = 72
FAIL_COUNT = 2
OVERLAP_MIN = 1
_PARENT_EPIC = re.compile(r"(?i)(?<!\w)Part\s+of\s+#([0-9]+)")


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


def _parent_epic(task: str) -> str | None:
    found = _PARENT_EPIC.search(task)
    if found is None:
        return None
    return found.group(1)


def _same_parent(left: str, right: str) -> bool:
    one = _parent_epic(left)
    other = _parent_epic(right)
    return one is not None and one == other


def _shared_paths(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    return sum(1 for one in left for other in right if paths_overlap(one, other))


def find_signals(works: tuple[OpenWork, ...] | list[OpenWork], now: datetime) -> Signals:
    ordered = tuple(sorted(works, key=lambda item: item.work_id))
    limit = timedelta(hours=STALL_HOURS)
    stalled: list[str] = []
    for work in ordered:
        seen = _parsed_stamp(work.log)
        if seen is None:
            continue
        if now - seen >= limit:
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
            if _same_parent(left.task, right.task):
                continue
            right_files = _files(right.task)
            if _shared_paths(left_files, right_files) >= OVERLAP_MIN:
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


UNDO = "상태만 바꾸고 폴더는 지우지 않으며 이슈는 다시 열면 된다"
REPLAN_UNDO = "재계획 전 커밋의 `.team/sessions/<작업>/task.md`에서 `## 계획` 칸을 다시 쓴다. 완료 기준은 그대로다."


def _criteria(task: str) -> tuple[str, ...]:
    lines = task.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == "## 완료 기준":
            start = index + 1
            break
    if start is None:
        return ()
    found: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        text = line.strip()
        if text[:1] not in "-*":
            continue
        item = text[1:].strip()
        if item and item != "(없음)":
            found.append(item)
    return tuple(found)


def _id_key(work_id: str) -> str:
    if work_id.isdigit():
        return f"{int(work_id):010d}"
    return work_id


def _item_key(ids: tuple[str, ...], rank: int) -> tuple[str, str, int]:
    padded = tuple(_id_key(work_id) for work_id in ids)
    second = padded[1] if len(padded) > 1 else ""
    return padded[0], second, rank


def proposal_text(works: tuple[OpenWork, ...] | list[OpenWork], now: datetime) -> str:
    by_id = {work.work_id: work for work in works}
    signals = find_signals(tuple(by_id.values()), now)
    items: list[tuple[tuple[str, str, int], str]] = []
    for left, right in signals.overlaps:
        receiver, sender = sorted((left, right), key=_id_key)
        scope = _criteria(by_id[sender].task) if sender in by_id else ()
        if not scope:
            continue
        lines = [
            "종류: 합치기",
            f"작업: 작업 {receiver}",
            f"받는 쪽: 작업 {receiver}",
            f"보내는 쪽: 작업 {sender}",
            "신호 근거: 파일 겹침",
            "이유: 파일이 겹친다",
            f"되돌리는 법: {UNDO}",
            f"넓어지는 범위: 받는 쪽 작업 {receiver}에 옮겨 오는 완료 기준",
        ]
        lines.extend(f"- {item}" for item in scope)
        items.append((_item_key((receiver, sender), 0), "\n".join(lines)))
    for work_id in signals.stalled:
        lines = [
            "종류: 버리기",
            f"작업: 작업 {work_id}",
            f"신호 근거: {STALL_HOURS}시간 정체",
            f"이유: 로그가 {STALL_HOURS}시간 넘게 그대로다",
            f"되돌리는 법: {UNDO}",
        ]
        items.append((_item_key((work_id,), 1), "\n".join(lines)))
    for work_id in signals.failed:
        lines = [
            "종류: 재계획",
            f"작업: 작업 {work_id}",
            "신호 근거: 실패 2회",
            "이유: 워커 실패가 2회다",
            f"되돌리는 법: {REPLAN_UNDO}",
        ]
        items.append((_item_key((work_id,), 2), "\n".join(lines)))
    items.sort(key=lambda item: item[0])
    return "\n\n".join(block for _key, block in items)


def proposal_segments(
    works: tuple[OpenWork, ...] | list[OpenWork],
    now: datetime,
    request: str = "",
) -> tuple[str, ...]:
    segments: list[str] = []
    if request:
        segments.append(
            f"신호 근거 새 요청 {request}. 되돌리는 법 이 결정 줄을 지우면 알림이 사라진다"
        )
    text = proposal_text(works, now)
    for block in text.split("\n\n"):
        flat = " ".join(part.strip() for part in block.splitlines() if part.strip())
        if flat:
            segments.append(flat)
    return tuple(segments)


def proposal_from_root(root: Path, now: datetime) -> str:
    works: list[OpenWork] = []
    for work_id, _line in open_board_lines(root):
        folder = root / ".team" / "sessions" / work_id
        task_path = folder / "task.md"
        log_path = folder / "log.md"
        task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
        log = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
        works.append(OpenWork(work_id, task, log))
    return proposal_text(works, now)
