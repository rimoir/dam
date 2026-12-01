#!/usr/bin/env python3
"""작업 노트 네 파일과 board.md 한 줄을 만든다.

도구 전용 형식을 쓰지 않는다. 같은 작업ID로 다시 실행해도 노트를 덮어쓰지 않는다.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from issue_tracker import (  # noqa: E402
    IssueRecord,
    IssueTrackerError,
    WorkView,
    is_one_line,
    load_tracker,
    redact,
)
from verify_report import (  # noqa: E402
    changed_stamp_paths,
    compare_stamps,
    digest_ok,
    dump_snapshot,
    expect_matches,
    load_snapshot,
    parse_verify_report,
    run_isolated_readonly,
    snapshot_digest,
    snapshot_outside,
    take_snapshot,
    verdict_word,
)
from verify_comment import judge_verify_comment, valid_session_id  # noqa: E402
from worker_merge import (  # noqa: E402
    author_session_from_body,
    merge_refusal,
    parse_created,
)
from verify_session import open_verify_session  # noqa: E402
from review_candidates import OpenWork, proposal_from_root, proposal_segments  # noqa: E402
from orchestrator import worker_block  # noqa: E402
from session_context import (  # noqa: E402
    INJECT_LIMIT,
    STATE_LIMIT,
    current_branch,
    approval_gaps,
    limit_errors,
    open_board_lines,
    render_start_context,
    render_verify_start,
    render_recorded_result,
    criteria_baseline,
    criteria_change_lines,
    criteria_scope,
    criteria_section,
    plan_unit_change,
    read_plan_units,
    blocked_finished_units,
    finished_unit_names,
    rotate_log,
    verification_log_line,
    verify_start_or_none,
    code_dirty_paths,
    begin_resume,
    end_resume,
    plan_check,
    set_mode,
    text_line_errors,
    worker_push_block,
    worker_push_refspec,
)

ISSUE_ID = re.compile(r"^[0-9]+$")
ISSUE_LINK = re.compile(r"^https://github.com/rimoir/dam/issues/[0-9]+$")
PROPOSAL_MARK = "- 재검토 제안:"
DATE_ID = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
SESSION_NAME = re.compile(r"^[A-Za-z0-9._\-\uac00-\ud7a3]{1,40}$")


def repo_root() -> Path:
    import os

    override = os.environ.get("TEAM_ROOT")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1]


def valid_work_id(work_id: str) -> bool:
    return bool(ISSUE_ID.fullmatch(work_id) or DATE_ID.fullmatch(work_id))


def render_task(work_id: str, issue: IssueRecord | None) -> str:
    if issue is None:
        goal = "(한 줄)"
        criteria = "- (관찰 가능한 조건)\n"
    else:
        goal = f"{issue.title}\n\n{issue.url}"
        if issue.acceptance:
            criteria = "".join(f"- {item}\n" for item in issue.acceptance)
        else:
            criteria = "- (없음)\n"
    return (
        f"# 작업 {work_id}\n\n"
        "## 목표\n\n"
        f"{goal}\n\n"
        "## 완료 기준\n\n"
        f"{criteria}\n"
        "## 계획\n\n"
        "- (단계)\n"
    )


def templates(work_id: str) -> dict[str, str]:
    return {
        "task.md": render_task(work_id, None),
        "state.md": (
            "모드:\n\n"
            f"# 상태 {work_id}\n\n"
            "## 지금 상태\n\n"
            "시작\n\n"
            "## 결정\n\n"
            "- (아직 없음)\n\n"
            "## 다음 할 일\n\n"
            "task.md의 계획을 채운 뒤 사람의 go를 기다린다.\n"
        ),
        "log.md": (
            f"# 로그 {work_id}\n\n"
            "한 줄 형식: `YYYY-MM-DDTHH:MM:SSZ 도구 종류 내용`\n\n"
            "도구는 `Claude Code` 또는 `Codex`다.\n"
            "종류는 시작, go, 종료, push, 재개 중 하나다.\n\n"
            "예: `2026-11-26T00:00:00Z Codex go 계획 승인`\n"
        ),
        "result.md": (
            f"# 결과 {work_id}\n\n"
            "## 결과\n\n"
            "(아직 없음)\n\n"
            "## 교훈 후보\n\n"
            "- (아직 없음)\n"
        ),
    }


def board_line(work_id: str, session: str) -> str:
    return f"- {work_id}: 상태 시작, 담당 {session}, 막힘 없음\n"


def ensure_board(root: Path, work_id: str, session: str) -> None:
    path = root / ".team" / "board.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = board_line(work_id, session)
    header = (
        "# 작업 현황\n\n"
        "한 줄 형식: `- <작업ID>: 상태 <상태>, 담당 <세션>, 막힘 <이유>`\n\n"
    )
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        text = handle.read()
        marker = f"\n- {work_id}:"
        if text.startswith(f"- {work_id}:") or marker in text:
            return
        if not text:
            handle.write(header)
        elif not text.endswith("\n"):
            handle.write("\n")
        handle.write(line)
        handle.flush()


def _drop_created(folder: Path, created_folder: bool, created_files: list[Path]) -> None:
    for path in created_files:
        path.unlink(missing_ok=True)
    if not created_folder:
        return
    try:
        folder.rmdir()
    except OSError:
        return
    try:
        folder.parent.rmdir()
    except OSError:
        return


def create_session(root: Path, work_id: str, session: str, tracker=None) -> None:
    if not valid_work_id(work_id):
        raise SystemExit(f"작업ID 형식이 아니다: {work_id}")
    if not SESSION_NAME.fullmatch(session):
        raise SystemExit(f"담당 세션 형식이 아니다: {session}")
    folder = root / ".team" / "sessions" / work_id
    task_path = folder / "task.md"
    bodies = templates(work_id)
    if ISSUE_ID.fullmatch(work_id) and not task_path.exists():
        active = tracker if tracker is not None else load_tracker(root)
        issue = active.read_issue(int(work_id))
        bodies["task.md"] = render_task(work_id, issue)
    created_folder = False
    created_files: list[Path] = []
    try:
        if not folder.exists():
            folder.mkdir(parents=True)
            created_folder = True
        for name, body in bodies.items():
            path = folder / name
            if path.exists():
                continue
            created_files.append(path)
            path.write_text(body, encoding="utf-8")
        ensure_board(root, work_id, session)
    except Exception:
        _drop_created(folder, created_folder, created_files)
        raise


_BOARD_ISSUE = re.compile(r"^(- [0-9]+: 상태 [^,\n]+, 담당 [^,\n]+, 막힘 [^,\n]+)")
_LAST_LOG = re.compile(r", 마지막 로그 ([^,\n]+)")


def github_clause(view: WorkView) -> str:
    if view.issue_closed:
        return "GitHub 닫힘"
    if view.pull_state == "open":
        word = {"pass": "통과", "fail": "실패", "pending": "아직 안 돎"}.get(
            view.checks, "아직 안 돎"
        )
        return f"GitHub 검토 중, 검사 {word}"
    if view.pull_state == "merged":
        return "GitHub 완료"
    return "GitHub 열림"


def _refresh_text(original: str, active) -> str:
    pieces: list[str] = []
    for line in original.splitlines(keepends=True):
        match = _BOARD_ISSUE.match(line.rstrip("\n"))
        if match is None:
            pieces.append(line)
            continue
        prefix = match.group(1)
        number = prefix.split(":", 1)[0][2:]
        view = active.read_status(int(number))
        ending = "\n" if line.endswith("\n") else ""
        rest = line.rstrip("\n")[match.end() :]
        last = _LAST_LOG.search(rest)
        last_clause = f", 마지막 로그 {last.group(1).strip()}" if last else ""
        pieces.append(f"{prefix}{last_clause}, {github_clause(view)}{ending}")
    return "".join(pieces)


_BOARD_EDIT = re.compile(
    r"^(- [0-9]+: 상태 )([^,\n]+)(, 담당 )([^,\n]+)(, 막힘 )([^,\n]+)(.*)$"
)


def work_id_from_pr_body(body: str) -> str | None:
    for line in body.splitlines():
        text = line.strip()
        if "/issues/" not in text:
            continue
        tail = text.rstrip("/").split("/")[-1]
        if tail.isdigit():
            return tail
    return None


def mark_board(root: Path, work_id: str, block: str, status: str | None = None) -> None:
    path = root / ".team" / "board.md"
    if not path.is_file():
        return
    reason = " ".join(block.replace(",", " ").split()) or "없음"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    changed = False
    for line in lines:
        bare = line.rstrip("\n")
        ending = "\n" if line.endswith("\n") else ""
        match = _BOARD_EDIT.fullmatch(bare)
        if match is None or bare.split(":", 1)[0][2:] != work_id:
            out.append(line)
            continue
        new_status = status if status is not None else match.group(2)
        out.append(
            f"{match.group(1)}{new_status}{match.group(3)}{match.group(4)}"
            f"{match.group(5)}{reason}{match.group(7)}{ending}"
        )
        changed = True
    if changed:
        path.write_text("".join(out), encoding="utf-8")


def refresh_board(root: Path, tracker=None) -> None:
    path = root / ".team" / "board.md"
    if not path.is_file():
        raise SystemExit("board.md가 없다")
    active = tracker if tracker is not None else load_tracker(root)
    with path.open("r+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        original = handle.read()
        updated = _refresh_text(original, active)
        if updated == original:
            return
        handle.seek(0)
        handle.write(updated)
        handle.truncate()


def pull_request_kind(state: object) -> str:
    if state == "MERGED":
        return "MERGED"
    if state == "OPEN" or state is None:
        return "OPEN"
    return "other"


def finish_merged_board(
    root: Path,
    tracker,
    work_id: str | None,
    sha: str,
    *,
    just_merged: bool,
) -> str:
    lead = f"머지 {sha}" if just_merged else f"이미 머지됨 {sha}"
    if not work_id or not (root / ".team" / "board.md").is_file():
        return f"{lead}\n"
    try:
        status = tracker.read_status(int(work_id))
    except (IssueTrackerError, SystemExit) as exc:
        detail = str(exc).strip() or "현황판을 읽지 못했다"
        raise SystemExit(f"{lead}\n현황판 갱신이 실패했다: {detail}\n다시 실행하라") from None
    if status.issue_closed:
        mark_board(root, work_id, "없음", status="완료")
    else:
        mark_board(root, work_id, "PR은 머지됐지만 이슈가 열려 있다")
    try:
        refresh_board(root, tracker)
    except (IssueTrackerError, SystemExit) as exc:
        detail = str(exc).strip() or "현황판을 읽지 못했다"
        raise SystemExit(f"{lead}\n현황판 갱신이 실패했다: {detail}\n다시 실행하라") from None
    if not status.issue_closed:
        raise SystemExit("PR은 머지됐지만 이슈가 열려 있다")
    return f"{lead}\n"


def run_worker_merge(root: Path, number: int) -> str:
    tracker = load_tracker(root)
    view = tracker.read_pull_request(number)
    head = view.get("headRefOid")
    created = view.get("createdAt")
    mergeable = view.get("mergeable")
    body = view.get("body") or ""
    raw_comments = view.get("comments") or []
    if not isinstance(head, str) or not isinstance(created, str) or not isinstance(mergeable, str):
        raise SystemExit("PR을 읽지 못했다")
    if not isinstance(body, str) or not isinstance(raw_comments, list):
        raise SystemExit("PR을 읽지 못했다")
    work_id = work_id_from_pr_body(body)
    kind = pull_request_kind(view.get("state"))
    if kind == "MERGED":
        return finish_merged_board(
            root,
            tracker,
            work_id,
            head.strip(),
            just_merged=False,
        )
    if kind != "OPEN":
        reason = "PR이 머지되지 않고 닫혀 있다"
        if work_id:
            mark_board(root, work_id, reason)
        raise SystemExit(reason)
    comments: list[str] = []
    for item in raw_comments:
        if isinstance(item, dict) and isinstance(item.get("body"), str):
            comments.append(item["body"])
        elif isinstance(item, str):
            comments.append(item)
        else:
            raise SystemExit("PR을 읽지 못했다")
    try:
        opened = parse_created(created)
    except ValueError as exc:
        raise SystemExit("PR을 읽지 못했다") from exc
    reason = merge_refusal(
        author_session=author_session_from_body(body),
        checks=tracker.read_pull_checks(number),
        comments=comments,
        head=head.strip(),
        created_at=opened,
        now=datetime.now(timezone.utc),
        mergeable=mergeable,
    )
    if reason:
        if work_id:
            mark_board(root, work_id, reason)
        raise SystemExit(reason)
    tracker.merge_squash(number, head.strip(), commanded=True)
    return finish_merged_board(
        root,
        tracker,
        work_id,
        head.strip(),
        just_merged=True,
    )


def run_worker_push(
    root: Path,
    work_id: str,
    title: str,
    tool: str,
    target: str,
    force: bool,
) -> str:
    if tool not in ("Claude Code", "Codex"):
        raise SystemExit("도구는 Claude Code 또는 Codex다")
    if not ISSUE_ID.fullmatch(work_id):
        raise SystemExit("작업ID가 이슈 번호가 아니다")
    if not title.strip():
        raise SystemExit("제목이 없다")
    log_path = root / ".team" / "sessions" / work_id / "log.md"
    if not log_path.is_file():
        raise SystemExit(f"log.md가 없다: {work_id}")
    branch = current_branch(root).strip()
    reason = worker_push_block(
        log_path.read_text(encoding="utf-8"),
        branch,
        work_id,
        target,
        force,
    )
    if reason:
        raise SystemExit(reason)
    session = os.environ.get("DAM_SESSION_ID", "").strip()
    if not valid_session_id(session):
        raise SystemExit("세션 id가 없거나 형식이 아니다")
    done = subprocess.run(
        ["git", "-C", str(root), "push", "origin", worker_push_refspec(branch)],
        check=False,
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "git push가 실패했다").strip()
        raise SystemExit(detail or "git push가 실패했다")
    return open_work_pr(root, work_id, title, tool, author_session=session)


def open_work_pr(
    root: Path,
    work_id: str,
    title: str,
    tool: str,
    tracker=None,
    author_session: str | None = None,
) -> str:
    if tool not in ("Claude Code", "Codex"):
        raise SystemExit("도구는 Claude Code 또는 Codex다")
    if not ISSUE_ID.fullmatch(work_id):
        raise SystemExit("작업ID가 이슈 번호가 아니다")
    if not title.strip():
        raise SystemExit("제목이 없다")
    log_path = root / ".team" / "sessions" / work_id / "log.md"
    if not log_path.is_file():
        raise SystemExit(f"log.md가 없다: {work_id}")
    active = tracker if tracker is not None else load_tracker(root)
    body = f"{active.issue_link(int(work_id))}\n"
    if author_session is not None:
        if not valid_session_id(author_session):
            raise SystemExit("세션 id가 없거나 형식이 아니다")
        body += f"세션 id: {author_session}\n"
    url = active.open_pull_request(title.strip(), body, commanded=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = log_path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        text += "\n"
    text += f"{stamp} {tool} push {url}\n"
    log_path.write_text(text, encoding="utf-8")
    return url


LIMIT = 10000


def summary_text(root: Path, work_id: str) -> str:
    if not valid_work_id(work_id):
        raise SystemExit(f"작업ID 형식이 아니다: {work_id}")
    path = root / ".team" / "sessions" / work_id / "state.md"
    if not path.is_file():
        raise SystemExit(f"state.md가 없다: {work_id}")
    text = path.read_text(encoding="utf-8")
    if len(text) > LIMIT:
        raise SystemExit(f"세션 시작 요약이 {LIMIT}자를 넘는다: {len(text)}")
    return text


def record_verification(
    root: Path,
    work_id: str,
    tool: str,
    model: str,
    head: str,
    text: str,
) -> tuple[int, str]:
    if tool not in ("Claude Code", "Codex"):
        return 1, "실패\n"
    model_text = model.strip()
    if not model_text or "\n" in model or "\r" in model:
        return 1, "실패\n"
    if not valid_work_id(work_id):
        return 1, "실패\n"
    folder = root / ".team" / "sessions" / work_id
    result_path = folder / "result.md"
    log_path = folder / "log.md"
    if not result_path.is_file() or not log_path.is_file():
        return 1, "실패\n"
    word = verdict_word(text, head)
    if word != "PASS":
        return 1, word + "\n"
    report = parse_verify_report(text)
    if report is None:
        return 1, "실패\n"
    safe_model = redact(model_text).strip()
    safe_evidence = redact(report.evidence).strip()
    if not safe_model or not safe_evidence or "\n" in safe_model or "\n" in safe_evidence:
        return 1, "실패\n"
    rendered = render_recorded_result(
        result_path.read_text(encoding="utf-8"),
        f"PASS 헤드 {report.head[:7]} 모델 {safe_model}",
        safe_evidence,
    )
    if rendered is None:
        return 1, "실패\n"
    log_raw = log_path.read_text(encoding="utf-8")
    if log_raw and not log_raw.endswith("\n"):
        log_raw += "\n"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = verification_log_line(stamp, tool, safe_model, report.head)
    result_path.write_text(rendered, encoding="utf-8")
    log_path.write_text(log_raw + line + "\n", encoding="utf-8")
    rotate_log(root, work_id)
    return 0, "남김\n"


def _open_works(root: Path) -> list[OpenWork]:
    works: list[OpenWork] = []
    for work_id, _line in open_board_lines(root):
        folder = root / ".team" / "sessions" / work_id
        task_path = folder / "task.md"
        log_path = folder / "log.md"
        task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
        log = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
        works.append(OpenWork(work_id, task, log))
    return works


def _without_proposal(state: str) -> str:
    kept = [line for line in state.splitlines() if not line.startswith(PROPOSAL_MARK)]
    text = "\n".join(kept)
    if state.endswith("\n"):
        text += "\n"
    return text


def _place_proposal(state: str, line: str) -> str:
    lines = state.splitlines()
    start = None
    for index, raw in enumerate(lines):
        if raw.strip() == "## 결정":
            start = index
            break
    if start is None:
        raise SystemExit("결정 칸이 없다")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    replaced = False
    out: list[str] = []
    for index, raw in enumerate(lines):
        if start < index < end and raw.startswith(PROPOSAL_MARK):
            if not replaced:
                out.append(line)
                replaced = True
            continue
        if start < index < end and raw.strip() == "- (아직 없음)" and not replaced:
            out.append(line)
            replaced = True
            continue
        out.append(raw)
    if not replaced:
        insert_at = start + 1
        if insert_at < len(out) and out[insert_at] == "":
            insert_at += 1
        out.insert(insert_at, line)
    text = "\n".join(out)
    if state.endswith("\n") or not text.endswith("\n"):
        if not text.endswith("\n"):
            text += "\n"
    return text


def _board_text(root: Path) -> str:
    lines = open_board_lines(root)
    if not lines:
        return ""
    return "\n".join(line for _work_id, line in lines) + "\n"


def _fit_proposal(state: str, segments: tuple[str, ...], board_len: int) -> tuple[str | None, str]:
    base = _without_proposal(state)
    reason = "시작 주입이 상한을 넘겨 제안을 쓰지 않았다"
    for count in range(len(segments), 0, -1):
        body = "; ".join(segments[:count])
        dropped = len(segments) - count
        extra = f" 외 {dropped}건" if dropped else ""
        line = f"{PROPOSAL_MARK} {body}{extra}"
        placed = _place_proposal(base, line)
        state_over = len(placed) > STATE_LIMIT
        inject_over = board_len + len(placed) > INJECT_LIMIT
        if count == 1:
            if state_over:
                reason = "상태 파일이 상한을 넘겨 제안을 쓰지 않았다"
            elif inject_over:
                reason = "시작 주입이 상한을 넘겨 제안을 쓰지 않았다"
        if state_over or inject_over:
            continue
        return line, ""
    return None, reason


def _gap_text(gaps: tuple[str, ...]) -> str:
    missing = [gap for gap in gaps if gap != "시각이 아직 아니다"]
    parts: list[str] = []
    if missing:
        parts.append(f"{', '.join(missing)}이 없다")
    if "시각이 아직 아니다" in gaps:
        parts.append("시각이 아직 아니다")
    return ", ".join(parts)


_STATUS_ONLY = re.compile(
    r"^(- \S+: 상태 )([^,\n]+)(, 담당 [^,\n]+, 막힘 [^,\n]+.*)$"
)


def _criteria_items(task: str) -> list[str]:
    section = criteria_section(task)
    if section is None:
        return []
    found: list[str] = []
    for line in section.splitlines():
        text = line.strip()
        if text[:1] not in "-*":
            continue
        item = text[1:].strip()
        if item and item != "(없음)":
            found.append(item)
    return found


def _heading_line(raw: str) -> str:
    text = raw.strip()
    if text.startswith("\ufeff"):
        text = text[1:].strip()
    return text


def _insert_before_heading(text: str, heading: str, addition: str) -> str:
    parts = text.splitlines(keepends=True)
    start = None
    end = len(parts)
    for index, raw in enumerate(parts):
        if _heading_line(raw) == heading:
            start = index + 1
            break
    if start is None:
        gap = "" if not text or text.endswith("\n") else "\n"
        extra = "" if not text or text.endswith("\n\n") else "\n"
        return f"{text}{gap}{extra}{heading}\n\n{addition}"
    for index in range(start, len(parts)):
        if parts[index].startswith("## "):
            end = index
            break
    insert_at = end
    if insert_at > start and parts[insert_at - 1].strip() == "":
        insert_at -= 1
    head = "".join(parts[:insert_at])
    if head and not head.endswith("\n"):
        head += "\n"
    tail = "".join(parts[insert_at:])
    return head + addition + tail


def _fill_result(text: str, sentence: str) -> str:
    parts = text.splitlines(keepends=True)
    start = None
    for index, raw in enumerate(parts):
        if _heading_line(raw) == "## 결과":
            start = index + 1
            break
    if start is None:
        return _insert_before_heading(text, "## 결과", sentence + "\n")
    end = len(parts)
    for index in range(start, len(parts)):
        if parts[index].startswith("## "):
            end = index
            break
    body = list(parts[start:end])
    for index, raw in enumerate(body):
        if raw.strip() == "(아직 없음)":
            ending = "\r\n" if raw.endswith("\r\n") else "\n"
            body[index] = sentence + ending
            return "".join(parts[:start] + body + parts[end:])
    insert_at = len(body)
    if insert_at and body[-1].strip() == "":
        insert_at -= 1
    head = "".join(parts[:start] + body[:insert_at])
    if head and not head.endswith("\n"):
        head += "\n"
    tail = "".join(body[insert_at:] + parts[end:])
    return head + sentence + "\n" + tail


def _status_replaced(text: str, work_id: str, status: str, who: str) -> tuple[str, str]:
    prefix = f"- {work_id}:"
    previous = None
    out: list[str] = []
    for raw in text.splitlines(keepends=True):
        bare = raw.rstrip("\r\n")
        ending = raw[len(bare) :]
        if bare.startswith(prefix):
            match = _STATUS_ONLY.fullmatch(bare)
            if match is None or not match.group(1).startswith(prefix):
                raise SystemExit(f"{who} 현황판 줄을 상태만 바꿀 수 없다")
            previous = match.group(2)
            bare = f"{match.group(1)}{status}{match.group(3)}"
        out.append(bare + ending)
    if previous is None:
        raise SystemExit(f"{who} 현황판 줄이 없다")
    return "".join(out), previous


_ISSUE_URL = re.compile(
    r"https://github\.com/([^/\s]+)/([^/\s]+)/issues/([0-9]+)(?:[?#][^\s]*)?"
)


def _issue_urls(task: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for match in _ISSUE_URL.finditer(task):
        url = f"https://github.com/{match.group(1)}/{match.group(2)}/issues/{match.group(3)}"
        if url in seen:
            continue
        seen.add(url)
        found.append((url, match.group(3)))
    return found


def _receiver_issue_link(task: str, receiver: str) -> str:
    urls = _issue_urls(task)
    if receiver.isdigit():
        for url, number in urls:
            if number == receiver:
                return url
        return f"https://github.com/rimoir/dam/issues/{receiver}"
    if urls:
        return urls[0][0]
    return f"받는 쪽 작업 {receiver}"


def _prepend_line(text: str, line: str) -> str:
    bom = ""
    body = text
    if body.startswith("\ufeff"):
        bom = "\ufeff"
        body = body[1:]
    prefix = line + "\n"
    if body.startswith(prefix):
        return bom + body
    return bom + prefix + body


def _write_note(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


_SCOPE_MARK = "옮겨 오는 완료 기준"
_EXTRA_ITEMS = re.compile(r" 외 [0-9]+건$")


_SEGMENT_BREAK = re.compile(r"; (?=종류:|신호 근거 새 요청)")


def _proposal_segments(root: Path, receiver: str) -> list[str]:
    path = root / ".team" / "sessions" / receiver / "state.md"
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    found: list[str] = []
    for line in text.splitlines():
        if not line.startswith(PROPOSAL_MARK):
            continue
        body = line[len(PROPOSAL_MARK) :].strip()
        body = _EXTRA_ITEMS.sub("", body).strip()
        found.extend(part.strip() for part in _SEGMENT_BREAK.split(body) if part.strip())
    return found


def _scope_body(segment: str) -> str:
    if _SCOPE_MARK not in segment:
        return ""
    rest = segment.split(_SCOPE_MARK, 1)[1].strip()
    if rest.startswith("- "):
        rest = rest[2:]
    return rest


def _covers(tokens: list[str], moving: list[str]) -> bool:
    if not moving:
        return True

    def walk(index: int, left: list[str]) -> bool:
        if not left:
            return True
        if index >= len(tokens):
            return False
        for end in range(index + 1, len(tokens) + 1):
            piece = " - ".join(tokens[index:end])
            if piece in left:
                taken = list(left)
                taken.remove(piece)
                if walk(end, taken):
                    return True
            elif walk(end, left):
                return True
        return False

    return walk(0, list(moving))


def _unapproved(body: str, moving: list[str]) -> list[str]:
    if not moving:
        return []
    if not body:
        return list(moving)
    tokens = body.split(" - ")
    spans = {
        " - ".join(tokens[start:end])
        for start in range(len(tokens))
        for end in range(start + 1, len(tokens) + 1)
    }
    absent = [line for line in moving if line not in spans]
    if absent:
        return absent
    if _covers(tokens, moving):
        return []
    return list(moving)


_FIELD_KEYS = (
    "종류",
    "작업",
    "받는 쪽",
    "보내는 쪽",
    "신호 근거",
    "이유",
    "되돌리는 법",
    "넓어지는 범위",
)


def _header_fields(segment: str) -> dict[str, str]:
    head = segment.split(_SCOPE_MARK, 1)[0]
    found_at: list[tuple[int, str, int]] = []
    for key in _FIELD_KEYS:
        token = f"{key}:"
        at = head.find(token)
        if at != -1:
            found_at.append((at, key, at + len(token)))
    found_at.sort()
    fields: dict[str, str] = {}
    for index, (_at, key, value_at) in enumerate(found_at):
        end = found_at[index + 1][0] if index + 1 < len(found_at) else len(head)
        fields[key] = head[value_at:end].strip()
    return fields


def _raw_criteria(task: str) -> list[str]:
    section = criteria_section(task)
    if section is None:
        return []
    found: list[str] = []
    for line in section.splitlines():
        body = line[1:] if line.startswith("\ufeff") else line
        body = body.lstrip(" \t")
        if body[:1] not in "-*":
            continue
        item = body[1:]
        if item.startswith(" "):
            item = item[1:]
        if item.strip() and item.strip() != "(없음)":
            found.append(item)
    return found


def scope_refusal(root: Path, receiver: str, sender: str, proposal: str, item: str) -> str | None:
    task_path = root / ".team" / "sessions" / sender / "task.md"
    if not task_path.is_file():
        return None
    moving = _raw_criteria(task_path.read_text(encoding="utf-8"))
    if not moving:
        return None
    if not proposal or not item.isdigit() or int(item) < 1:
        return "승인된 제안 항목이 없다"
    segments = _proposal_segments(root, receiver)
    index = int(item) - 1
    if index >= len(segments):
        return "승인된 제안 항목이 없다"
    segment = segments[index]
    fields = _header_fields(segment)
    if (
        fields.get("종류") != "합치기"
        or fields.get("받는 쪽") != f"작업 {receiver}"
        or fields.get("보내는 쪽") != f"작업 {sender}"
    ):
        return "승인된 제안 항목이 이 합치기가 아니다"
    missing = _unapproved(_scope_body(segment), moving)
    if not missing:
        return None
    lines = [f"제안에 없는 줄: {line}" for line in missing]
    lines.append("더 필요하면 새 제안과 승인이 필요하다")
    return "\n".join(lines)


def apply_merge(root: Path, receiver: str, sender: str) -> None:
    board_path = root / ".team" / "board.md"
    if not board_path.is_file():
        raise SystemExit("보내는 쪽 현황판 줄이 없다")
    receiver_task_path = root / ".team" / "sessions" / receiver / "task.md"
    sender_task_path = root / ".team" / "sessions" / sender / "task.md"
    sender_result_path = root / ".team" / "sessions" / sender / "result.md"
    if not receiver_task_path.is_file():
        raise SystemExit("받는 쪽 task.md가 없다")
    if not sender_task_path.is_file():
        raise SystemExit("보내는 쪽 task.md가 없다")
    with board_path.open("r+", encoding="utf-8", newline="") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        updated, previous = _status_replaced(handle.read(), sender, f"합침({receiver})", "보내는 쪽")
        sender_task = sender_task_path.read_text(encoding="utf-8")
        receiver_task = receiver_task_path.read_text(encoding="utf-8")
        moved = [f"- (작업 {sender}에서) {item}" for item in _criteria_items(sender_task)]
        new_task = receiver_task
        if moved:
            new_task = _insert_before_heading(
                receiver_task,
                "## 완료 기준",
                "".join(f"{line}\n" for line in moved),
            )
        sentence = "\n".join(
            (
                f"이유: 승인된 합치기로 받는 쪽 작업 {receiver}에 완료 기준을 옮겼다.",
                f"- 원래 상태: {previous}",
                (
                    f"- 되돌리기: 현황판 상태 칸을 {previous}로 되돌리고, "
                    f"받는 쪽 작업 {receiver}의 task.md 완료 기준에서 "
                    f"`- (작업 {sender}에서)`로 시작하는 줄을 지운다. "
                    f"이슈 다시 열기는 PM 단계."
                ),
            )
        )
        if sender_result_path.is_file():
            result_text = sender_result_path.read_text(encoding="utf-8")
        else:
            result_text = (
                f"# 결과 {sender}\n\n## 결과\n\n(아직 없음)\n\n## 교훈 후보\n\n- (아직 없음)\n"
            )
        new_result = _prepend_line(
            _fill_result(result_text, sentence),
            f"PM 닫기: 합침 {_receiver_issue_link(receiver_task, receiver)}",
        )
        if new_task != receiver_task:
            _write_note(receiver_task_path, new_task)
        _write_note(sender_result_path, new_result)
        handle.seek(0)
        handle.write(updated)
        handle.truncate()


def _euro(word: str) -> str:
    if not word:
        return "로"
    last = word[-1]
    code = ord(last)
    if 0xAC00 <= code <= 0xD7A3:
        batchim = (code - 0xAC00) % 28
        if batchim not in {0, 8}:
            return "으로"
    return "로"


def apply_discard(root: Path, work_id: str, reason: str, link: str) -> None:
    board_path = root / ".team" / "board.md"
    if not board_path.is_file():
        raise SystemExit("대상 현황판 줄이 없다")
    result_path = root / ".team" / "sessions" / work_id / "result.md"
    with board_path.open("r+", encoding="utf-8", newline="") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        updated, previous = _status_replaced(handle.read(), work_id, "버림", "대상")
        sentence = "\n".join(
            (
                f"이유: {redact(reason.strip())}",
                f"근거: {redact(link.strip())}",
                f"- 원래 상태: {previous}",
                (
                    f"- 되돌리기: 현황판 상태 칸을 {previous}{_euro(previous)} 되돌린다. "
                    "이슈 다시 열기는 PM 단계."
                ),
            )
        )
        if result_path.is_file():
            result_text = result_path.read_text(encoding="utf-8")
        else:
            result_text = f"# 결과 {work_id}\n\n## 결과\n\n(아직 없음)\n"
        _write_note(
            result_path,
            _prepend_line(
                _fill_result(result_text, sentence),
                f"PM 닫기: 버림 이유 {redact(reason.strip())} 근거 {redact(link.strip())}",
            ),
        )
        handle.seek(0)
        handle.write(updated)
        handle.truncate()


def run_execute(
    root: Path,
    kind: str,
    *,
    receiver: str,
    sender: str,
    work: str,
    proposal: str,
    item: str,
    now: datetime,
    reason: str = "",
    link: str = "",
) -> str:
    if kind == "합치기":
        sides = (("받는 쪽", receiver), ("보내는 쪽", sender))
        if not receiver or not sender:
            raise SystemExit("받는 쪽이나 보내는 쪽이 없다")
    elif kind == "버리기":
        sides = (("대상", work),)
        if not work:
            raise SystemExit("대상이 없다")
        if not reason.strip():
            raise SystemExit("이유가 없다")
        if not is_one_line(reason):
            raise SystemExit("이유에 줄바꿈이 있다")
        if not link.strip():
            raise SystemExit("근거 링크가 없다")
        if not is_one_line(link):
            raise SystemExit("근거 링크에 줄바꿈이 있다")
    else:
        raise SystemExit("종류가 아니다")
    problems: list[str] = []
    for label, work_id in sides:
        path = root / ".team" / "sessions" / work_id / "log.md"
        if not path.is_file():
            problems.append(f"{label} {work_id} 로그가 없다")
            continue
        gaps = approval_gaps(path.read_text(encoding="utf-8"), proposal, item, now)
        if gaps:
            problems.append(f"{label} {work_id} 로그에 {_gap_text(gaps)}")
    if problems:
        raise SystemExit("\n".join(problems))
    for label, work_id in sides:
        blocked = worker_block(root, work_id)
        if blocked:
            problems.append(f"{label} {blocked}")
    if problems:
        raise SystemExit("\n".join(problems))
    if kind == "합치기":
        blocked = scope_refusal(root, receiver, sender, proposal, item)
        if blocked:
            raise SystemExit(blocked)
        apply_merge(root, receiver, sender)
    elif kind == "버리기":
        apply_discard(root, work, reason, link)
    return "통과\n"


_SOURCE_MARKER = re.compile(r"`- \(작업 ([^)]+)에서\)`")
_RECEIVER_WORK = re.compile(r"받는 쪽 작업 ([0-9A-Za-z-]+)")
_RESTORABLE = frozenset({"시작", "진행", "대기", "검토"})


def _drop_source_lines(task: str, prefix: str) -> tuple[str, int]:
    bom = ""
    body = task
    if body.startswith("\ufeff"):
        bom = "\ufeff"
        body = body[1:]
    kept: list[str] = []
    removed = 0
    for raw in body.splitlines(keepends=True):
        bare = raw.rstrip("\r\n")
        if bare.lstrip(" \t").startswith(prefix):
            removed += 1
            continue
        kept.append(raw)
    return bom + "".join(kept), removed


def _read_kept(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _section_body(text: str, heading: str) -> str:
    parts = text.splitlines(keepends=True)
    start = None
    for index, raw in enumerate(parts):
        if _heading_line(raw) == heading:
            start = index + 1
            break
    if start is None:
        return ""
    end = len(parts)
    for index in range(start, len(parts)):
        if parts[index].lstrip("\ufeff").startswith("## "):
            end = index
            break
    return "".join(parts[start:end])


def _field_value(line: str, label: str) -> str | None:
    bare = line.strip()
    if bare.startswith("- "):
        bare = bare[2:].strip()
    prefix = f"{label}:"
    if not bare.startswith(prefix):
        return None
    return bare[len(prefix) :].strip()


def _undo_fields(text: str) -> tuple[str, str]:
    status = None
    undo = None
    for raw in _section_body(text, "## 결과").splitlines():
        if status is None:
            found = _field_value(raw, "원래 상태")
            if found is not None:
                status = found
                continue
        if undo is None:
            found = _field_value(raw, "되돌리기")
            if found is not None:
                undo = found
    if not status or not undo:
        raise SystemExit("되돌리는 법이 없다")
    if status not in _RESTORABLE:
        raise SystemExit("원래 상태가 아니다")
    return status, undo


def _undo_shape(undo: str, work_id: str) -> tuple[str, str | None, str | None]:
    marker = _SOURCE_MARKER.search(undo)
    if marker or "(작업" in undo:
        receiver = _RECEIVER_WORK.search(undo)
        if marker is None or receiver is None or marker.group(1) != work_id:
            raise SystemExit("출처 줄을 식별할 수 없다")
        return "합침", receiver.group(1), f"- (작업 {work_id}에서)"
    return "버림", None, None


def _board_status(text: str, work_id: str) -> str:
    prefix = f"- {work_id}:"
    for raw in text.splitlines():
        if not raw.startswith(prefix):
            continue
        match = _STATUS_ONLY.fullmatch(raw)
        if match is None or not match.group(1).startswith(prefix):
            raise SystemExit("대상 현황판 줄을 상태만 바꿀 수 없다")
        return match.group(2)
    raise SystemExit("대상 현황판 줄이 없다")


def _status_matches(kind: str, current: str, receiver: str | None) -> None:
    if kind == "합침" and current == f"합침({receiver})":
        return
    if kind == "버림" and current == "버림":
        return
    if current == "버림" or current.startswith("합침("):
        raise SystemExit("되돌리기 종류가 현황판과 다르다")
    raise SystemExit("현황판 상태가 합침이나 버림이 아니다")


def run_undo(root: Path, work_id: str, tool: str) -> str:
    if tool not in ("Codex", "Claude Code"):
        raise SystemExit("도구가 아니다")
    if not valid_work_id(work_id):
        raise SystemExit("작업ID가 아니다")
    folder = root / ".team" / "sessions" / work_id
    result_path = folder / "result.md"
    log_path = folder / "log.md"
    board_path = root / ".team" / "board.md"
    if not result_path.is_file():
        raise SystemExit("되돌리는 법이 없다")
    status, undo = _undo_fields(_read_kept(result_path))
    kind, receiver, prefix = _undo_shape(undo, work_id)
    new_task = None
    task_path = None
    if prefix:
        if receiver is None:
            raise SystemExit("출처 줄을 식별할 수 없다")
        task_path = root / ".team" / "sessions" / receiver / "task.md"
        if not task_path.is_file():
            raise SystemExit("받는 쪽 task.md가 없다")
        new_task, removed = _drop_source_lines(_read_kept(task_path), prefix)
        if removed == 0:
            raise SystemExit("지울 출처 줄이 없다")
    if not board_path.is_file():
        raise SystemExit("대상 현황판 줄이 없다")
    with board_path.open("r+", encoding="utf-8", newline="") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        current_text = handle.read()
        _status_matches(kind, _board_status(current_text, work_id), receiver)
        new_board, _previous = _status_replaced(current_text, work_id, status, "대상")
        if task_path is not None and new_task is not None:
            _write_note(task_path, new_task)
        handle.seek(0)
        handle.write(new_board)
        handle.truncate()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"{stamp} {tool} 재개 되살림 작업 {work_id}"
    text = _read_kept(log_path) if log_path.is_file() else ""
    ending = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith("\n"):
        text += ending
    _write_note(log_path, text + line + ending)
    return line + "\n"


def run_go(root: Path, work_id: str, tool: str) -> str:
    if tool not in ("Codex", "Claude Code"):
        raise SystemExit("도구가 아니다")
    if not valid_work_id(work_id):
        raise SystemExit("작업ID가 아니다")
    folder = root / ".team" / "sessions" / work_id
    task_path = folder / "task.md"
    log_path = folder / "log.md"
    if not task_path.is_file() or not log_path.is_file():
        raise SystemExit("노트가 없다")
    with task_path.open(encoding="utf-8", newline="") as handle:
        task_text = handle.read()
    section = criteria_section(task_text)
    if section is None:
        raise SystemExit("완료 기준 칸이 없다")
    digest = criteria_baseline(section)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"{stamp} {tool} go 승인 기준선 {digest}"
    text = log_path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        text += "\n"
    log_path.write_text(text + line + "\n", encoding="utf-8")
    return line + "\n"


def _go_tool(log_text: str) -> str | None:
    tool = None
    for line in log_text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[1] == "Claude" and parts[2] == "Code" and parts[3] == "go":
            tool = "Claude Code"
        elif len(parts) >= 3 and parts[1] == "Codex" and parts[2] == "go":
            tool = "Codex"
    return tool


def _previous_task(root: Path, work_id: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "show", f"HEAD:.team/sessions/{work_id}/task.md"],
            check=False,
            capture_output=True,
        )
    except OSError:
        return None
    if done.returncode != 0:
        return None
    try:
        return done.stdout.decode("utf-8")
    except UnicodeError:
        return None


def _add_decision_line(state: str, line: str) -> str:
    if line in state.splitlines():
        return state
    lines = state.splitlines()
    start = None
    for index, raw in enumerate(lines):
        if raw.strip() == "## 결정":
            start = index
            break
    if start is None:
        raise SystemExit("결정 칸이 없다")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    out: list[str] = []
    replaced = False
    for index, raw in enumerate(lines):
        if start < index < end and raw.strip() == "- (아직 없음)" and not replaced:
            out.append(line)
            replaced = True
            continue
        out.append(raw)
    if not replaced:
        insert_at = start + 1
        if insert_at < len(out) and out[insert_at] == "":
            insert_at += 1
        out.insert(insert_at, line)
    text = "\n".join(out)
    if not text.endswith("\n"):
        text += "\n"
    return text


def _go_command(work_id: str, tool: str) -> str:
    parts = ["python3", "scripts/team-session.py", "go", work_id, "--tool", tool]
    return " ".join(shlex.quote(part) for part in parts)


def _criteria_refusal(root: Path, work_id: str, task_text: str, log_text: str) -> str:
    tool = _go_tool(log_text) or "Codex"
    command = _go_command(work_id, tool)
    if criteria_section(task_text) is None:
        return "\n".join(
            [
                "완료 기준 칸이 없다. HR P 승인이 필요하다.",
                "## 완료 기준 칸을 먼저 적은 뒤 이 명령을 실행하면 승인 기록 줄이 새 기준선이 된다.",
                command,
            ]
        )
    lines = ["완료 기준이 달라 재계획을 진행하지 않았다"]
    changed = criteria_change_lines(_previous_task(root, work_id), task_text, log_text)
    if changed is None:
        lines.append("완료 기준이 기준선과 다르다")
    else:
        removed, added = changed
        lines.extend(f"빠진 줄: {line}" for line in removed)
        lines.extend(f"더한 줄: {line}" for line in added)
        if not removed and not added:
            lines.append("완료 기준 바이트가 기준선과 다르다")
    lines.append("HR P 승인이 필요하다. 이 명령을 실행하면 승인 기록 줄이 새 기준선이 된다.")
    lines.append(command)
    return "\n".join(lines)


def proposal_replan_reason(root: Path, work_id: str) -> str | None:
    text = proposal_from_root(root, datetime.now(timezone.utc))
    marker = f"작업: 작업 {work_id}"
    for block in text.split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if "종류: 재계획" not in lines or marker not in lines:
            continue
        for line in lines:
            if line.startswith("이유:"):
                return line.split(":", 1)[1].strip()
        return ""
    return None


def run_replan(root: Path, work_id: str, reason: str) -> str:
    if not valid_work_id(work_id):
        raise SystemExit("작업ID가 아니다")
    if not is_one_line(reason):
        raise SystemExit("이유에 줄바꿈이 있다")
    if not reason.strip():
        raise SystemExit("이유가 없다")
    folder = root / ".team" / "sessions" / work_id
    task_path = folder / "task.md"
    log_path = folder / "log.md"
    state_path = folder / "state.md"
    if not task_path.is_file() or not log_path.is_file() or not state_path.is_file():
        raise SystemExit("노트가 없다")
    errors, _notice = plan_check(root, work_id)
    if errors:
        raise SystemExit("\n".join(errors))
    with task_path.open(encoding="utf-8", newline="") as handle:
        task_text = handle.read()
    log_text = log_path.read_text(encoding="utf-8")
    if criteria_scope(task_text, log_text) != "그대로":
        raise SystemExit(_criteria_refusal(root, work_id, task_text, log_text))
    previous = _previous_task(root, work_id)
    if previous is None:
        raise SystemExit("이전 계획을 읽지 못했다")
    before_units = read_plan_units(previous)
    after_units = read_plan_units(task_text)
    blocked = blocked_finished_units(before_units, after_units, finished_unit_names(log_text))
    if blocked:
        shown = ", ".join(blocked)
        raise SystemExit(f"단위 {shown} 는 결과가 나왔다. 새 단위로 더해라.")
    changes = plan_unit_change(before_units, after_units)
    if not changes:
        raise SystemExit("바뀐 단위가 없다")
    tool = _go_tool(log_text)
    if tool not in ("Codex", "Claude Code"):
        raise SystemExit("도구가 아니다")
    safe_reason = redact(reason.strip())
    content = f"재계획 이유 {safe_reason} {changes}"
    marker = f" 종료 {content}"
    found = [raw for raw in log_text.splitlines() if marker in raw]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    recorded = found[-1] if found else f"{stamp} {tool} 종료 {content}"
    state = state_path.read_text(encoding="utf-8")
    updated = _add_decision_line(state, f"- {content}")
    if len(updated) > STATE_LIMIT:
        raise SystemExit("상태 파일이 상한을 넘는다")
    if not found:
        text = log_text
        if text and not text.endswith("\n"):
            text += "\n"
        log_path.write_text(text + recorded + "\n", encoding="utf-8")
    if updated != state:
        state_path.write_text(updated, encoding="utf-8")
    return recorded + "\n"


def run_review(root: Path, work_id: str, request: str) -> str:
    if request and ISSUE_LINK.fullmatch(request) is None:
        raise SystemExit("이슈 링크 형식이 아니다")
    if not valid_work_id(work_id):
        raise SystemExit("작업ID가 아니다")
    state_path = root / ".team" / "sessions" / work_id / "state.md"
    if not state_path.is_file():
        raise SystemExit("state.md가 없다")
    segments = proposal_segments(_open_works(root), datetime.now(timezone.utc), request)
    if not segments:
        return "신호 없음\n"
    state = state_path.read_text(encoding="utf-8")
    line, reason = _fit_proposal(state, segments, len(_board_text(root)))
    if line is None:
        raise SystemExit(reason)
    state_path.write_text(_place_proposal(_without_proposal(state), line), encoding="utf-8")
    return line + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="작업 노트 폴더를 만든다.")
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="네 노트와 board 한 줄을 만든다.")
    new.add_argument("work_id")
    new.add_argument("--session", default="미정")
    summary = sub.add_parser("summary", help="세션 시작 요약으로 state.md만 출력한다.")
    summary.add_argument("work_id")
    start = sub.add_parser(
        "start-context",
        help="현황판의 열린 줄과 작업 하나의 state.md를 낸다.",
    )
    start.add_argument(
        "--switch",
        action="store_true",
        help="도구를 바꿀 때 로그 마지막 5줄을 더한다.",
    )
    start.add_argument("--role", default=None)
    start.add_argument("--criteria", default=None)
    start.add_argument("--base", default=None)
    start.add_argument("--head", default=None)
    start.add_argument("--checks", default=None)
    verify_session = sub.add_parser("verify-session", help="훅 없는 복사본에서 검증 세션을 띄운다.")
    verify_session.add_argument("--criteria", required=True)
    verify_session.add_argument("--base", required=True)
    verify_session.add_argument("--head", required=True)
    verify_session.add_argument("--checks", required=True)
    merge = sub.add_parser("worker-merge", help="조건을 모두 확인한 뒤에만 squash 머지한다.")
    merge.add_argument("number")
    ship = sub.add_parser("worker-push", help="승인된 작업 브랜치로만 push하고 PR을 연다.")
    ship.add_argument("work_id")
    ship.add_argument("--title", required=True)
    ship.add_argument("--tool", required=True)
    ship.add_argument("--target", default="")
    ship.add_argument("--force", action="store_true")
    pull = sub.add_parser("pull", help="사람이 명령했을 때만 PR을 연다.")
    pull.add_argument("work_id")
    pull.add_argument("--title", required=True)
    pull.add_argument("--tool", required=True)
    sub.add_parser("board", help="현황판을 읽기로 갱신한다.")
    rotate = sub.add_parser("rotate", help="로그가 상한을 넘으면 앞부분을 log/로 옮긴다.")
    rotate.add_argument("work_id")
    sub.add_parser("check", help="상태 파일과 로그와 시작 주입 상한을 검사한다.")
    mode = sub.add_parser("mode", help="열린 작업 상태 파일 첫 줄의 모드만 바꾼다.")
    mode.add_argument("name", nargs="+")
    sub.add_parser("code-clean", help="코드 파일이 바뀌지 않았는지 읽기만 한다.")
    record = sub.add_parser("verify-record", help="통과한 검증 결과를 노트에 남긴다.")
    record.add_argument("--work", required=True)
    record.add_argument("--tool", required=True)
    record.add_argument("--model", required=True)
    record.add_argument("--head", required=True)
    record.add_argument("--text", required=True)
    comment = sub.add_parser("verify-comment", help="검증 코멘트가 검토 기록인지 판정한다.")
    comment.add_argument("--head", required=True)
    comment.add_argument("--text", required=True)
    judge = sub.add_parser("verify-judge", help="검증 결과 문자열을 판정한다.")
    judge.add_argument("--head", required=True)
    judge.add_argument("--text", required=True)
    readonly = sub.add_parser("verify-readonly", help="작업 폴더 스냅샷을 찍거나 비교한다.")
    readonly.add_argument("--begin", action="store_true")
    readonly.add_argument("--end", action="store_true")
    readonly.add_argument("--isolated", action="store_true")
    readonly.add_argument("--snapshot", default="")
    readonly.add_argument("--expect", default="")
    readonly.add_argument("--command", dest="verify_command", default="")
    plan = sub.add_parser("plan-check", help="기능 계획의 네 칸을 읽기만 한다.")
    plan.add_argument("work_id")
    execute = sub.add_parser("execute", help="승인 기록과 워커 확인 뒤에 합치기를 실행한다.")
    execute.add_argument("kind", choices=("합치기", "버리기"))
    execute.add_argument("--receiver", default="")
    execute.add_argument("--sender", default="")
    execute.add_argument("--work", default="")
    execute.add_argument("--proposal", required=True)
    execute.add_argument("--item", required=True)
    execute.add_argument("--now", required=True)
    execute.add_argument("--reason", default="")
    execute.add_argument("--link", default="")
    undo = sub.add_parser("되살리기", help="노트에 적힌 되돌리는 법대로 합침이나 버림을 되돌린다.")
    undo.add_argument("work_id")
    undo.add_argument("--tool", required=True)
    go = sub.add_parser("go", help="HR P 승인 기록 줄에 완료 기준 기준선을 남긴다.")
    go.add_argument("work_id")
    go.add_argument("--tool", required=True)
    replan = sub.add_parser("replan", help="완료 기준이 그대로인 계획 단위 변경을 이유와 함께 진행한다.")
    replan.add_argument("work_id")
    replan.add_argument("--reason", default="")
    replan.add_argument("--proposal", action="store_true")
    review = sub.add_parser("review", help="새 요청을 알리고 제안 한 줄을 결정 칸에 올린다.")
    review.add_argument("work_id")
    review.add_argument("--request", default="")
    resume = sub.add_parser("resume", help="이어받기 모드로 바꾸거나 이전 모드로 돌린다.")
    resume.add_argument("step", choices=("begin", "end"))
    args = parser.parse_args(argv)
    root = repo_root()
    try:
        if args.command == "new":
            create_session(root, args.work_id, args.session)
        elif args.command == "summary":
            sys.stdout.write(summary_text(root, args.work_id))
        elif args.command == "start-context":
            try:
                selected = verify_start_or_none(
                    args.role,
                    args.criteria,
                    args.base,
                    args.head,
                    args.checks,
                    args.switch,
                )
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            if selected is None:
                sys.stdout.write(render_start_context(root, current_branch(root), args.switch))
            else:
                sys.stdout.write(render_verify_start(selected))
        elif args.command == "verify-session":
            try:
                selected = verify_start_or_none(
                    "검증",
                    args.criteria,
                    args.base,
                    args.head,
                    args.checks,
                    False,
                )
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            if selected is None:
                raise SystemExit("검증 입력이 없다")
            code, out, err = open_verify_session(root, render_verify_start(selected))
            sys.stdout.write(out)
            if err:
                sys.stderr.write(err if err.endswith("\n") else err + "\n")
            return code
        elif args.command == "worker-merge":
            if not ISSUE_ID.fullmatch(args.number):
                raise SystemExit("PR 번호가 아니다")
            sys.stdout.write(run_worker_merge(root, int(args.number)))
        elif args.command == "worker-push":
            url = run_worker_push(
                root,
                args.work_id,
                args.title,
                args.tool,
                args.target,
                args.force,
            )
            sys.stdout.write(url + "\n")
        elif args.command == "pull":
            sys.stdout.write(open_work_pr(root, args.work_id, args.title, args.tool) + "\n")
        elif args.command == "board":
            refresh_board(root)
        elif args.command == "rotate":
            rotate_log(root, args.work_id)
        elif args.command == "mode":
            sys.stdout.write(set_mode(root, current_branch(root), " ".join(args.name)))
        elif args.command == "code-clean":
            dirty = code_dirty_paths(root)
            if dirty:
                print("\n".join(dirty), file=sys.stderr)
                return 1
        elif args.command == "verify-record":
            code, out = record_verification(
                root,
                args.work,
                args.tool,
                args.model,
                args.head,
                args.text,
            )
            sys.stdout.write(out)
            return code
        elif args.command == "verify-comment":
            word = judge_verify_comment(args.text, args.head)
            sys.stdout.write(word + "\n")
            return 0 if word == "검토 기록" else 1
        elif args.command == "verify-judge":
            word = verdict_word(args.text, args.head)
            sys.stdout.write(word + "\n")
            return 0 if word == "PASS" else 1
        elif args.command == "verify-readonly":
            if args.isolated:
                if args.begin or args.end or not args.verify_command.strip() or not args.snapshot:
                    sys.stdout.write("실패\n")
                    return 1
                word = run_isolated_readonly(root, args.verify_command, Path(args.snapshot))
                sys.stdout.write(word + "\n")
                return 0 if word == "깨끗" else 1
            if args.begin == args.end or not args.snapshot:
                sys.stdout.write("실패\n")
                return 1
            snap = Path(args.snapshot)
            if not snapshot_outside(root, snap):
                sys.stdout.write("실패\n")
                return 1
            if args.begin:
                try:
                    data = dump_snapshot(take_snapshot(root)).encode("utf-8")
                except OSError:
                    sys.stdout.write("실패\n")
                    return 1
                snap.write_bytes(data)
                sys.stdout.write(snapshot_digest(data) + "\n")
                return 0
            if not digest_ok(args.expect.strip()):
                sys.stdout.write("실패\n")
                return 1
            if not snap.is_file():
                sys.stdout.write("실패\n")
                return 1
            try:
                raw_bytes = snap.read_bytes()
            except OSError:
                sys.stdout.write("실패\n")
                return 1
            if not expect_matches(raw_bytes, args.expect.strip()):
                sys.stdout.write("실패\n")
                return 1
            try:
                raw = raw_bytes.decode("utf-8")
            except UnicodeError:
                sys.stdout.write("실패\n")
                return 1
            before = load_snapshot(raw)
            if before is None:
                sys.stdout.write("실패\n")
                return 1
            try:
                after = take_snapshot(root)
            except OSError:
                sys.stdout.write("실패\n")
                return 1
            word = compare_stamps(before, after)
            sys.stdout.write(word + "\n")
            if word == "실패":
                names = changed_stamp_paths(before, after)
                if names:
                    print("\n".join(names), file=sys.stderr)
            return 0 if word == "깨끗" else 1
        elif args.command == "plan-check":
            errors, notice = plan_check(root, args.work_id)
            if notice:
                sys.stdout.write(notice)
            if errors:
                print("\n".join(errors), file=sys.stderr)
                return 1
        elif args.command == "execute":
            try:
                moment = datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError as exc:
                raise SystemExit("시각이 아니다") from exc
            sys.stdout.write(
                run_execute(
                    root,
                    args.kind,
                    receiver=args.receiver,
                    sender=args.sender,
                    work=args.work,
                    proposal=args.proposal,
                    item=args.item,
                    now=moment,
                    reason=args.reason,
                    link=args.link,
                )
            )
        elif args.command == "되살리기":
            sys.stdout.write(run_undo(root, args.work_id, args.tool))
        elif args.command == "go":
            sys.stdout.write(run_go(root, args.work_id, args.tool))
        elif args.command == "replan":
            if args.proposal and args.reason.strip():
                raise SystemExit("이유는 제안과 같이 적지 않는다")
            reason = args.reason
            if args.proposal:
                found = proposal_replan_reason(root, args.work_id)
                if found is None:
                    raise SystemExit("재계획 항목이 없다")
                reason = found
            sys.stdout.write(run_replan(root, args.work_id, reason))
        elif args.command == "review":
            sys.stdout.write(run_review(root, args.work_id, args.request))
        elif args.command == "resume":
            if args.step == "begin":
                sys.stdout.write(begin_resume(root, current_branch(root)))
            else:
                sys.stdout.write(end_resume(root, current_branch(root)))
        elif args.command == "check":
            errors = limit_errors(root, current_branch(root))
            errors.extend(text_line_errors(root))
            if errors:
                print("\n".join(errors), file=sys.stderr)
                return 1
    except IssueTrackerError as exc:
        print(redact(str(exc)), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
