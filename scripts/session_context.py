#!/usr/bin/env python3
"""세션 시작 출력. 작성 세션은 현황판과 state.md를, 검증 역할은 네 칸만 낸다."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

INJECT_LIMIT = 4000
STATE_LIMIT = 2000
LOG_LINE_LIMIT = 200
RULE_LINE_LIMIT = 50
COMMAND_LINE_LIMIT = 40
RULE_REL = Path(".rulesync/rules/dam.md")
COMMAND_RELS = (
    Path(".claude/commands/mode.md"),
    Path(".agents/skills/mode/SKILL.md"),
)
SHORTEN_LINE = "상한을 넘었다. 상태 파일 또는 시작 주입을 줄여라.\n"
_SHA = re.compile(r"^[0-9a-f]{40}$")
WORK_ID = re.compile(
    r"^(?:[0-9]+|[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*)$"
)
CLOSED = frozenset({"완료", "닫힘"})
_MERGED_STATUS = re.compile(r"^합침\(.*\)$")
MODES = ("조사", "작은 수정", "기능", "이어받기")
BOARD_LINE = re.compile(
    r"^- (?P<id>\S+): 상태 (?P<status>[^,]+), 담당 [^,]+, 막힘 .*$"
)
ISSUE_AT_END = re.compile(r"([0-9]+)$")


def issue_id_from_branch(branch: str) -> str | None:
    name = branch.strip().replace("\\", "/").split("/")[-1]
    found = ISSUE_AT_END.search(name)
    if found is None:
        return None
    return found.group(1)


def current_branch(root: Path) -> str:
    ref = os.environ.get("GITHUB_HEAD_REF", "").strip()
    if ref:
        return ref
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "branch", "--show-current"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return ""
    if done.returncode != 0:
        return ""
    return done.stdout.strip()


def closed_status(status: str) -> bool:
    text = status.strip()
    if text in CLOSED or text == "버림":
        return True
    return _MERGED_STATUS.fullmatch(text) is not None


def open_board_lines(root: Path) -> list[tuple[str, str]]:
    path = root / ".team" / "board.md"
    if not path.is_file():
        return []
    found: list[tuple[str, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        match = BOARD_LINE.fullmatch(raw)
        if match is None:
            continue
        if closed_status(match.group("status")):
            continue
        if raw.endswith(", GitHub 닫힘") or raw.endswith(", GitHub 완료"):
            continue
        found.append((match.group("id"), raw))
    return found


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def assembled_start_context(root: Path, branch: str, switch: bool = False) -> tuple[str, int]:
    lines = open_board_lines(root)
    open_ids = {work_id for work_id, _line in lines}
    issue_id = issue_id_from_branch(branch)
    selected = issue_id if issue_id in open_ids else None
    state_text = ""
    if selected is not None:
        state_text = _read_text(root / ".team" / "sessions" / selected / "state.md")
    chunks: list[str] = []
    if lines:
        chunks.append("\n".join(line for _work_id, line in lines) + "\n")
    if selected is None:
        chunks.append(f"작업: 없음 (열린 줄 {len(lines)})\n")
    elif state_text:
        chunks.append(state_text)
        if not state_text.endswith("\n"):
            chunks.append("\n")
    if switch and selected is not None:
        log_text = _read_text(root / ".team" / "sessions" / selected / "log.md")
        tail_lines = log_text.splitlines(keepends=True)[-5:]
        tail = "".join(tail_lines)
        if tail:
            if chunks and not "".join(chunks).endswith("\n"):
                chunks.append("\n")
            chunks.append(tail if tail.endswith("\n") else tail + "\n")
    return "".join(chunks), len(state_text)


def render_start_context(root: Path, branch: str, switch: bool = False) -> str:
    body, state_len = assembled_start_context(root, branch, switch)
    if state_len > STATE_LIMIT or len(body) > INJECT_LIMIT:
        return SHORTEN_LINE
    return body


@dataclass(frozen=True)
class VerifyStart:
    criteria: str
    base: str
    head: str
    checks: str

    def __post_init__(self) -> None:
        if not self.criteria or self.criteria != self.criteria.strip():
            raise ValueError("완료 기준이 없다")
        if not self.checks or self.checks != self.checks.strip():
            raise ValueError("검사 명령이 없다")
        if _SHA.fullmatch(self.base) is None:
            raise ValueError("BASE 커밋 SHA가 아니다")
        if _SHA.fullmatch(self.head) is None:
            raise ValueError("HEAD 커밋 SHA가 아니다")


def render_verify_start(start: VerifyStart) -> str:
    return (
        f"완료 기준\n{start.criteria}\n"
        f"BASE\n{start.base}\n"
        f"HEAD\n{start.head}\n"
        f"검사 명령\n{start.checks}\n"
    )


def _plain(value: str, missing: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError(missing)
    return text


def verify_start_or_none(
    role: str | None,
    criteria: str | None,
    base: str | None,
    head: str | None,
    checks: str | None,
    switch: bool,
) -> VerifyStart | None:
    supplied = any(item is not None for item in (criteria, base, head, checks))
    if role is None and not supplied:
        return None
    if role is None:
        raise ValueError("역할 없이 검증 입력을 넘겼다")
    name = role.strip()
    if name != "검증":
        raise ValueError(f"검증 역할이 아니다: {name or role}")
    if switch:
        raise ValueError("검증 역할은 로그를 더하지 않는다")
    if criteria is None:
        raise ValueError("완료 기준이 없다")
    if base is None:
        raise ValueError("BASE 커밋 SHA가 없다")
    if head is None:
        raise ValueError("HEAD 커밋 SHA가 없다")
    if checks is None:
        raise ValueError("검사 명령이 없다")
    start = VerifyStart(
        criteria=_plain(criteria, "완료 기준이 없다"),
        base=_plain(base, "BASE 커밋 SHA가 없다"),
        head=_plain(head, "HEAD 커밋 SHA가 없다"),
        checks=_plain(checks, "검사 명령이 없다"),
    )
    if len(render_verify_start(start)) > INJECT_LIMIT:
        raise ValueError(f"검증 시작이 {INJECT_LIMIT}자를 넘는다")
    return start


def rotate_log(root: Path, work_id: str) -> Path | None:
    if WORK_ID.fullmatch(work_id) is None:
        raise SystemExit(f"작업ID 형식이 아니다: {work_id}")
    path = root / ".team" / "sessions" / work_id / "log.md"
    if not path.is_file():
        raise SystemExit(f"log.md가 없다: {work_id}")
    original = path.read_bytes()
    lines = original.decode("utf-8").splitlines(keepends=True)
    if len(lines) <= LOG_LINE_LIMIT:
        return None
    keep = LOG_LINE_LIMIT - 1
    moved = "".join(lines[:-keep]).encode("utf-8")
    kept = "".join(lines[-keep:])
    if original != moved + kept.encode("utf-8"):
        raise SystemExit("로그 앞부분을 그대로 옮기지 못한다")
    archive_dir = path.parent / "log"
    archive_dir.mkdir(exist_ok=True)
    number = 1
    while (archive_dir / f"{number:03d}.md").exists():
        number += 1
    archive = archive_dir / f"{number:03d}.md"
    archive.write_bytes(moved)
    path.write_text(f"이전: log/{number:03d}.md\n{kept}", encoding="utf-8")
    return archive


def _split_first_line(raw: bytes) -> tuple[bytes, bytes, bytes]:
    crlf = raw.find(b"\r\n")
    lf = raw.find(b"\n")
    if crlf != -1 and (lf == -1 or crlf < lf):
        return raw[:crlf], b"\r\n", raw[crlf + 2 :]
    if lf != -1:
        return raw[:lf], b"\n", raw[lf + 1 :]
    return raw, b"\n", b""


def set_mode(root: Path, branch: str, name: str) -> str:
    if name not in MODES:
        raise SystemExit(f"모드 이름이 아니다: {name}")
    issue_id = issue_id_from_branch(branch)
    open_ids = {work_id for work_id, _line in open_board_lines(root)}
    if issue_id is None or issue_id not in open_ids:
        return "열린 작업이 없다\n"
    state = root / ".team" / "sessions" / issue_id / "state.md"
    if not state.is_file():
        return "상태 파일이 없다\n"
    _first, ending, rest = _split_first_line(state.read_bytes())
    state.write_bytes(f"모드: {name}".encode("utf-8") + ending + rest)
    return f"모드: {name}\n"


def _unquote_git_path(body: str) -> str:
    text = body.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        inner = text[1:-1]
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return text


def _porcelain_paths(line: str) -> list[str]:
    if len(line) < 4:
        return []
    body = line[3:]
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(body):
        char = body[index]
        if char == '"':
            quoted = not quoted
            current.append(char)
            index += 1
            continue
        if not quoted and body.startswith(" -> ", index):
            parts.append("".join(current))
            current = []
            index += 4
            continue
        current.append(char)
        index += 1
    parts.append("".join(current))
    return [_unquote_git_path(part) for part in parts if part.strip()]


def code_dirty_paths(root: Path) -> list[str]:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise SystemExit(f"git status가 실패했다: {exc}") from exc
    if done.returncode != 0:
        raise SystemExit("git status가 실패했다")
    found: list[str] = []
    for line in done.stdout.splitlines():
        if len(line) < 4:
            continue
        for path in _porcelain_paths(line):
            if path == ".team" or path.startswith(".team/"):
                continue
            found.append(path)
    return found


def append_result(root: Path, branch: str, text: str) -> bool:
    issue_id = issue_id_from_branch(branch)
    open_ids = {work_id for work_id, _line in open_board_lines(root)}
    if issue_id is None or issue_id not in open_ids:
        return False
    path = root / ".team" / "sessions" / issue_id / "result.md"
    if not path.is_file():
        return False
    original = path.read_text(encoding="utf-8")
    if original and not original.endswith("\n"):
        original += "\n"
    path.write_text(original + text, encoding="utf-8")
    return True


PLAN_SCREEN = 40


def _named_section(text: str, heading: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == heading:
            start = index + 1
            break
    if start is None:
        return ""
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return "\n".join(lines[start:end])


def _plan_section(text: str) -> str:
    return _named_section(text, "## 계획")


def _plan_path(piece: str) -> str:
    text = piece.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _plan_fields(line: str) -> tuple[str, str, str, str] | None:
    text = line.strip()
    if text[:1] in "-*":
        text = text[1:].strip()
    if "|" not in text:
        return None
    parts = [part.strip() for part in text.split("|")]
    while len(parts) < 4:
        parts.append("")
    return parts[0], parts[1], parts[2], parts[3]


def _log_kind(parts: list[str]) -> str:
    if len(parts) >= 4 and parts[1] == "Claude" and parts[2] == "Code":
        return parts[3]
    if len(parts) >= 3 and parts[1] == "Codex":
        return parts[2]
    return ""


def _has_go(log_text: str) -> bool:
    for line in log_text.splitlines():
        if _log_kind(line.split()) == "go":
            return True
    return False


def read_plan_units(text: str) -> tuple[tuple[str, str, str, str], ...]:
    found: list[tuple[str, str, str, str]] = []
    for raw in _plan_section(text).splitlines():
        fields = _plan_fields(raw)
        if fields is not None:
            found.append(fields)
    return tuple(found)


def plan_unit_change(
    before: tuple[tuple[str, str, str, str], ...],
    after: tuple[tuple[str, str, str, str], ...],
) -> str:
    before_names = [item[0] for item in before]
    after_names = [item[0] for item in after]
    before_known = set(before_names)
    after_known = set(after_names)
    added = [name for name in after_names if name not in before_known]
    removed = [name for name in before_names if name not in after_known]
    before_files: dict[str, str] = {}
    before_deps: dict[str, str] = {}
    before_checks: dict[str, str] = {}
    for name, dep, files, check in before:
        before_files.setdefault(name, files)
        before_deps.setdefault(name, dep)
        before_checks.setdefault(name, check)

    def changed(previous: dict[str, str], index: int) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()
        for item in after:
            name = item[0]
            if name in previous and previous[name] != item[index] and name not in seen:
                found.append(name)
                seen.add(name)
        return found

    changed_files = changed(before_files, 2)
    changed_deps = changed(before_deps, 1)
    changed_checks = changed(before_checks, 3)
    shared_before = [name for name in before_names if name in after_known]
    shared_after = [name for name in after_names if name in before_known]
    parts: list[str] = []
    if added:
        parts.append("추가 " + ",".join(added))
    if removed:
        parts.append("빼기 " + ",".join(removed))
    if shared_before != shared_after:
        parts.append("순서 " + ",".join(after_names))
    if changed_files:
        parts.append("파일 " + ",".join(changed_files))
    if changed_deps:
        parts.append("의존 " + ",".join(changed_deps))
    if changed_checks:
        parts.append("검증 " + ",".join(changed_checks))
    return " ".join(parts)


def finished_unit_names(log_text: str) -> tuple[str, ...]:
    found: list[str] = []
    seen: set[str] = set()
    for line in log_text.splitlines():
        name = _end_unit_name(line.split())
        if name and name not in seen:
            seen.add(name)
            found.append(name)
    return tuple(found)


def _end_unit_name(parts: list[str]) -> str:
    if (
        len(parts) >= 6
        and parts[1] == "Claude"
        and parts[2] == "Code"
        and parts[3] == "종료"
        and parts[4] == "판정"
    ):
        rest = parts[5:]
    elif len(parts) >= 5 and parts[1] == "Codex" and parts[2] == "종료" and parts[3] == "판정":
        rest = parts[4:]
    else:
        return ""
    if "단위" not in rest:
        return ""
    name = " ".join(rest[rest.index("단위") + 1 :])
    return name.strip()


def blocked_finished_units(
    before: tuple[tuple[str, str, str, str], ...],
    after: tuple[tuple[str, str, str, str], ...],
    names: tuple[str, ...],
) -> tuple[str, ...]:
    def grouped(units: tuple[tuple[str, str, str, str], ...]) -> dict[str, list[tuple[str, str, str, str]]]:
        found: dict[str, list[tuple[str, str, str, str]]] = {}
        for item in units:
            found.setdefault(item[0], []).append(item)
        return found

    old = grouped(before)
    new = grouped(after)
    blocked: list[str] = []
    for name in names:
        if old.get(name) == new.get(name):
            continue
        blocked.append(name)
    return tuple(blocked)


def log_has_go(text: str) -> bool:
    return _has_go(text)


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _approval_tokens(line: str) -> list[str] | None:
    parts = line.split()
    if len(parts) >= 4 and parts[1] == "Claude" and parts[2] == "Code" and parts[3] == "재개":
        rest = parts[4:]
    elif len(parts) >= 3 and parts[1] == "Codex" and parts[2] == "재개":
        rest = parts[3:]
    else:
        return None
    if not rest or rest[0] != "승인":
        return None
    return rest[1:]


def _field(tokens: list[str], key: str) -> str:
    if key not in tokens:
        return ""
    index = tokens.index(key)
    if index + 1 >= len(tokens):
        return ""
    return tokens[index + 1]


def _line_gaps(tokens: list[str], proposal: str, item: str, now: datetime) -> tuple[str, ...]:
    missing: list[str] = []
    if not _field(tokens, "사람"):
        missing.append("사람")
    when = _field(tokens, "시각")
    if _STAMP.fullmatch(when) is None:
        missing.append("시각")
    else:
        moment = datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if moment > now:
            missing.append("시각이 아직 아니다")
    got_proposal = _field(tokens, "제안")
    got_item = _field(tokens, "항목")
    if not proposal or not got_proposal or got_proposal != proposal:
        missing.append("제안")
    if not item or not got_item or got_item != item:
        missing.append("항목")
    return tuple(missing)


def approval_gaps(log_text: str, proposal: str, item: str, now: datetime) -> tuple[str, ...]:
    if not proposal or not item:
        missing: list[str] = []
        if not proposal:
            missing.append("제안")
        if not item:
            missing.append("항목")
        return tuple(missing)
    last_gaps: tuple[str, ...] | None = None
    matched_gaps: tuple[str, ...] | None = None
    for line in log_text.splitlines():
        tokens = _approval_tokens(line)
        if tokens is None:
            continue
        gaps = _line_gaps(tokens, proposal, item, now)
        if not gaps:
            return ()
        last_gaps = gaps
        if _field(tokens, "제안") == proposal and _field(tokens, "항목") == item:
            matched_gaps = gaps
    if matched_gaps is not None:
        return matched_gaps
    if last_gaps is None:
        return ("승인 기록",)
    return last_gaps


_BASELINE = re.compile(r"기준선 ([0-9a-f]{12})\b")


def _heading_text(line: str) -> str:
    if line.startswith("\ufeff"):
        line = line[1:]
    return line.strip()


def _raw_section(text: str, heading: str) -> str | None:
    index = 0
    size = len(text)
    start = None
    while index <= size:
        end = index
        while end < size and text[end] not in "\r\n":
            end += 1
        line = text[index:end]
        newline = 0
        if end < size and text[end] == "\r":
            newline = 2 if end + 1 < size and text[end + 1] == "\n" else 1
        elif end < size and text[end] == "\n":
            newline = 1
        if start is None:
            if _heading_text(line) == heading:
                start = end + newline
        elif line.startswith("## "):
            return text[start:index]
        if newline == 0:
            break
        index = end + newline
    if start is None:
        return None
    return text[start:]


def criteria_section(task: str) -> str | None:
    return _raw_section(task, "## 완료 기준")


def criteria_baseline(section: str) -> str:
    return hashlib.sha256(section.encode("utf-8")).hexdigest()[:12]


def _go_rest(line: str) -> str | None:
    parts = line.split()
    if len(parts) >= 4 and parts[1] == "Claude" and parts[2] == "Code" and parts[3] == "go":
        return " ".join(parts[4:])
    if len(parts) >= 3 and parts[1] == "Codex" and parts[2] == "go":
        return " ".join(parts[3:])
    return None


def _latest_baseline(log_text: str) -> str | None:
    baseline = None
    seen = False
    for line in log_text.splitlines():
        rest = _go_rest(line)
        if rest is None:
            continue
        seen = True
        match = _BASELINE.search(rest)
        baseline = match.group(1) if match else None
    if not seen:
        return None
    return baseline


def criteria_line_delta(before: str, after: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    def kept(text: str) -> list[str]:
        return [line for line in text.splitlines() if line.strip()]

    def missing(source: list[str], other: list[str]) -> list[str]:
        pool = list(other)
        gone: list[str] = []
        for line in source:
            if line in pool:
                pool.remove(line)
            else:
                gone.append(line)
        return gone

    old = kept(before)
    new = kept(after)
    return tuple(missing(old, new)), tuple(missing(new, old))


def criteria_change_lines(
    head_task: str | None,
    current_task: str,
    log_text: str,
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    if head_task is None:
        return None
    before = criteria_section(head_task)
    after = criteria_section(current_task)
    if before is None or after is None:
        return None
    if criteria_baseline(before) != _latest_baseline(log_text):
        return None
    return criteria_line_delta(before, after)


def criteria_scope(task: str, log_text: str) -> str:
    section = criteria_section(task)
    if section is None:
        return "바뀜"
    baseline = _latest_baseline(log_text)
    if baseline is None:
        return "바뀜"
    if criteria_baseline(section) == baseline:
        return "그대로"
    return "바뀜"


_PLAIN_BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _names_main(target: str) -> bool:
    text = target.strip().replace("\\", "/")
    if not text:
        return False
    leaf = text.rstrip("/").split("/")[-1]
    return leaf.split(":")[-1] == "main"


def plain_work_branch(name: str, work_id: str) -> bool:
    if not _PLAIN_BRANCH.fullmatch(name):
        return False
    if ".." in name or "//" in name or "@{" in name:
        return False
    if name.startswith("/") or name.endswith("/") or name.endswith("."):
        return False
    return issue_id_from_branch(name) == work_id


def worker_push_refspec(branch: str) -> str:
    return f"refs/heads/{branch}:refs/heads/{branch}"


def worker_push_block(log_text: str, branch: str, work_id: str, target: str, force: bool) -> str | None:
    if force:
        return "force push는 거부한다"
    if not _has_go(log_text):
        return "승인 기록 줄이 없다"
    current = branch.strip()
    if _names_main(current) or not plain_work_branch(current, work_id):
        if _names_main(current):
            return "대상이 main이다"
        return "현재 브랜치가 작업 브랜치가 아니다"
    chosen = target.strip() or current
    if _names_main(chosen):
        return "대상이 main이다"
    if chosen != current:
        return "대상이 현재 브랜치가 아니다"
    return None


def plan_check(root: Path, work_id: str) -> tuple[list[str], str]:
    if WORK_ID.fullmatch(work_id) is None:
        return [f"작업ID가 이슈 번호가 아니다: {work_id}"], ""
    task = root / ".team" / "sessions" / work_id / "task.md"
    if not task.is_file():
        return [f"task.md가 없다: {work_id}"], ""
    body = task.read_text(encoding="utf-8")
    section = _plan_section(body)
    outside = _named_section(body, "## 계획 밖")
    errors: list[str] = []
    allowed: set[str] = set()
    found = 0
    for raw in section.splitlines():
        fields = _plan_fields(raw)
        if fields is None:
            continue
        name, dep, files, check = fields
        found += 1
        label = name or "(이름 없음)"
        for field, value in (("단위", name), ("의존", dep), ("파일", files), ("검증", check)):
            if not value:
                errors.append(f"{label}의 {field}이 없다")
        for piece in files.replace(",", " ").split():
            if piece:
                allowed.add(_plan_path(piece))
    if found == 0:
        errors.append("계획 단위가 없다")
    for raw in outside.splitlines():
        line = raw.strip()
        if not line:
            continue
        fields = _plan_fields(line)
        if fields is not None:
            name = fields[0] or "(이름 없음)"
        elif line[:1] in "-*":
            name = line[1:].strip() or "(이름 없음)"
        else:
            name = line
        errors.append(f"계획 밖 단위다: {name}")
    notices: list[str] = []
    content = [line for line in section.splitlines() if line.strip()]
    if len(content) > PLAN_SCREEN:
        notices.append("계획이 한 화면을 넘었다. 계획을 줄여라.")
    log_path = root / ".team" / "sessions" / work_id / "log.md"
    log_text = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
    if not _has_go(log_text):
        for path in code_dirty_paths(root):
            errors.append(f"go 전에 코드가 바뀌었다: {path}")
    elif allowed:
        for path in code_dirty_paths(root):
            if _plan_path(path) not in allowed and not path.startswith(".team/"):
                notices.append(f"파일 목록 밖이다: {path}")
    notice = "".join(item + "\n" for item in notices)
    return errors, notice


def _state_for_open_work(root: Path, branch: str) -> Path:
    issue_id = issue_id_from_branch(branch)
    open_ids = {work_id for work_id, _line in open_board_lines(root)}
    if issue_id is None or issue_id not in open_ids:
        raise SystemExit("열린 작업이 없다")
    state = root / ".team" / "sessions" / issue_id / "state.md"
    if not state.is_file():
        raise SystemExit("상태 파일이 없다")
    return state


def _mode_token(value: str) -> str:
    text = value.strip()
    for name in sorted(MODES, key=len, reverse=True):
        if text == name or text.startswith(name + " ") or text.startswith(name + "("):
            return name
    return ""


def begin_resume(root: Path, branch: str) -> str:
    state = _state_for_open_work(root, branch)
    first, ending, rest = _split_first_line(state.read_bytes())
    current = first.decode("utf-8")
    previous = current.split(":", 1)[1].strip() if current.startswith("모드:") else ""
    marker_prefix = "이전 모드:".encode("utf-8")
    if previous == "이어받기" and rest.startswith(marker_prefix):
        state.write_bytes("모드: 이어받기".encode("utf-8") + ending + rest)
        return "모드: 이어받기\n"
    marker = f"이전 모드: {previous}".encode("utf-8")
    if rest.startswith(marker_prefix):
        _old, old_end, rest = _split_first_line(rest)
        ending = old_end or ending
    state.write_bytes("모드: 이어받기".encode("utf-8") + ending + marker + ending + rest)
    return "모드: 이어받기\n"


def end_resume(root: Path, branch: str) -> str:
    state = _state_for_open_work(root, branch)
    found = False
    previous = ""
    kept: list[bytes] = []
    blob = state.read_bytes()
    while blob:
        line, ending, blob = _split_first_line(blob)
        text = line.decode("utf-8")
        if text.startswith("이전 모드:") and not found:
            found = True
            previous = text.split(":", 1)[1].strip()
            continue
        kept.append(line + ending)
        if not blob:
            break
    if not found:
        raise SystemExit("이전 모드가 없다")
    if previous and _mode_token(previous) == "":
        raise SystemExit(f"모드 이름이 아니다: {previous}")
    restored = "모드:" if previous == "" else f"모드: {previous}"
    body = b"".join(kept)
    _first, ending, rest = _split_first_line(body)
    state.write_bytes(restored.encode("utf-8") + (ending or b"\n") + rest)
    return f"{restored}\n"


def text_line_errors(root: Path) -> list[str]:
    errors: list[str] = []
    rule = root / RULE_REL
    if rule.is_file():
        count = len(rule.read_text(encoding="utf-8").splitlines())
        if count > RULE_LINE_LIMIT:
            errors.append(f"규칙 원본이 {RULE_LINE_LIMIT}줄을 넘는다: {count}")
    bodies: list[str] = []
    for rel in COMMAND_RELS:
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        bodies.append(text)
        count = len(text.splitlines())
        if count > COMMAND_LINE_LIMIT:
            errors.append(f"모드 명령 본문이 {COMMAND_LINE_LIMIT}줄을 넘는다: {rel.as_posix()} ({count})")
    if len(bodies) == 2 and bodies[0] != bodies[1]:
        errors.append("두 도구의 모드 명령 본문이 다르다")
    return errors


def limit_errors(root: Path, branch: str) -> list[str]:
    errors: list[str] = []
    sessions = root / ".team" / "sessions"
    if sessions.is_dir():
        for folder in sorted(path for path in sessions.iterdir() if path.is_dir()):
            state = folder / "state.md"
            if not state.is_file():
                continue
            text = state.read_text(encoding="utf-8")
            if len(text) > STATE_LIMIT:
                errors.append(
                    f"상태 파일이 {STATE_LIMIT}자를 넘는다: {folder.name} ({len(text)})"
                )
            log = folder / "log.md"
            if log.is_file():
                count = len(log.read_text(encoding="utf-8").splitlines())
                if count > LOG_LINE_LIMIT:
                    errors.append(
                        f"로그가 {LOG_LINE_LIMIT}줄을 넘는다: {folder.name} ({count})"
                    )
    body, _state_len = assembled_start_context(root, branch, False)
    if len(body) > INJECT_LIMIT:
        errors.append(f"시작 주입이 {INJECT_LIMIT}자를 넘는다: {len(body)}")
    return errors


_SHORT_SHA = 7


def _section_span(lines: list[str], heading: str) -> tuple[int, int] | None:
    start = None
    for index, line in enumerate(lines):
        if line.strip() == heading:
            start = index
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return start, end


def verification_log_line(stamp: str, tool: str, model: str, head: str) -> str:
    return f"{stamp} {tool} 종료 검증 PASS 모델 {model} 헤드 {head[:_SHORT_SHA]}"


def render_recorded_result(original: str, result_line: str, evidence: str) -> str | None:
    lines = original.splitlines()
    result_span = _section_span(lines, "## 결과")
    if result_span is None:
        return None
    start, end = result_span
    lines = lines[: start + 1] + ["", result_line, ""] + lines[end:]
    block = ["## 증거 요약", "", evidence, ""]
    evidence_span = _section_span(lines, "## 증거 요약")
    if evidence_span is None:
        lesson = _section_span(lines, "## 교훈 후보")
        if lesson is None:
            if lines and lines[-1] != "":
                lines.append("")
            lines.extend(block)
        else:
            at = lesson[0]
            lines = lines[:at] + block + lines[at:]
    else:
        es, ee = evidence_span
        lines = lines[:es] + block + lines[ee:]
    text = "\n".join(lines)
    if not text.endswith("\n"):
        text += "\n"
    return text
