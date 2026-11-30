#!/usr/bin/env python3
"""team-session 생성기의 실패 우선 검사."""

import fcntl
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team-session.py"
TRACKER = ROOT / "scripts" / "issue_tracker.py"


def install_fake_gh(root: Path) -> Path:
    bindir = root / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "gh"
    script.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys

log_path = os.environ.get("GH_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")
failed = os.environ.get("GH_FAIL")
if failed:
    sys.stderr.write(failed)
    if not failed.endswith("\\n"):
        sys.stderr.write("\\n")
    sys.exit(1)
raw = os.environ.get("GH_RAW")
if raw is not None:
    sys.stdout.write(raw)
    sys.exit(0)
args = sys.argv[1:]
if len(args) >= 3 and args[0] == "issue" and args[1] == "view":
    number = args[2]
    custom = os.environ.get("GH_JSON_FILE")
    if custom:
        sys.stdout.write(open(custom, encoding="utf-8").read())
        sys.exit(0)
    body = "### Acceptance Criteria\\n\\n- [ ] 조건 %s\\n" % number
    json.dump(
        {
            "title": "이슈 %s" % number,
            "url": "https://github.com/rimoir/dam/issues/%s" % number,
            "body": body,
        },
        sys.stdout,
    )
    sys.exit(0)
sys.stderr.write("거절된 gh 호출\\n")
sys.exit(3)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def run(
    root: Path,
    *args: str,
    gh_fail: str | None = None,
    gh_json: dict | None = None,
    gh_raw: str | None = None,
    path_mode: str = "fake",
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env.pop("GH_FAIL", None)
    env.pop("GH_JSON_FILE", None)
    env.pop("GH_RAW", None)
    if path_mode == "fake":
        bindir = install_fake_gh(root)
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        env["GH_LOG"] = str(root / "gh.log")
        if gh_fail is not None:
            env["GH_FAIL"] = gh_fail
        if gh_json is not None:
            payload = root / "issue.json"
            payload.write_text(json.dumps(gh_json), encoding="utf-8")
            env["GH_JSON_FILE"] = str(payload)
        if gh_raw is not None:
            env["GH_RAW"] = gh_raw
    elif path_mode == "bare":
        python_bin = shutil.which("python3")
        if not python_bin:
            raise RuntimeError("python3가 없다")
        bindir = root / "barebin"
        bindir.mkdir(parents=True, exist_ok=True)
        git_bin = shutil.which("git")
        if not git_bin:
            raise RuntimeError("git가 없다")
        for name, target in (("python3", python_bin), ("git", git_bin)):
            link = bindir / name
            if not link.exists():
                link.symlink_to(target)
        env["PATH"] = str(bindir)
    return subprocess.run(
        ["python3", str(SCRIPT), *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"모듈을 열지 못했다: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def section_map(text: str) -> dict[str, str]:
    parts = text.split("\n## ")
    found: dict[str, str] = {}
    for part in parts[1:]:
        name, _, body = part.partition("\n")
        found[name.strip()] = body
    return found


class NewSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_new_writes_four_notes_and_one_board_line(self) -> None:
        result = run(self.root, "new", "12", "--session", "dev")
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.root / ".team" / "sessions" / "12"
        for name in ("task.md", "state.md", "log.md", "result.md"):
            text = (folder / name).read_text(encoding="utf-8")
            self.assertIn("12", text)
        task = (folder / "task.md").read_text(encoding="utf-8")
        self.assertIn("목표", task)
        self.assertIn("완료 기준", task)
        self.assertIn("계획", task)
        state = (folder / "state.md").read_text(encoding="utf-8")
        self.assertIn("지금 상태", state)
        self.assertIn("결정", state)
        self.assertIn("다음 할 일", state)
        log = (folder / "log.md").read_text(encoding="utf-8")
        self.assertIn("시작", log)
        self.assertIn("push", log)
        result_text = (folder / "result.md").read_text(encoding="utf-8")
        self.assertIn("결과", result_text)
        self.assertIn("교훈 후보", result_text)
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertEqual(board.count("\n- 12:"), 1)
        self.assertIn("담당 dev", board)
        self.assertIn("막힘", board)

    def test_second_work_does_not_clobber_the_first(self) -> None:
        first = run(self.root, "new", "12")
        self.assertEqual(first.returncode, 0, first.stderr)
        task = self.root / ".team" / "sessions" / "12" / "task.md"
        task.write_text(task.read_text(encoding="utf-8") + "\n손글씨\n", encoding="utf-8")
        before = task.read_bytes()
        second = run(self.root, "new", "13", "--session", "other")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(task.read_bytes(), before)
        self.assertTrue((self.root / ".team" / "sessions" / "13" / "state.md").is_file())
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertIn("\n- 12:", board)
        self.assertIn("\n- 13:", board)
        self.assertEqual(board.count("\n- 12:"), 1)

    def test_date_id_is_accepted_and_escape_is_rejected(self) -> None:
        ok = run(self.root, "new", "2026-11-26-memo")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue((self.root / ".team" / "sessions" / "2026-11-26-memo" / "task.md").is_file())
        bad = run(self.root, "new", "../outside")
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse((self.root / "outside").exists())

    def test_log_line_names_the_tool(self) -> None:
        result = run(self.root, "new", "15")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = (self.root / ".team" / "sessions" / "15" / "log.md").read_text(encoding="utf-8")
        self.assertIn("YYYY-MM-DDTHH:MM:SSZ", log)
        self.assertIn("Claude Code", log)
        self.assertIn("Codex", log)
        for kind in ("시작", "go", "종료", "push", "재개"):
            self.assertIn(kind, log)

    def test_summary_is_state_only_and_within_limit(self) -> None:
        created = run(self.root, "new", "14")
        self.assertEqual(created.returncode, 0, created.stderr)
        state = self.root / ".team" / "sessions" / "14" / "state.md"
        state.write_text("다음 할 일\n계획을 쓴다\n", encoding="utf-8")
        log = self.root / ".team" / "sessions" / "14" / "log.md"
        log.write_text("로그전문-MARKER\n", encoding="utf-8")
        result = run(self.root, "summary", "14")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "다음 할 일\n계획을 쓴다\n")
        self.assertNotIn("로그전문-MARKER", result.stdout)
        self.assertLessEqual(len(result.stdout), 10000)

    def test_summary_fails_when_state_exceeds_limit(self) -> None:
        created = run(self.root, "new", "14")
        self.assertEqual(created.returncode, 0, created.stderr)
        state = self.root / ".team" / "sessions" / "14" / "state.md"
        state.write_text("가" * 10001, encoding="utf-8")
        result = run(self.root, "summary", "14")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("10000", result.stderr)

    def test_parallel_new_keeps_both_board_lines(self) -> None:
        env = os.environ.copy()
        for i in range(25):
            root = self.root / f"try{i}"
            root.mkdir()
            bindir = install_fake_gh(root)
            env["TEAM_ROOT"] = str(root)
            env["PATH"] = str(bindir) + os.pathsep + os.environ.get("PATH", "")
            env["GH_LOG"] = str(root / "gh.log")
            env.pop("GH_FAIL", None)
            env.pop("GH_JSON_FILE", None)
            env.pop("GH_RAW", None)
            first = subprocess.Popen(
                ["python3", str(SCRIPT), "new", "12", "--session", "s12"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            second = subprocess.Popen(
                ["python3", str(SCRIPT), "new", "13", "--session", "s13"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            err1 = first.communicate()[1]
            err2 = second.communicate()[1]
            self.assertEqual(first.returncode, 0, err1)
            self.assertEqual(second.returncode, 0, err2)
            board = (root / ".team" / "board.md").read_text(encoding="utf-8")
            self.assertEqual(board.count("\n- 12:"), 1, board)
            self.assertEqual(board.count("\n- 13:"), 1, board)


class IssueStartTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_issue_fields_land_in_the_existing_sections(self) -> None:
        payload = {
            "title": "[M3b] 제목",
            "url": "https://github.com/rimoir/dam/issues/30",
            "body": (
                "### Objective\n본문\n\n"
                "### Covers\n"
                "Covers: 첫째 조건\n"
                "Covers: 둘째 조건\n"
            ),
        }
        result = run(self.root, "new", "30", gh_json=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        task = (self.root / ".team" / "sessions" / "30" / "task.md").read_text(encoding="utf-8")
        parts = section_map(task)
        self.assertIn("[M3b] 제목", parts["목표"])
        self.assertIn("https://github.com/rimoir/dam/issues/30", parts["목표"])
        self.assertNotIn("첫째 조건", parts["목표"])
        self.assertIn("첫째 조건", parts["완료 기준"])
        self.assertIn("둘째 조건", parts["완료 기준"])
        self.assertNotIn("[M3b] 제목", parts["완료 기준"])
        self.assertIn("(단계)", parts["계획"])
        for name in ("state.md", "log.md", "result.md"):
            self.assertTrue((self.root / ".team" / "sessions" / "30" / name).is_file())
        board = (self.root / ".team" / "board.md").read_text(encoding="utf-8")
        self.assertEqual(board.count("\n- 30:"), 1)
        self.assertIn("상태 시작", board)

    def test_acceptance_checkboxes_become_the_criteria_list(self) -> None:
        payload = {
            "title": "체크 제목",
            "url": "https://github.com/rimoir/dam/issues/4",
            "body": (
                "### Acceptance Criteria\n\n"
                "- [ ] 열린 조건\n"
                "- [x] 끝난 조건\n\n"
                "### Covers\n"
                "Covers: 이쪽은 목록에 넣지 않는다\n"
            ),
        }
        result = run(self.root, "new", "4", gh_json=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        task = (self.root / ".team" / "sessions" / "4" / "task.md").read_text(encoding="utf-8")
        parts = section_map(task)
        self.assertIn("- 열린 조건", parts["완료 기준"])
        self.assertIn("- 끝난 조건", parts["완료 기준"])
        self.assertNotIn("이쪽은 목록에 넣지 않는다", parts["완료 기준"])

    def test_missing_criteria_leave_an_empty_marker(self) -> None:
        payload = {
            "title": "기준 없는 이슈",
            "url": "https://github.com/rimoir/dam/issues/8",
            "body": "설명만 있다",
        }
        result = run(self.root, "new", "8", gh_json=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        task = (self.root / ".team" / "sessions" / "8" / "task.md").read_text(encoding="utf-8")
        self.assertIn("- (없음)", section_map(task)["완료 기준"])

    def test_fake_tracker_matches_cli_task(self) -> None:
        session = load_module(SCRIPT, "team_session_under_test")
        record = session.IssueRecord(
            number=30,
            title="같은제목",
            url="https://github.com/rimoir/dam/issues/30",
            acceptance=("기준 하나", "기준 둘"),
        )

        class Fake:
            def read_issue(self, number: int):
                self.number = number
                return record

        fake = Fake()
        session.create_session(self.root, "30", "dev", fake)
        via_fake = (self.root / ".team" / "sessions" / "30" / "task.md").read_text(encoding="utf-8")
        self.assertEqual(fake.number, 30)
        other = self.root / "cli"
        other.mkdir()
        payload = {
            "title": "같은제목",
            "url": "https://github.com/rimoir/dam/issues/30",
            "body": "### Acceptance Criteria\n\n- [ ] 기준 하나\n- [ ] 기준 둘\n",
        }
        result = run(other, "new", "30", gh_json=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        via_cli = (other / ".team" / "sessions" / "30" / "task.md").read_text(encoding="utf-8")
        self.assertEqual(via_fake, via_cli)
        self.assertIn("같은제목", section_map(via_cli)["목표"])
        self.assertIn("https://github.com/rimoir/dam/issues/30", section_map(via_cli)["목표"])
        self.assertIn("- 기준 하나", section_map(via_cli)["완료 기준"])
        self.assertIn("- 기준 둘", section_map(via_cli)["완료 기준"])

    def test_new_only_views_the_issue(self) -> None:
        result = run(self.root, "new", "30")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = (self.root / "gh.log").read_text(encoding="utf-8").strip()
        self.assertEqual(log.count("\n") + 1, 1)
        self.assertIn("issue view 30", log)
        self.assertIn("--json title,url,body", log)
        for banned in ("comment", "close", "edit", " pr ", "label", "api"):
            self.assertNotIn(banned, log)

    def test_rerun_keeps_handwritten_task_and_skips_read(self) -> None:
        first = run(self.root, "new", "30")
        self.assertEqual(first.returncode, 0, first.stderr)
        task = self.root / ".team" / "sessions" / "30" / "task.md"
        task.write_text(task.read_text(encoding="utf-8") + "\n손글씨\n", encoding="utf-8")
        before = task.read_bytes()
        log = self.root / "gh.log"
        log.unlink()
        second = run(self.root, "new", "30", gh_fail="should not run")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(task.read_bytes(), before)
        self.assertFalse(log.exists())

    def test_read_failure_leaves_no_session(self) -> None:
        result = run(self.root, "new", "30", gh_fail="gh auth login")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("이슈를 읽지 못했다", result.stderr)
        self.assertIn("gh auth login", result.stderr)
        self.assertFalse((self.root / ".team" / "sessions" / "30").exists())
        self.assertFalse((self.root / ".team" / "board.md").exists())

    def test_read_failure_keeps_existing_files(self) -> None:
        folder = self.root / ".team" / "sessions" / "12"
        folder.mkdir(parents=True)
        keep = folder / "notes.md"
        keep.write_text("증거\n", encoding="utf-8")
        result = run(self.root, "new", "12", gh_fail="network down")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(keep.read_text(encoding="utf-8"), "증거\n")
        self.assertFalse((folder / "task.md").exists())
        self.assertFalse((self.root / ".team" / "board.md").exists())

    def test_bad_json_leaves_no_session(self) -> None:
        result = run(self.root, "new", "30", gh_raw="not-json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("이슈를 읽지 못했다", result.stderr)
        self.assertFalse((self.root / ".team" / "sessions" / "30").exists())

    def test_missing_gh_leaves_no_notes(self) -> None:
        result = run(self.root, "new", "41", path_mode="bare")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gh", result.stderr)
        self.assertFalse((self.root / ".team" / "sessions" / "41").exists())

    def test_secret_in_gh_error_is_not_echoed(self) -> None:
        secret = "ghp_" + ("A" * 36)
        result = run(self.root, "new", "30", gh_fail="login failed " + secret)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(secret, result.stderr)
        self.assertNotIn(secret, result.stdout)
        self.assertFalse((self.root / ".team" / "sessions" / "30").exists())

    def test_date_id_does_not_call_gh(self) -> None:
        session = load_module(SCRIPT, "team_session_date")

        class Boom:
            def read_issue(self, number: int):
                raise AssertionError("date id must not read")

        session.create_session(self.root, "2026-11-26-memo", "dev", Boom())
        task = (self.root / ".team" / "sessions" / "2026-11-26-memo" / "task.md").read_text(encoding="utf-8")
        self.assertIn("(한 줄)", section_map(task)["목표"])
        self.assertNotIn("github.com", task)
        result = run(self.root, "new", "2026-11-26-other")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.root / "gh.log"
        self.assertFalse(log.exists())

    def test_unknown_tracker_leaves_no_notes(self) -> None:
        team = self.root / ".team"
        team.mkdir(parents=True)
        (team / "adapters.lock").write_text("issue-tracker: linear\n", encoding="utf-8")
        result = run(self.root, "new", "30")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("linear", result.stderr)
        self.assertFalse((team / "sessions").exists())
        self.assertFalse((self.root / "gh.log").exists())

    def test_github_lock_still_reads(self) -> None:
        team = self.root / ".team"
        team.mkdir(parents=True)
        (team / "adapters.lock").write_text(
            "# 선택 결과\nissue-tracker: github\nreport: dooray\n",
            encoding="utf-8",
        )
        result = run(self.root, "new", "30")
        self.assertEqual(result.returncode, 0, result.stderr)
        task = (team / "sessions" / "30" / "task.md").read_text(encoding="utf-8")
        self.assertIn("이슈 30", section_map(task)["목표"])

    def test_criteria_heading_in_this_repo_fills_the_list(self) -> None:
        payload = {
            "title": "노트 쌓기",
            "url": "https://github.com/rimoir/dam/issues/2",
            "body": (
                "### 사용자 관점의 완료 조건\n\n"
                "검증은 실제 세션과 생성된 파일로 한다.\n\n"
                "- [ ] 첫 조건\n"
                "- [x] 둘째 조건\n"
            ),
        }
        result = run(self.root, "new", "2", gh_json=payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        criteria = section_map(
            (self.root / ".team" / "sessions" / "2" / "task.md").read_text(encoding="utf-8")
        )["완료 기준"]
        self.assertIn("- 첫 조건", criteria)
        self.assertIn("- 둘째 조건", criteria)
        self.assertNotIn("(없음)", criteria)

    def test_bom_lock_does_not_call_github(self) -> None:
        team = self.root / ".team"
        team.mkdir(parents=True)
        (team / "adapters.lock").write_bytes("\ufeffissue-tracker: linear\n".encode("utf-8"))
        result = run(self.root, "new", "30")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("linear", result.stderr)
        self.assertFalse((team / "sessions").exists())
        self.assertFalse((self.root / "gh.log").exists())

    def test_unreadable_lock_leaves_no_notes(self) -> None:
        team = self.root / ".team"
        team.mkdir(parents=True)
        (team / "adapters.lock").write_bytes(b"\xff\xfeissue")
        result = run(self.root, "new", "30")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("adapters.lock", result.stderr)
        self.assertFalse((team / "sessions").exists())
        self.assertFalse((self.root / "gh.log").exists())

    def test_failed_write_leaves_no_session(self) -> None:
        bindir = install_fake_gh(self.root)
        payload = self.root / "issue.json"
        payload.write_text(
            json.dumps(
                {
                    "title": "큰" + ("가" * 2000),
                    "url": "https://github.com/rimoir/dam/issues/30",
                    "body": "### Acceptance Criteria\n\n- [ ] 긴 조건\n",
                }
            ),
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["TEAM_ROOT"] = str(self.root)
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        env["GH_JSON_FILE"] = str(payload)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        result = subprocess.run(
            ["bash", "-c", 'ulimit -f 1; python3 "$1" new 30', "bash", str(SCRIPT)],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / ".team" / "sessions" / "30").exists())
        self.assertFalse((self.root / ".team" / "board.md").exists())

    def test_write_without_command_does_not_call_runner(self) -> None:
        tracker_mod = load_module(TRACKER, "issue_tracker_under_test")
        called: list[list[str]] = []

        def runner(args: list[str], stdin: str | None = None):
            called.append(args)
            return tracker_mod.GhResult(0, "", "")

        tracker = tracker_mod.GithubIssueTracker("rimoir/dam", runner)
        for call in (
            lambda: tracker.comment(30, "본문", commanded=False),
            lambda: tracker.add_label(30, "bug", commanded=False),
            lambda: tracker.close_issue(30, commanded=False),
            lambda: tracker.open_pull_request("제목", "본문", commanded=False),
            lambda: tracker.comment_on_pull(30, "본문", head="a" * 40, commanded=False),
        ):
            with self.assertRaises(tracker_mod.IssueTrackerError):
                call()
        self.assertEqual(called, [])

    def test_commanded_write_is_gh_and_nothing_else(self) -> None:
        tracker_mod = load_module(TRACKER, "issue_tracker_commanded")
        seen: list[tuple[list[str], str | None]] = []

        def runner(args: list[str], stdin: str | None = None):
            seen.append((args, stdin))
            return tracker_mod.GhResult(0, "", "")

        tracker = tracker_mod.GithubIssueTracker("rimoir/dam", runner)
        tracker.comment(30, "본문", commanded=True)
        self.assertEqual(len(seen), 1)
        args, stdin = seen[0]
        self.assertEqual(args[0], "gh")
        self.assertEqual(args[1:3], ["issue", "comment"])
        self.assertEqual(stdin, "본문")
        self.assertNotIn("dooray", " ".join(args))
        self.assertTrue(all(item != "curl" for item in args))

    def test_pull_comment_is_only_a_review_record(self) -> None:
        tracker_mod = load_module(TRACKER, "issue_tracker_pull_comment")
        seen: list[tuple[list[str], str | None]] = []

        def runner(args: list[str], stdin: str | None = None):
            seen.append((args, stdin))
            return tracker_mod.GhResult(0, "", "")

        head = "c" * 40
        body = (
            "세션 id: verify-session-82\n"
            f"헤드 SHA: {head}\n"
            "확인 방법: python3 scripts/session_context_test.py\n"
            "증거 요약: 218건 통과\n"
        )
        tracker = tracker_mod.GithubIssueTracker("rimoir/dam", runner)
        with self.assertRaises(tracker_mod.IssueTrackerError):
            tracker.comment_on_pull(30, "세션 id가 없다\n", head=head, commanded=True)
        self.assertEqual(seen, [])
        tracker.comment_on_pull(30, body, head=head, commanded=True)
        self.assertEqual(len(seen), 1)
        args, stdin = seen[0]
        self.assertEqual(args[:3], ["gh", "pr", "comment"])
        self.assertEqual(stdin, body)
        seen.clear()
        with self.assertRaises(tracker_mod.IssueTrackerError):
            tracker.comment_on_pull(30, body, head="d" * 40, commanded=True)
        self.assertEqual(seen, [])

    def test_slug_drops_credentials(self) -> None:
        tracker_mod = load_module(TRACKER, "issue_tracker_slug")
        secret = "ghs_" + ("b" * 36)
        url = f"https://x-access-token:{secret}@github.com/rimoir/dam.git"
        slug = tracker_mod.github_slug(url)
        self.assertEqual(slug, "rimoir/dam")
        self.assertNotIn(secret, slug or "")
        self.assertEqual(tracker_mod.github_slug("git@github.com:rimoir/dam.git"), "rimoir/dam")
        self.assertIsNone(tracker_mod.github_slug("https://gitlab.com/rimoir/dam.git"))


def install_pr_gh(root: Path) -> Path:
    bindir = root / "prbin"
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "gh"
    script.write_text(
        """#!/usr/bin/env python3
import os
import sys

log_path = os.environ.get("GH_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")
data = sys.stdin.read()
stdin_path = os.environ.get("GH_STDIN")
if stdin_path:
    with open(stdin_path, "w", encoding="utf-8") as handle:
        handle.write(data)
failed = os.environ.get("GH_FAIL")
if failed:
    sys.stderr.write(failed)
    if not failed.endswith("\\n"):
        sys.stderr.write("\\n")
    sys.exit(1)
args = sys.argv[1:]
if len(args) >= 2 and args[0] == "pr" and args[1] == "create":
    sys.stdout.write("https://github.com/rimoir/dam/pull/99\\n")
    sys.exit(0)
sys.stderr.write("거절된 gh 호출\\n")
sys.exit(3)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def pull(root: Path, *args: str, gh_fail: str | None = None) -> subprocess.CompletedProcess[str]:
    bindir = install_pr_gh(root)
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    env["GH_LOG"] = str(root / "gh.log")
    env["GH_STDIN"] = str(root / "gh-stdin.txt")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("GH_FAIL", None)
    if gh_fail is not None:
        env["GH_FAIL"] = gh_fail
    return subprocess.run(
        ["python3", str(SCRIPT), "pull", *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


def install_fake_git(root: Path) -> Path:
    bindir = root / "gitbin"
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "git"
    script.write_text(
        """#!/usr/bin/env python3
import os
import sys

if "push" in sys.argv[1:]:
    log_path = os.environ.get("GIT_LOG")
    if log_path:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(" ".join(sys.argv[1:]) + "\\n")
    if os.environ.get("GIT_PUSH_FAIL"):
        sys.stderr.write("push failed\\n")
        sys.exit(1)
    sys.exit(0)
real = os.environ.get("GIT_REAL")
if not real:
    sys.stderr.write("git가 없다\\n")
    sys.exit(127)
os.execv(real, [real, *sys.argv[1:]])
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def worker_push(
    root: Path,
    *args: str,
    gh_fail: str | None = None,
    branch: str = "worker/84",
    session: str | None = None,
    clear_session: bool = False,
) -> subprocess.CompletedProcess[str]:
    gh_bin = install_pr_gh(root)
    git_bin = install_fake_git(root)
    bindir = root / "shipbin"
    bindir.mkdir(parents=True, exist_ok=True)
    for name, source in (("gh", gh_bin / "gh"), ("git", git_bin / "git")):
        dest = bindir / name
        if dest.exists():
            dest.unlink()
        dest.symlink_to(source)
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    env["GH_LOG"] = str(root / "gh.log")
    env["GH_STDIN"] = str(root / "gh-stdin.txt")
    env["GIT_LOG"] = str(root / "git.log")
    env["GIT_REAL"] = shutil.which("git") or ""
    env["GITHUB_HEAD_REF"] = branch
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("GH_FAIL", None)
    if clear_session or session is not None:
        env.pop("DAM_SESSION_ID", None)
    if session is not None:
        env["DAM_SESSION_ID"] = session
    if gh_fail is not None:
        env["GH_FAIL"] = gh_fail
    return subprocess.run(
        ["python3", str(SCRIPT), "worker-push", *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


class WorkerPushTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        folder = self.root / ".team" / "sessions" / "84"
        folder.mkdir(parents=True)
        self.log = folder / "log.md"
        self.log.write_text(
            "# 로그 84\n\n2026-11-26T00:00:00Z Codex go 계획 승인\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run(self, *args: str, gh_fail: str | None = None, branch: str = "worker/84"):
        return worker_push(
            self.root,
            "84",
            "--tool",
            "Codex",
            "--title",
            "제목",
            *args,
            gh_fail=gh_fail,
            branch=branch,
            session="worker-session-84",
        )

    def test_without_approval_does_not_push(self) -> None:
        self.log.write_text("# 로그 84\n\n2026-11-26T00:00:00Z Codex 시작 노트\n", encoding="utf-8")
        before = self.log.read_bytes()
        result = self._run()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("승인 기록 줄이 없다", result.stderr)
        self.assertFalse((self.root / "git.log").exists())
        self.assertFalse((self.root / "gh.log").exists())
        self.assertEqual(self.log.read_bytes(), before)

    def test_other_branch_is_refused(self) -> None:
        before = self.log.read_bytes()
        result = self._run(branch="worker/85")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("현재 브랜치가 작업 브랜치가 아니다", result.stderr)
        self.assertFalse((self.root / "git.log").exists())
        self.assertEqual(self.log.read_bytes(), before)

    def test_main_target_is_refused(self) -> None:
        before = self.log.read_bytes()
        result = self._run("--target", "main")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("대상이 main이다", result.stderr)
        self.assertFalse((self.root / "git.log").exists())
        self.assertEqual(self.log.read_bytes(), before)

    def test_force_is_refused(self) -> None:
        before = self.log.read_bytes()
        result = self._run("--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("force push는 거부한다", result.stderr)
        self.assertFalse((self.root / "git.log").exists())
        self.assertEqual(self.log.read_bytes(), before)

    def _git_text(self) -> str:
        path = self.root / "git.log"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def _assert_git_has_only_current_branch(self, text: str, branch: str) -> None:
        for token in text.split():
            self.assertNotIn("+", token)
            self.assertNotIn("--force", token)
            self.assertNotEqual(token, "-f")
            self.assertNotIn("--force-with-lease", token)
            self.assertNotIn("--mirror", token)
            self.assertNotIn("--delete", token)
        if "push" not in text:
            return
        spec = f"refs/heads/{branch}:refs/heads/{branch}"
        self.assertIn(spec, text)
        for token in text.split():
            if ":" in token or token.startswith("+") or token.startswith("refs/"):
                self.assertEqual(token, spec)

    def test_caller_refspec_is_not_passed_to_git(self) -> None:
        branch = "cursor/84"
        targets = (
            "+cursor/84",
            "+refs/heads/cursor/84",
            "other/84",
            "refs/heads/main",
            "HEAD:main",
            "cursor/84:main",
            ":cursor/84",
        )
        for target in targets:
            with self.subTest(target=target):
                if (self.root / "git.log").exists():
                    (self.root / "git.log").unlink()
                result = self._run("--target", target, branch=branch)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                text = self._git_text()
                self.assertNotIn(target, text)
                self._assert_git_has_only_current_branch(text, branch)
                self.assertNotIn("push", text)
        for extra in (["--force-with-lease"], ["-f"], ["--mirror"], ["--delete"]):
            with self.subTest(extra=extra):
                if (self.root / "git.log").exists():
                    (self.root / "git.log").unlink()
                result = self._run(*extra, branch=branch)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("push", self._git_text())

    def test_failed_pr_open_leaves_log_bytes(self) -> None:
        before = self.log.read_bytes()
        result = self._run(gh_fail="pr create failed")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.log.read_bytes(), before)
        git_log = (self.root / "git.log").read_text(encoding="utf-8")
        self.assertIn("push", git_log)
        self.assertNotIn("--force", git_log)
        self.assertNotIn(" -f", " " + git_log)

    def test_approved_work_branch_pushes_and_logs_pr(self) -> None:
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        git_log = (self.root / "git.log").read_text(encoding="utf-8")
        self.assertIn("refs/heads/worker/84:refs/heads/worker/84", git_log)
        self.assertNotIn("+", git_log)
        self.assertNotIn("--force", git_log)
        body = (self.root / "gh-stdin.txt").read_text(encoding="utf-8")
        self.assertEqual(
            body,
            "https://github.com/rimoir/dam/issues/84\n세션 id: worker-session-84\n",
        )
        log_lines = [
            line
            for line in self.log.read_text(encoding="utf-8").splitlines()
            if "pull/99" in line
        ]
        self.assertEqual(len(log_lines), 1)
        self.assertRegex(
            log_lines[0],
            r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ Codex push https://github.com/rimoir/dam/pull/99$",
        )


class WorkerSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        folder = self.root / ".team" / "sessions" / "84"
        folder.mkdir(parents=True)
        self.log = folder / "log.md"
        self.log.write_text(
            "# 로그 84\n\n2026-11-26T00:00:00Z Codex go 계획 승인\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_missing_session_id_refuses_before_the_pr(self) -> None:
        before = self.log.read_bytes()
        result = worker_push(
            self.root,
            "84",
            "--tool",
            "Codex",
            "--title",
            "제목",
            clear_session=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("세션 id", result.stderr)
        self.assertEqual(self.log.read_bytes(), before)
        gh_log = self.root / "gh.log"
        if gh_log.exists():
            self.assertNotIn("pr create", gh_log.read_text(encoding="utf-8"))

    def test_bad_session_id_refuses_before_the_pr(self) -> None:
        before = self.log.read_bytes()
        result = worker_push(
            self.root,
            "84",
            "--tool",
            "Codex",
            "--title",
            "제목",
            session="bad id",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("세션 id", result.stderr)
        self.assertEqual(self.log.read_bytes(), before)

    def test_pull_body_stays_the_issue_link(self) -> None:
        folder = self.root / ".team" / "sessions" / "31"
        folder.mkdir(parents=True)
        (folder / "log.md").write_text("# 로그 31\n\n", encoding="utf-8")
        result = pull(self.root, "31", "--title", "제목", "--tool", "Codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        body = (self.root / "gh-stdin.txt").read_text(encoding="utf-8")
        self.assertEqual(body, "https://github.com/rimoir/dam/issues/31\n")
        self.assertNotIn("세션 id:", body)


MERGE_HEAD = "c" * 40
OTHER_HEAD = "d" * 40
AUTHOR_SESSION = "author-session-85"
VERIFIER_SESSION = "verify-session-85"


def review_comment(session: str | None, head: str, evidence: str | None = "218건 통과") -> str:
    lines: list[str] = []
    if session is not None:
        lines.append(f"세션 id: {session}")
    lines.append(f"헤드 SHA: {head}")
    lines.append("확인 방법: python3 scripts/session_context_test.py")
    if evidence is not None:
        lines.append(f"증거 요약: {evidence}")
    return "\n".join(lines) + "\n"


def check_rows(state: str = "SUCCESS", omit: str | None = None) -> list[dict[str, str]]:
    rows = []
    for name in ("python test", "rulesync regen", "gitleaks"):
        if name == omit:
            continue
        bucket = {"SUCCESS": "pass", "FAILURE": "fail", "PENDING": "pending"}[state]
        rows.append({"name": name, "state": state, "bucket": bucket})
    return rows


def merge_fixture(
    root: Path,
    *,
    head: str = MERGE_HEAD,
    age_seconds: int = 120,
    mergeable: str = "MERGEABLE",
    author: str | None = AUTHOR_SESSION,
    comments: list[str] | None = None,
    checks: list[dict[str, str]] | None = None,
    body_text: str | None = None,
) -> None:
    created = (datetime.now(timezone.utc) - timedelta(seconds=age_seconds)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    if body_text is not None:
        body = body_text
    else:
        body = "https://github.com/rimoir/dam/issues/85\n"
        if author is not None:
            body += f"세션 id: {author}\n"
    payload = {
        "headRefOid": head,
        "createdAt": created,
        "mergeable": mergeable,
        "body": body,
        "comments": [{"body": item} for item in (comments or [])],
    }
    (root / "pr.json").write_text(json.dumps(payload), encoding="utf-8")
    (root / "checks.json").write_text(
        json.dumps(checks if checks is not None else check_rows()),
        encoding="utf-8",
    )


def install_merge_gh(root: Path) -> Path:
    bindir = root / "mergebin"
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "gh"
    script.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys

log_path = os.environ.get("GH_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if "view" in args and "pr" in args:
    data = json.loads(open(os.environ["GH_PR_JSON"], encoding="utf-8").read())
    if "--json" in args:
        fields = args[args.index("--json") + 1].split(",")
        data = {key: data[key] for key in fields if key in data}
    sys.stdout.write(json.dumps(data))
    sys.exit(0)
if "checks" in args:
    sys.stdout.write(open(os.environ["GH_CHECKS_JSON"], encoding="utf-8").read())
    sys.exit(0)
if "merge" in args:
    if os.environ.get("GH_FAIL"):
        sys.stderr.write(os.environ["GH_FAIL"] + "\\n")
        sys.exit(1)
    sys.exit(0)
if len(args) >= 3 and args[0] == "issue" and args[1] == "view":
    if os.environ.get("GH_ISSUE_FAIL"):
        sys.stderr.write("issue view failed\\n")
        sys.exit(1)
    state = os.environ.get("GH_ISSUE_STATE", "CLOSED")
    if state not in ("OPEN", "CLOSED"):
        state = "CLOSED"
    closed_by = [] if state == "OPEN" else [{"number": 99, "state": "MERGED"}]
    sys.stdout.write(
        json.dumps({"state": state, "closedByPullRequestsReferences": closed_by})
    )
    sys.exit(0)
if len(args) >= 2 and args[0] == "pr" and args[1] == "list":
    sys.stdout.write(
        '[{"number":99,"state":"MERGED","body":"Closes #85","closingIssuesReferences":[{"number":85}]}]'
    )
    sys.exit(0)
sys.stderr.write("거절된 gh 호출\\n")
sys.exit(3)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def worker_merge(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    bindir = install_merge_gh(root)
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    env["GH_LOG"] = str(root / "gh.log")
    env["GH_PR_JSON"] = str(root / "pr.json")
    env["GH_CHECKS_JSON"] = str(root / "checks.json")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        ["python3", str(SCRIPT), "worker-merge", *args],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


class WorkerMergeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run(self, **kwargs: object) -> subprocess.CompletedProcess[str]:
        merge_fixture(self.root, **kwargs)  # type: ignore[arg-type]
        return worker_merge(self.root, "99")

    def _gh(self) -> str:
        path = self.root / "gh.log"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def test_failed_check_does_not_merge(self) -> None:
        result = self._run(
            checks=check_rows("FAILURE"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검사가 실패했다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_pending_check_does_not_merge(self) -> None:
        result = self._run(
            checks=check_rows("PENDING"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검사가 진행 중이다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_missing_check_does_not_merge(self) -> None:
        result = self._run(
            checks=check_rows(omit="gitleaks"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검사가 하나 빠졌다", result.stderr)
        self.assertIn("gitleaks", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_missing_review_does_not_merge(self) -> None:
        result = self._run(comments=[])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검증 기록이 없다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_other_head_does_not_merge(self) -> None:
        result = self._run(comments=[review_comment(VERIFIER_SESSION, OTHER_HEAD)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검증한 헤드가 PR 헤드와 다르다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_comment_without_session_does_not_merge(self) -> None:
        result = self._run(comments=[review_comment(None, MERGE_HEAD)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("세션 id가 없다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_same_session_does_not_merge(self) -> None:
        result = self._run(comments=[review_comment(AUTHOR_SESSION, MERGE_HEAD)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("만든 세션과 같다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_malformed_author_session_does_not_merge(self) -> None:
        issue = "https://github.com/rimoir/dam/issues/85\n"
        bodies = (
            issue + "세션 id:\n",
            issue + "세션 id: bad id!\n",
            issue + "세션 id: author-session-85\n세션 id: verify-session-85\n",
        )
        comment = review_comment(VERIFIER_SESSION, MERGE_HEAD)
        for body in bodies:
            with self.subTest(body=body):
                result = self._run(body_text=body, comments=[comment])
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("만든 세션 id가 없다", result.stderr)
                self.assertNotIn("pr merge", self._gh())

    def _board(self, text: str) -> None:
        folder = self.root / ".team"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "board.md").write_text(text, encoding="utf-8")

    def _board_text(self) -> str:
        return (self.root / ".team" / "board.md").read_text(encoding="utf-8")

    def test_head_change_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[review_comment(VERIFIER_SESSION, OTHER_HEAD)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검증한 헤드가 PR 헤드와 다르다", result.stderr)
        self.assertNotIn("pr merge", self._gh())
        text = self._board_text()
        self.assertIn("막힘 검증한 헤드가 PR 헤드와 다르다", text)
        self.assertNotIn("막힘 없음", text)

    def test_failed_check_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            checks=check_rows("FAILURE"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검사가 실패했다", result.stderr)
        self.assertNotIn("pr merge", self._gh())
        self.assertIn("막힘 검사가 실패했다: python test", self._board_text())

    def test_conflict_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            mergeable="CONFLICTING",
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("충돌", result.stderr)
        self.assertNotIn("pr merge", self._gh())
        self.assertIn("막힘 충돌이 있어 머지할 수 없다", self._board_text())

    def _assert_refusal_is_the_block(self, result: subprocess.CompletedProcess[str]) -> None:
        reason = result.stderr.strip()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(",", reason)
        self.assertNotIn("pr merge", self._gh())
        text = self._board_text()
        self.assertIn(f"막힘 {reason}", text)
        self.assertNotIn("막힘 없음", text)

    def test_pending_check_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            checks=check_rows("PENDING"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertIn("검사가 진행 중이다: python test", result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_missing_check_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            checks=check_rows(omit="gitleaks"),
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertIn("검사가 하나 빠졌다: gitleaks", result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_young_pr_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            age_seconds=10,
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertIn("PR을 연 지 1분이 지나지 않았다", result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_missing_review_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[])
        self.assertIn("검증 기록이 없다", result.stderr)
        self.assertNotIn(AUTHOR_SESSION, result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_same_session_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[review_comment(AUTHOR_SESSION, MERGE_HEAD)])
        self.assertIn("검증 세션이 만든 세션과 같다", result.stderr)
        self.assertNotIn(AUTHOR_SESSION, result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_missing_author_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(
            author=None,
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertIn("만든 세션 id가 없다", result.stderr)
        self.assertNotIn(VERIFIER_SESSION, result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_comment_missing_session_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[review_comment(None, MERGE_HEAD)])
        self.assertEqual(result.stderr.strip(), "검증 코멘트에 세션 id가 없다")
        self.assertNotIn(AUTHOR_SESSION, result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_non_record_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD, evidence=None)])
        self.assertEqual(result.stderr.strip(), "판정이 검토 기록이 아니다")
        self.assertNotIn(VERIFIER_SESSION, result.stderr)
        self._assert_refusal_is_the_block(result)

    def test_bad_head_blocks_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(head="zz", comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)])
        self.assertEqual(result.stderr.strip(), "PR 헤드가 아니다")
        self._assert_refusal_is_the_block(result)

    def test_merged_board_matches_closed_issue(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        result = self._run(comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pr merge", self._gh())
        text = self._board_text()
        self.assertIn("상태 완료", text)
        self.assertIn("GitHub 닫힘", text)
        self.assertNotIn("상태 시작", text)
        self.assertNotIn("GitHub 검토 중", text)

    def test_refresh_failure_then_rerun_aligns_without_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        os.environ["GH_ISSUE_FAIL"] = "1"
        try:
            failed = self._run(comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)])
        finally:
            os.environ.pop("GH_ISSUE_FAIL", None)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(MERGE_HEAD, failed.stderr)
        self.assertIn("현황판 갱신이 실패했다", failed.stderr)
        self.assertIn("다시 실행하라", failed.stderr)
        self.assertIn("pr merge", self._gh())
        midway = self._board_text()
        self.assertNotIn("GitHub 닫힘", midway)
        self.assertNotIn("막힘 충돌", midway)
        payload = json.loads((self.root / "pr.json").read_text(encoding="utf-8"))
        payload["state"] = "MERGED"
        payload["mergeable"] = "UNKNOWN"
        (self.root / "pr.json").write_text(json.dumps(payload), encoding="utf-8")
        (self.root / "gh.log").write_text("", encoding="utf-8")
        again = worker_merge(self.root, "99")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("pr merge", self._gh())
        text = self._board_text()
        self.assertIn("상태 완료", text)
        self.assertIn("막힘 없음", text)
        self.assertIn("GitHub 닫힘", text)
        self.assertNotIn("막힘 충돌", text)

    def test_already_merged_unknown_does_not_write_conflict(self) -> None:
        self._board("- 85: 상태 완료, 담당 dev, 막힘 없음\n")
        merge_fixture(
            self.root,
            mergeable="UNKNOWN",
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        payload = json.loads((self.root / "pr.json").read_text(encoding="utf-8"))
        payload["state"] = "MERGED"
        (self.root / "pr.json").write_text(json.dumps(payload), encoding="utf-8")
        result = worker_merge(self.root, "99")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("pr merge", self._gh())
        text = self._board_text()
        self.assertIn("상태 완료", text)
        self.assertIn("막힘 없음", text)
        self.assertIn("GitHub 닫힘", text)
        self.assertNotIn("충돌", text)

    def test_merged_open_issue_is_not_done(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        merge_fixture(
            self.root,
            mergeable="UNKNOWN",
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        payload = json.loads((self.root / "pr.json").read_text(encoding="utf-8"))
        payload["state"] = "MERGED"
        (self.root / "pr.json").write_text(json.dumps(payload), encoding="utf-8")
        os.environ["GH_ISSUE_STATE"] = "OPEN"
        try:
            result = worker_merge(self.root, "99")
        finally:
            os.environ.pop("GH_ISSUE_STATE", None)
        self.assertNotIn("pr merge", self._gh())
        text = self._board_text()
        self.assertNotIn("상태 완료", text)
        self.assertIn("상태 시작", text)
        self.assertIn("막힘 PR은 머지됐지만 이슈가 열려 있다", text)
        self.assertIn("이슈가 열려 있다", result.stderr)

    def test_closed_unmerged_does_not_merge(self) -> None:
        self._board("- 85: 상태 시작, 담당 dev, 막힘 없음\n")
        merge_fixture(
            self.root,
            mergeable="MERGEABLE",
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        payload = json.loads((self.root / "pr.json").read_text(encoding="utf-8"))
        payload["state"] = "CLOSED"
        (self.root / "pr.json").write_text(json.dumps(payload), encoding="utf-8")
        result = worker_merge(self.root, "99")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("pr merge", self._gh())
        self.assertIn("PR이 머지되지 않고 닫혀 있다", result.stderr)
        text = self._board_text()
        self.assertNotIn("상태 완료", text)
        self.assertIn("상태 시작", text)
        self.assertIn("막힘 PR이 머지되지 않고 닫혀 있다", text)

    def test_missing_author_session_does_not_merge(self) -> None:
        result = self._run(
            author=None,
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("만든 세션 id가 없다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_young_pr_does_not_merge(self) -> None:
        result = self._run(
            age_seconds=10,
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("1분이 지나지 않았다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_conflict_does_not_merge(self) -> None:
        result = self._run(
            mergeable="CONFLICTING",
            comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("충돌", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_non_record_comment_does_not_merge(self) -> None:
        result = self._run(comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD, evidence=None)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("검토 기록이 아니다", result.stderr)
        self.assertNotIn("pr merge", self._gh())

    def test_ready_pr_merges_squash_with_head_sha(self) -> None:
        result = self._run(comments=[review_comment(VERIFIER_SESSION, MERGE_HEAD)])
        self.assertEqual(result.returncode, 0, result.stderr)
        gh_log = self._gh()
        self.assertIn("pr merge", gh_log)
        self.assertIn("--squash", gh_log)
        self.assertIn("--match-head-commit", gh_log)
        self.assertIn(MERGE_HEAD, gh_log)
        self.assertNotIn("issue edit", gh_log)
        self.assertNotIn("close", gh_log)
        self.assertNotIn("--add-label", gh_log)


class PullLogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        folder = self.root / ".team" / "sessions" / "31"
        folder.mkdir(parents=True)
        self.log = folder / "log.md"
        self.log.write_text("# 로그 31\n\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_pull_body_has_issue_link_and_log_has_url(self) -> None:
        result = pull(self.root, "31", "--title", "제목", "--tool", "Codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        body = (self.root / "gh-stdin.txt").read_text(encoding="utf-8")
        self.assertIn("https://github.com/rimoir/dam/issues/31", body)
        self.assertNotIn("pull/99", body)
        log_lines = [
            line
            for line in self.log.read_text(encoding="utf-8").splitlines()
            if line.startswith("20")
        ]
        self.assertEqual(len(log_lines), 1)
        self.assertRegex(
            log_lines[0],
            r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ Codex push https://github.com/rimoir/dam/pull/99$",
        )
        gh_log = (self.root / "gh.log").read_text(encoding="utf-8")
        self.assertIn("pr create", gh_log)
        self.assertNotIn("issue comment", gh_log)
        self.assertNotIn("api ", gh_log)

    def test_second_pull_appends_a_line(self) -> None:
        first = pull(self.root, "31", "--title", "제목", "--tool", "Claude Code")
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.log.read_text(encoding="utf-8")
        second = pull(self.root, "31", "--title", "제목", "--tool", "Claude Code")
        self.assertEqual(second.returncode, 0, second.stderr)
        after = self.log.read_text(encoding="utf-8")
        self.assertTrue(after.startswith(before))
        added = [line for line in after[len(before) :].splitlines() if line]
        self.assertEqual(len(added), 1)
        self.assertIn("Claude Code push https://github.com/rimoir/dam/pull/99", added[0])

    def test_failed_open_does_not_change_log(self) -> None:
        before = self.log.read_bytes()
        result = pull(self.root, "31", "--title", "제목", "--tool", "Codex", gh_fail="pr create failed")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("쓰지 못했다", result.stderr)
        self.assertEqual(self.log.read_bytes(), before)
        self.assertNotIn("ghp_", result.stderr)

    def test_missing_log_does_not_call_gh(self) -> None:
        self.log.unlink()
        result = pull(self.root, "31", "--title", "제목", "--tool", "Codex")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "gh.log").exists())
        self.assertFalse(self.log.exists())

    def test_date_id_and_bad_tool_do_not_call_gh(self) -> None:
        date = pull(self.root, "2026-11-26-memo", "--title", "제목", "--tool", "Codex")
        self.assertNotEqual(date.returncode, 0)
        bad = pull(self.root, "31", "--title", "제목", "--tool", "Cursor")
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse((self.root / "gh.log").exists())

    def test_new_does_not_open_a_pull(self) -> None:
        created = run(self.root, "new", "32")
        self.assertEqual(created.returncode, 0, created.stderr)
        viewed = (self.root / "gh.log").read_text(encoding="utf-8")
        self.assertNotIn("pr create", viewed)


def install_board_gh(root: Path) -> Path:
    bindir = root / "boardbin"
    bindir.mkdir(parents=True, exist_ok=True)
    script = bindir / "gh"
    script.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys

log_path = os.environ.get("GH_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("GH_FAIL"):
    sys.stderr.write(os.environ["GH_FAIL"])
    if not os.environ["GH_FAIL"].endswith("\\n"):
        sys.stderr.write("\\n")
    sys.exit(1)
spec = json.load(open(os.environ["GH_SPEC"], encoding="utf-8"))
args = sys.argv[1:]
if len(args) >= 3 and args[0] == "issue" and args[1] == "view":
    item = spec["issues"].get(args[2])
    if item is None:
        sys.stderr.write("issue missing\\n")
        sys.exit(1)
    json.dump(item, sys.stdout)
    sys.exit(0)
if len(args) >= 2 and args[0] == "pr" and args[1] == "list":
    json.dump(spec.get("prs", []), sys.stdout)
    sys.exit(0)
if len(args) >= 3 and args[0] == "pr" and args[1] == "checks":
    if args[2] in spec.get("nochecks", []):
        sys.stderr.write("no checks reported on the 'topic' branch\\n")
        sys.exit(1)
    json.dump(spec.get("checks", {}).get(args[2], []), sys.stdout)
    sys.exit(0)
sys.stderr.write("거절된 gh 호출\\n")
sys.exit(3)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bindir


def board_cmd(root: Path, spec: dict | None = None, gh_fail: str | None = None) -> subprocess.CompletedProcess[str]:
    bindir = install_board_gh(root)
    if spec is not None:
        (root / "gh-spec.json").write_text(json.dumps(spec), encoding="utf-8")
    env = os.environ.copy()
    env["TEAM_ROOT"] = str(root)
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    env["GH_LOG"] = str(root / "gh.log")
    env["GH_SPEC"] = str(root / "gh-spec.json")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("GH_FAIL", None)
    if gh_fail is not None:
        env["GH_FAIL"] = gh_fail
    return subprocess.run(
        ["python3", str(SCRIPT), "board"],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )


class BoardRefreshTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        team = self.root / ".team"
        team.mkdir()
        self.board = team / "board.md"
        self.board.write_text(
            "# 작업 현황\n\n"
            "- 31: 상태 시작, 담당 dev, 막힘 없음\n"
            "- 30: 상태 시작, 담당 dev, 막힘 없음\n"
            "- 2026-11-26-memo: 상태 시작, 담당 dev, 막힘 없음\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_refresh_shows_review_checks_done_and_closed(self) -> None:
        spec = {
            "issues": {"31": {"state": "OPEN"}, "30": {"state": "CLOSED"}},
            "prs": [
                {
                    "number": 7,
                    "state": "OPEN",
                    "body": "https://github.com/rimoir/dam/issues/31",
                    "closingIssuesReferences": [{"number": 31}],
                }
            ],
            "checks": {
                "7": [
                    {"name": "python test", "bucket": "pass"},
                    {"name": "gitleaks", "bucket": "pass"},
                ]
            },
        }
        result = board_cmd(self.root, spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("- 31: 상태 시작, 담당 dev, 막힘 없음, GitHub 검토 중, 검사 통과\n", text)
        self.assertIn("- 30: 상태 시작, 담당 dev, 막힘 없음, GitHub 닫힘\n", text)
        self.assertIn("- 2026-11-26-memo: 상태 시작, 담당 dev, 막힘 없음\n", text)
        self.assertNotIn("GitHub 검토 중, 검사 통과, GitHub", text)
        log = (self.root / "gh.log").read_text(encoding="utf-8")
        for banned in ("pr create", "issue comment", "issue close", "issue edit"):
            self.assertNotIn(banned, log)

    def test_failed_check_and_pending_and_merged(self) -> None:
        spec = {
            "issues": {
                "31": {"state": "OPEN"},
                "12": {"state": "OPEN"},
                "13": {"state": "OPEN"},
            },
            "prs": [
                {"number": 8, "state": "OPEN", "body": "", "closingIssuesReferences": [{"number": 31}]},
                {"number": 9, "state": "OPEN", "body": "Closes #12", "closingIssuesReferences": []},
                {"number": 10, "state": "MERGED", "body": "", "closingIssuesReferences": [{"number": 13}]},
            ],
            "checks": {
                "8": [{"name": "python test", "bucket": "fail"}],
                "9": [{"name": "python test", "bucket": "pending"}],
            },
        }
        self.board.write_text(
            "- 31: 상태 시작, 담당 dev, 막힘 없음\n"
            "- 12: 상태 시작, 담당 dev, 막힘 스펙\n"
            "- 13: 상태 시작, 담당 dev, 막힘 없음\n",
            encoding="utf-8",
        )
        result = board_cmd(self.root, spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("막힘 없음, GitHub 검토 중, 검사 실패", text)
        self.assertIn("막힘 스펙, GitHub 검토 중, 검사 아직 안 돎", text)
        self.assertIn("- 13: 상태 시작, 담당 dev, 막힘 없음, GitHub 완료\n", text)

    def test_refresh_keeps_the_last_log_field(self) -> None:
        session = load_module(SCRIPT, "team_session_last_log")
        view = session.WorkView(issue_closed=False, pull_state="open", checks="pass")

        class Fake:
            def read_status(self, number: int):
                return view

        self.board.write_text(
            "- 31: 상태 진행, 담당 worker, 막힘 없음, 마지막 로그 2026-11-26T01:02:03Z\n",
            encoding="utf-8",
        )
        session.refresh_board(self.root, Fake())
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("마지막 로그 2026-11-26T01:02:03Z", text)
        self.assertIn("GitHub 검토 중, 검사 통과", text)
        self.assertTrue(text.strip().endswith("검사 통과"))

    def test_fake_tracker_matches_board_text(self) -> None:
        session = load_module(SCRIPT, "team_session_board")
        view = session.WorkView(issue_closed=False, pull_state="open", checks="pass")

        class Fake:
            def read_status(self, number: int):
                self.number = number
                return view

        only = self.root / "fake"
        team = only / ".team"
        team.mkdir(parents=True)
        board = team / "board.md"
        board.write_text("- 31: 상태 시작, 담당 dev, 막힘 없음\n", encoding="utf-8")
        session.refresh_board(only, Fake())
        via_fake = board.read_text(encoding="utf-8")
        self.board.write_text("- 31: 상태 시작, 담당 dev, 막힘 없음\n", encoding="utf-8")
        spec = {
            "issues": {"31": {"state": "OPEN"}},
            "prs": [{"number": 7, "state": "OPEN", "body": "", "closingIssuesReferences": [{"number": 31}]}],
            "checks": {"7": [{"name": "python test", "bucket": "pass"}]},
        }
        result = board_cmd(self.root, spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(via_fake, self.board.read_text(encoding="utf-8"))

    def test_refresh_failure_keeps_the_board(self) -> None:
        before = self.board.read_bytes()
        result = board_cmd(self.root, {"issues": {}, "prs": [], "checks": {}}, gh_fail="gh auth login")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("읽지 못했다", result.stderr)
        self.assertEqual(self.board.read_bytes(), before)

    def test_second_refresh_replaces_the_github_clause(self) -> None:
        spec = {
            "issues": {"31": {"state": "OPEN"}, "30": {"state": "OPEN"}},
            "prs": [{"number": 7, "state": "OPEN", "body": "", "closingIssuesReferences": [{"number": 31}]}],
            "checks": {"7": [{"name": "python test", "bucket": "pass"}]},
        }
        first = board_cmd(self.root, spec)
        self.assertEqual(first.returncode, 0, first.stderr)
        spec["issues"]["31"] = {"state": "CLOSED"}
        (self.root / "gh-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        second = board_cmd(self.root, spec)
        self.assertEqual(second.returncode, 0, second.stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("- 31: 상태 시작, 담당 dev, 막힘 없음, GitHub 닫힘\n", text)
        self.assertEqual(text.count("GitHub"), 2)
        self.assertNotIn("검토 중", text)

    def test_closes_keyword_is_the_pull_and_epic_url_is_not(self) -> None:
        self.board.write_text(
            "- 32: 상태 시작, 담당 dev, 막힘 없음\n"
            "- 4: 상태 진행, 담당 팀, 막힘 없음\n",
            encoding="utf-8",
        )
        spec = {
            "issues": {
                "32": {"state": "OPEN", "closedByPullRequestsReferences": []},
                "4": {"state": "OPEN", "closedByPullRequestsReferences": []},
            },
            "prs": [
                {
                    "number": 48,
                    "state": "OPEN",
                    "body": "Closes #32\n\n에픽: https://github.com/rimoir/dam/issues/4\n",
                    "closingIssuesReferences": [],
                }
            ],
            "checks": {"48": [{"name": "python test", "bucket": "pass"}]},
        }
        result = board_cmd(self.root, spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("- 32: 상태 시작, 담당 dev, 막힘 없음, GitHub 검토 중, 검사 통과\n", text)
        self.assertIn("- 4: 상태 진행, 담당 팀, 막힘 없음, GitHub 열림\n", text)

    def test_no_checks_reported_is_not_run_yet(self) -> None:
        self.board.write_text(
            "- 31: 상태 시작, 담당 dev, 막힘 없음\n"
            "- 32: 상태 계획, 담당 사람, 막힘 스펙\n",
            encoding="utf-8",
        )
        spec = {
            "issues": {
                "31": {"state": "OPEN", "closedByPullRequestsReferences": []},
                "32": {"state": "OPEN", "closedByPullRequestsReferences": []},
            },
            "prs": [
                {"number": 8, "state": "OPEN", "body": "Closes #31", "closingIssuesReferences": []},
                {"number": 9, "state": "OPEN", "body": "Closes #32", "closingIssuesReferences": []},
            ],
            "checks": {},
            "nochecks": ["8", "9"],
        }
        result = board_cmd(self.root, spec)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("GitHub 검토 중, 검사 아직 안 돎", text)
        self.assertEqual(text.count("아직 안 돎"), 2)

    def test_refresh_keeps_a_line_added_while_it_reads(self) -> None:
        self.board.write_text("- 31: 상태 시작, 담당 dev, 막힘 없음\n", encoding="utf-8")
        bindir = self.root / "slowbin"
        bindir.mkdir()
        script = bindir / "gh"
        script.write_text(
            """#!/usr/bin/env python3
import json, sys, time
args = sys.argv[1:]
if args[:2] == ["issue", "view"]:
    time.sleep(0.4)
    json.dump({"state": "OPEN", "closedByPullRequestsReferences": []}, sys.stdout)
    sys.exit(0)
if args[:2] == ["pr", "list"]:
    json.dump([], sys.stdout)
    sys.exit(0)
sys.stderr.write("거절된 gh 호출\\n")
sys.exit(3)
""",
            encoding="utf-8",
        )
        script.chmod(0o755)
        env = os.environ.copy()
        env["TEAM_ROOT"] = str(self.root)
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.Popen(
            ["python3", str(SCRIPT), "board"],
            cwd=self.root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        def add_line() -> None:
            import time

            time.sleep(0.15)
            with self.board.open("a+", encoding="utf-8") as handle:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                handle.seek(0)
                text = handle.read()
                if "- 99:" not in text:
                    if text and not text.endswith("\n"):
                        handle.write("\n")
                    handle.write("- 99: 상태 시작, 담당 qa, 막힘 없음\n")

        import threading

        worker = threading.Thread(target=add_line)
        worker.start()
        stderr = proc.communicate()[1]
        worker.join()
        self.assertEqual(proc.returncode, 0, stderr)
        text = self.board.read_text(encoding="utf-8")
        self.assertIn("GitHub 열림", text)
        self.assertIn("- 99: 상태 시작, 담당 qa, 막힘 없음", text)


class WorkerWriteDecisionTest(unittest.TestCase):
    def test_adr_0007_replaces_conflicting_lines(self) -> None:
        adr = (ROOT / "docs/adr/0007-worker-github-write-and-merge.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("squash 머지", adr)
        self.assertIn("처음부터 push, PR, 머지 도구", adr)
        self.assertIn("헤드 SHA", adr)
        self.assertIn("확인 방법", adr)
        self.assertIn("증거", adr)
        self.assertIn(
            "https://github.com/rimoir/dam/issues/4#issuecomment-7182074410", adr
        )
        self.assertIn(
            "https://github.com/rimoir/dam/issues/60#issuecomment-7183757371", adr
        )
        self.assertIn("같은 GitHub 계정", adr)
        self.assertIn("샌드박스", adr)
        self.assertIn("새 토큰은 만들지 않는다", adr)
        self.assertIn("docs/conventions.md", adr)
        self.assertIn("제품 워커", adr)
        self.assertIn("force push", adr)
        self.assertIn("이슈 라벨", adr)
        self.assertIn("직접 확인", adr)

        rule = (ROOT / ".rulesync/rules/dam.md").read_text(encoding="utf-8")
        self.assertNotIn("PR은 자동으로 열지 않는다", rule)
        self.assertNotIn("사람이 그 동작을 직접 명령했을 때만 그 어댑터를 통한다", rule)
        self.assertIn("ADR 0007", rule)
        self.assertIn("새 토큰은 만들지 않는다", rule)
        self.assertIn("python3 scripts/team-session.py pull", rule)

        adr5 = (ROOT / "docs/adr/0005-adapter-choice.md").read_text(encoding="utf-8")
        self.assertIn("일부 대체: 0007", adr5)
        self.assertIn("ADR 0007 조건 안의 워커", adr5)
        self.assertIn("그 결정이 허용한 코멘트와 PR 열기", adr5)
        self.assertIn("라벨 변경과 이슈 닫기는 사람이 직접 명령했을 때만", adr5)
        self.assertIn("작업 시작 명령은 그 함수를 부르지 않는다", adr5)

        adr3 = (ROOT / "docs/adr/0003-ci-and-merge.md").read_text(encoding="utf-8")
        self.assertIn("사람, 또는 ADR 0007 조건을 지킨 워커", adr3)
        self.assertIn("검토 기록은 승인, 또는", adr3)
        self.assertIn(
            "검증 코멘트는 헤드 SHA, 확인 방법, 증거가 있으면 검토 기록이다", adr3
        )
        self.assertNotIn("이 비공개 저장소", adr3)
        self.assertIn("이 저장소는 공개다", adr3)

        spec = (ROOT / "docs/spec.md").read_text(encoding="utf-8")
        self.assertNotIn("사람이 그 동작을 직접 명령했을 때만 호출한다", spec)
        self.assertIn("ADR 0007 조건 안의 워커", spec)
        self.assertIn("그 결정이 허용한 동작뿐", spec)
        self.assertIn("작업 시작 명령은 읽기만 한다", spec)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("PR은 사람이 명령할 때만 연다", readme)
        self.assertIn("ADR 0007", readme)
        self.assertIn("헤드 SHA", readme)
        self.assertIn("사람이 이미 로그인한", readme)

        conventions = (ROOT / "docs/conventions.md").read_text(encoding="utf-8")
        self.assertIn(
            "| Dev bot | how (tech spec, PRs) | code, `docs/`, `.team/`, PRs, sub-issues | merge, deploy, external posts |",
            conventions,
        )

        for name in ("AGENTS.md", "CLAUDE.md"):
            generated = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("PR은 자동으로 열지 않는다", generated)
            self.assertIn("ADR 0007", generated)

        gate = (ROOT / "scripts/issue_tracker.py").read_text(encoding="utf-8")
        self.assertIn(
            "GitHub 쓰기는 사람이 그 동작을 직접 명령했을 때만 한다", gate
        )


class ModeDeclarationTest(unittest.TestCase):
    MODE_LINE = "모드 이름: 조사, 작은 수정, 기능, 이어받기"

    def test_rule_declares_four_modes_and_one_question(self) -> None:
        rule = (ROOT / ".rulesync/rules/dam.md").read_text(encoding="utf-8")
        self.assertEqual(rule.count(self.MODE_LINE), 1)
        self.assertIn("모드와 이유 한 줄", rule)
        self.assertIn("세션당 질문은 한 번", rule)
        self.assertIn("코드를 덜 바꾸는 쪽", rule)
        for name in ("AGENTS.md", "CLAUDE.md"):
            generated = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(generated.count(self.MODE_LINE), 1)
        adr = (ROOT / "docs/adr/0008-mode-declaration.md").read_text(encoding="utf-8")
        for mode in ("조사", "작은 수정", "기능", "이어받기"):
            self.assertIn(mode, adr)
        self.assertIn("모드: ", adr)
        self.assertIn("추정", adr)
        examples = [line for line in adr.splitlines() if line.startswith("예시:")]
        self.assertEqual(len(examples), 4)
        for line in examples:
            self.assertIn("기본값", line)
            self.assertIn("질문 한 번", line)
        self.assertIn("한두 파일, 접근이 뻔함, 새 의존 없음", adr)
        self.assertIn("세 파일 이상", adr)
        self.assertIn("끝나면 원래 모드로", adr)
        self.assertIn("알아보고 고쳐 줘", adr)
        self.assertNotIn("기능은 그리되 코드는 넣지 말라", adr)


class SmallFixRuleTest(unittest.TestCase):
    def test_rule_says_one_line_plan_and_file_count(self) -> None:
        rule = (ROOT / ".rulesync/rules/dam.md").read_text(encoding="utf-8")
        self.assertIn("계획 한 줄", rule)
        self.assertIn("워커를 띄우지 않는다", rule)
        self.assertIn("모드: 작은 수정 (이유: 파일 1곳)", rule)
        self.assertIn("세 파일 이상이면 기능", rule)
        self.assertLessEqual(len(rule.splitlines()), 50)
        for name in ("AGENTS.md", "CLAUDE.md"):
            generated = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("계획 한 줄", generated)
            self.assertIn("워커를 띄우지 않는다", generated)
            self.assertIn("모드: 작은 수정 (이유: 파일 1곳)", generated)
            self.assertIn("세 파일 이상이면 기능", generated)
        adr = (ROOT / "docs/adr/0008-mode-declaration.md").read_text(encoding="utf-8")
        self.assertIn("모드: 작은 수정 (이유: 파일 1곳)", adr)


class MergeScopeDecisionTest(unittest.TestCase):
    def test_adr_records_three_decisions_without_touching_rules(self) -> None:
        path = ROOT / "docs" / "adr" / "0015-merge-approve-scope.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 상태", text)
        self.assertIn("제안", text)
        self.assertIn("받는 쪽 작업의 범위가 넓어지는 것도 함께 승인한 것", text)
        self.assertIn("합치기 제안은 넓어지는 범위를 명시해야 한다", text)
        self.assertIn("PM이 이유 코멘트와 함께 닫고", text)
        self.assertIn("다시 열면 되살아난다", text)
        self.assertIn("계획 단위만 바뀌는 재계획은 승인이 필요 없고 이유만 기록한다", text)
        self.assertIn("승인 전에는 아무것도 실행하지 않는다", text)
        self.assertIn("워커는 이슈를 닫거나 라벨을 바꾸지 않는다", text)
        self.assertIn("https://github.com/rimoir/dam/issues/115", text)
        self.assertNotIn("현황판", text)
        rule = (ROOT / ".rulesync/rules/dam.md").read_text(encoding="utf-8")
        self.assertIn("계획에 없는 단위나 범위 변경은 멈추고 사람에게 묻는다", rule)
        self.assertNotIn("0015-merge-approve-scope", rule)
        older = (ROOT / "docs/adr/0007-worker-github-write-and-merge.md").read_text(encoding="utf-8")
        self.assertIn("이슈 라벨을 바꾸거나 이슈를 직접 닫지 않는다", older)
        plan = (ROOT / "docs/adr/0002-subagent-driven-development.md").read_text(encoding="utf-8")
        self.assertIn("계획에 없는 단위를 더하거나 범위를 바꾸면 다시 멈추고 사람에게 묻는다", plan)


if __name__ == "__main__":
    unittest.main()
