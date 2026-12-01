# 전체 설계

랩 설계 초안: '도구를 갈아끼우는 멀티 에이전트 하네스: 오케스트레이터 설계와 동작 흐름' https://cursor.com/canvas/store-ed6c6a42-9907-4aa3-b747-9b4cc62728b5/823ad43d-e8f0-477e-bbc0-2ad3db2ad38d .

아래 M4 절은 랩 초안 'dam M4 스펙 초안: 파일 레이어 읽기 계약과 강제 장치' https://cursor.com/canvas/store-ed6c6a42-9907-4aa3-b747-9b4cc62728b5/117296ee-29d6-4c10-9a05-5bb81c8ebfcc 의 본문이다. 초안을 에픽으로 다시 쪼개지 않는다. HR P가 훅 도입을 승인했다.

## issue-tracker

이슈 번호로 `python3 scripts/team-session.py new <번호>`를 실행하면 issue-tracker 어댑터가 제목, 이슈 링크, 완료 기준 목록을 읽어 `.team/sessions/<번호>/task.md`의 목표와 완료 기준에 넣는다. 날짜형 작업ID는 이슈를 읽지 않는다. 이미 있는 노트는 덮어쓰지 않는다. 읽기에 실패하면 이유를 알리고 노트를 만들지 않는다.

기본 구현은 github다. 호출은 사람이 이미 로그인한 gh CLI의 읽기다. 선택 결과는 `.team/adapters.lock`의 `issue-tracker` 키이고, 파일이 없으면 github다. 그 파일에 토큰을 적지 않는다. 워커와 검증 세션이 쓰는 로그인 하나는 ADR 0014의 fine-grained 토큰이고, 데브와 워커는 스스로 새 토큰은 만들지 않는다. GitHub 명령은 `scripts/issue_tracker.py`에만 둔다. 쓰는 동작의 진입점도 그 파일이고, 사람이 그 동작을 직접 명령했을 때 호출한다. ADR 0007 조건 안의 워커가 호출하는 것은 그 결정이 허용한 동작뿐이다. 이 저장소의 작업 시작 명령은 읽기만 한다.

워커 결과의 push는 `python3 scripts/team-session.py worker-push <작업ID> --tool <도구> --title <제목>`이다. HR P 승인 기록 줄이 있고 현재 브랜치가 그 작업 브랜치일 때만 push한다. 대상은 현재 브랜치 이름과 같아야 하고, git에는 `refs/heads/<현재 브랜치>:refs/heads/<현재 브랜치>`만 넘긴다. main, 다른 이름, force는 거부한다. PR은 기존 `open_work_pr`를 호출한다. 사람이 치는 `pull`은 그대로다. 날 `git push`는 이 가드가 막지 못한다. 그건 https://github.com/rimoir/dam/issues/88 이다.

워커가 `open_work_pr`로 PR을 열 때 `DAM_SESSION_ID` 값을 본문 이슈 링크 다음 줄에 `세션 id: <값>`으로 넣는다. 값이 없거나 형식이 틀리면 PR을 열지 않고 log.md는 그대로다. 이 값은 워커가 스스로 적으므로 위조를 막지 못한다. 그 점은 `docs/adr/0007-worker-github-write-and-merge.md`에 있다. 사람이 치는 `pull` 본문은 이슈 링크만이다. 머지는 `python3 scripts/team-session.py worker-merge <PR번호>`다. 검사 세 개가 지금 head에서 success이고, 같은 head의 코멘트를 `judge_verify_comment`가 `검토 기록`으로 판정하고, 그 세션 id가 본문의 만든 세션 id와 다르고, PR을 연 지 1분이 지났고, 충돌이 없을 때만 squash로 머지하고 head sha를 고정한다. 본문의 `세션 id:` 줄이 없거나, 값이 비거나, 형식이 틀리거나, 줄이 둘이면 만든 세션 id가 없는 것으로 보고 머지하지 않는다. 하나라도 아니면 머지하지 않고 이유를 낸다. 검증한 헤드가 다르거나 검사가 실패하거나 충돌이면 본문 이슈의 현황판 막힘 칸에 그 이유를 남긴다. PR 상태는 한 곳에서 열린 것, 머지된 것, 그 외로 가른다. 상태가 없으면 열린 것으로 본다. 열린 PR만 머지 판정을 한다. 머지된 PR은 머지를 다시 부르지 않는다. 본문 이슈가 닫혀 있을 때만 현황판 상태를 완료로 두고 기존 `board` 갱신으로 GitHub 칸을 맞춘다. 이슈가 열려 있으면 완료로 바꾸지 않고 막힘에 PR은 머지됐지만 이슈가 열려 있다를 남긴다. 그 외에는 머지하지 않고 막힘에 PR이 머지되지 않고 닫혀 있다를 남긴다. 현황판 갱신이 실패하면 0이 아닌 종료로 머지된 사실과 실패를 내고 다시 실행하라고 한다. rebase는 하지 않는다. 이슈 라벨과 이슈 직접 닫기는 하지 않는다. GitHub 머지는 이 명령 밖에서 직접 부르지 않는다. 날 `gh pr merge`는 이 명령이 막지 못한다. 그것도 https://github.com/rimoir/dam/issues/88 이다.

결정은 `docs/adr/0004-m3-scope.md`와 `docs/adr/0005-adapter-choice.md`다. CI와 머지 규칙은 `docs/adr/0003-ci-and-merge.md`다. 워커의 쓰기와 머지는 `docs/adr/0007-worker-github-write-and-merge.md`다. 워커가 노트에서 쓸 수 있는 곳은 결과 칸뿐이고, 넘기는 글은 맡은 단위뿐인 결정은 `docs/adr/0009-worker-result-section.md`다. 워커는 원격에 쓰지 않고, push, PR, 병합은 데브가 한다. 워커에게 Bash와 MCP를 주지 않는다. `--restricted --strict-mcp-config`를 넣고 `--mcp-config`는 넣지 않는다. 읽기와 파일 쓰기는 Read, Edit, Write뿐이고, bare 허용으로 작업 폴더 밖을 열지 않는다. 결과 칸 밖의 변경은 실행 없이 거부한다. 공통 gitdir 설정이 바뀌면 문제다. 결정 줄이나 승인 줄이 바뀌면 이유에 경로와 그 줄을 적는다. 줄당 200자, 최대 8줄이고 제어 문자는 이스케이프한다. 그 밖 파일은 경로만 적는다. 수거는 세션 그룹이 비었을 때만 결과 한 줄을 읽는다. 수거가 `성공`이면 검사한 작업 폴더를 네트워크와 인증 정보가 없는 최소 루트에 담아 검증하고, 사람이 보는 상태는 `검증 통과` 또는 `검증 실패`다. 잠그지 못하거나 검사 뒤에 내용이 바뀌면 명령을 돌리지 않는다. 빠져나간 프로세스는 그 루트의 init과 함께 끝난다. `검증 통과`일 때만 사람이 노트 루트에서 그 결과 파일 하나만 `git -c core.hooksPath=/dev/null -c core.fsmonitor=false add`와 같은 옵션의 `git commit`으로 담는다. add의 clean filter는 그 저장소에 이미 있는 설정이다. 워커 폴더는 그룹을 끝낸 뒤에 `git worktree remove`로 지운다. 절차는 `docs/adr/0009-worker-result-section.md`다.

## 모드

모드는 조사, 작은 수정, 기능, 이어받기 넷이다. 첫 답은 모드와 이유 한 줄, 작업 이름, 다음 할 일 세 줄이다. 두 모드에 걸치면 세션당 질문은 한 번이고, 기본값은 코드를 덜 바꾸는 쪽이다. 기준과 예시 네 개, 상태 파일 첫 줄 형식은 `docs/adr/0008-mode-declaration.md`다. 모드 바꾸기는 `python3 scripts/team-session.py mode <이름>`이고, Claude `.claude/commands/mode.md`와 Codex `.agents/skills/mode/SKILL.md`의 본문은 같다. 조사 모드는 코드를 바꾸지 않는다. `python3 scripts/team-session.py code-clean`이 `.team/` 밖의 변경이 있으면 실패한다. 결론과 근거는 열린 작업의 result.md에만 남긴다.

## 세션 시작

`python3 scripts/team-session.py start-context`는 `.team/board.md`의 열린 줄과, 브랜치 이름이 이슈 번호로 끝날 때 그 작업 하나의 `state.md`만 낸다. 그 상태 파일 첫 줄이 `모드:`로 시작하면 그 줄도 출력에 남는다. 첫 줄이 없어도 오류는 아니다. 번호가 없거나 그 번호가 열린 줄이 아니면 작업 줄은 `작업: 없음 (열린 줄 N)`이다. 상태 `완료`와 `닫힘`, `버림`, 그리고 `합침(...)`은 열린 줄이 아니다. 도구를 바꿀 때는 `start-context --switch`로 그 로그의 마지막 5줄만 더하고, 로그 전체는 넣지 않는다. 시작 주입 4,000자 또는 상태 파일 2,000자를 넘으면 본문 대신 줄이라는 한 줄만 낸다. 이 값은 측정 전 임시 상한이다. `summary`는 state.md만 내는 호환 명령으로 남는다.

검증 역할의 시작은 `python3 scripts/team-session.py start-context --role 검증 --criteria <완료 기준> --base <SHA> --head <SHA> --checks <검사 명령>`이다. 이 출력은 완료 기준, BASE, HEAD, 검사 명령만 낸다. 현황판, state.md, log.md, task.md, result.md는 읽지 않는다. 작성 세션의 결정 메모는 이 출력에 들어가지 않는다. 역할 인자가 없으면 위 작성 세션 출력과 같다. 환경 변수로 역할을 넘기지 않는다. 훅 파일은 그대로다. 검증 세션은 `python3 scripts/team-session.py verify-session --criteria <완료 기준> --base <SHA> --head <SHA> --checks <검사 명령>`으로 훅이 없는 일회용 복사본 안에서 띄운다. 그 프로세스가 받은 첫 입력은 네 칸뿐이다. macOS에는 `unshare`가 없어 그 세션은 실패로 끝난다. 결정은 `docs/adr/0010-verification-session-input.md`다.

검증 결과 판정은 `python3 scripts/team-session.py verify-judge --head <SHA> --text <결과>`다. 결과 첫 줄은 `PASS`, `ISSUES`, `BLOCKED` 중 하나다. 이어서 `헤드 SHA:`, `확인 방법:`, `증거 요약:`이 한 줄씩 있어야 한다. 셋 중 하나라도 없거나 헤드가 기대한 SHA와 다르면 출력은 `실패`이고 통과로 치지 않는다. `PASS`만 종료 0이다. 읽기 전용 확인은 명령이 작업 폴더의 코드 파일을 직접 찍는다. `python3 scripts/team-session.py verify-readonly --begin --snapshot <작업 폴더 밖 파일>`이 시작 스냅샷을 쓰고, 표준 출력으로 그 파일의 sha256을 낸다. 다이제스트는 검증을 벌이는 호출자가 갖는다. 검증 세션 시작 입력에는 넣지 않는다. `--end --snapshot <같은 파일> --expect <다이제스트>`가 파일 다이제스트를 먼저 보고, 같으면 다시 찍어 비교한다. `--expect`가 없거나 형식이 틀리거나 파일 다이제스트가 다르면 `실패`다. 검증 세션이 그 다이제스트를 다시 계산하지 못하게, 호출자는 격리 밖에서 `verify-readonly --isolated --snapshot <작업 폴더 밖> --command <검증 명령>`으로 전후를 찍는다. 다이제스트는 그 프로세스 메모리에만 있고 격리 루트와 검증 세션 출력에는 없다. 격리 안에서 스냅샷 경로가 보이거나, 격리된 명령이 코드를 바꾸고 스냅샷을 다시 찍거나 덮어쓰면 `실패`다. 이 격리는 Linux `unshare`를 쓴다. macOS에는 `unshare`가 없어 그 확인은 `실패`다. 마운트와 권한 경계는 바꾸지 않는다. 추적된 파일, 추적되지 않은 파일, `.gitignore`된 파일을 포함한다. `.git`과 `.team/`은 빼다. 각 파일은 내용 해시와 lstat이고, 심볼릭 링크는 링크 대상이다. 시작 스냅샷이 없거나 읽을 수 없거나 작업 폴더 안이면 `실패`다. `.team/`만 바뀌면 `깨끗`이다. 파일을 바꿨다 되돌려도 lstat가 다르면 `실패`다. `code-clean` 명령은 그대로다. 훅 파일은 바꾸지 않는다. 결정은 `docs/adr/0011-verification-verdict.md`다.

통과한 검증만 노트에 남긴다. `python3 scripts/team-session.py verify-record --work <작업ID> --tool <Claude Code|Codex> --model <모델> --head <SHA> --text <결과>`다. 판정이 `PASS`일 때만 그 작업의 result.md `## 결과` 한 줄과 `## 증거 요약`, log.md 한 줄을 쓴다. 로그 형식은 `YYYY-MM-DDTHH:MM:SSZ 도구 종류 내용`이고, 종류는 `종료`, 내용은 `검증 PASS 모델 <모델> 헤드 <짧은 SHA>`다. 이 줄은 승인으로 세지 않는다. `ISSUES`, `BLOCKED`, 형식 불량, 헤드 불일치는 파일을 바꾸지 않는다. 토큰은 기존 가림을 거친다. 로그가 200줄을 넘기면 기존 `rotate`로 앞부분을 옮긴다. 훅과 격리는 바꾸지 않는다. PR 코멘트는 이 명령 밖이다. 결정은 `docs/adr/0012-verification-record.md`다.

검증 코멘트가 검토 기록인지는 `python3 scripts/team-session.py verify-comment --head <지금 SHA> --text <코멘트>`다. 코멘트는 네 줄이다. `세션 id:`, `헤드 SHA:`, `확인 방법:`, `증거 요약:`. 세션 id가 없거나 형식이 틀리거나, 헤드 SHA나 확인 방법이나 증거가 없으면 `아님`이고 검토 기록이 아니다. 헤드 SHA가 지금 PR 헤드와 다르면 `무효`다. 넷이 있고 헤드가 같으면 `검토 기록`이고 종료 0이다. 이 판정은 코멘트 문자열과 기대 헤드만 보고 gh를 부르지 않는다. PR에 올리는 쓰기는 검토 기록일 때만, 사람이 그 쓰기를 명령했을 때만 `scripts/issue_tracker.py`를 통한다. 훅과 격리는 바꾸지 않는다. 결정은 `docs/adr/0013-verification-comment.md`다.

`python3 scripts/team-session.py rotate <작업ID>`는 log.md가 200줄을 넘으면 앞부분을 `.team/sessions/<작업ID>/log/001.md`로 옮기고, log.md에는 최근 줄과 `이전: log/001.md`만 남긴다. 옮긴 내용은 바꾸지 않는다. 다시 넘으면 `002.md`다. `python3 scripts/team-session.py check`는 상태 파일 2,000자, 시작 주입 4,000자, 로그 200줄, 규칙 원본 50줄, 모드 명령 본문 40줄을 넘기면 실패한다. 두 모드 명령 본문이 달라도 실패한다. `notes.md`만 있는 폴더는 보지 않는다. 로그 200줄도 측정 전 임시 상한이다.

## M4 파일 레이어

시작할 때 넣는 것은 board.md의 열린 줄과 그 작업의 state.md 하나다. 도구를 바꿀 때만 log.md 마지막 5줄을 더한다. log.md 전체, result.md, 닫힌 작업은 넣지 않는다. 검증 역할은 이 계약 밖이고, 완료 기준과 두 SHA와 검사 명령만 넣는다.

파일 역할은 그대로다. task.md는 목표와 완료 기준과 계획이고 시작 때 읽지 않는다. state.md는 지금 상태, 결정, 다음 할 일을 덮어 쓰며 시작 때 열린 작업 하나만 읽는다. log.md는 한 줄씩 추가하고, 넘치면 log/로 옮긴다. result.md는 끝날 때 결과와 교훈 후보다. board.md는 작업당 한 줄이고 열린 줄만 읽는다.

읽기 계약: 새 세션, /compact, resume, clear는 같은 start-context다. 장치 매처는 `startup|resume|clear|compact`다. 열린 작업은 브랜치 끝 번호다. 번호가 없거나 열린 작업이 아니면 작업 줄은 `작업: 없음 (열린 줄 N)`이다. 상한을 넘으면 본문 대신 줄이라는 한 줄만 낸다.

줄이기: state.md는 세 칸만 덮어 쓴다. log.md 앞부분은 지우지 않고 log/로 옮긴다. 요약은 state.md, docs/adr, result.md, kb/ 중 내용에 맞는 곳에 두고 새 요약 파일은 만들지 않는다. 기존 notes.md 폴더는 옮기지 않는다.

강제: Claude Code `.claude/settings.json`과 Codex `.codex/hooks.json`의 SessionStart가 같은 명령을 임시 10초 제한으로 실행한다. 실패해도 세션 시작을 막지 않는다. PreCompact는 공통 장치로 쓰지 않는다. Codex는 훅 파일이 바뀔 때마다 README의 신뢰 검토를 거친다. 결정은 `docs/adr/0006-session-start-hooks.md`다.

사용성 예산의 임시값은 시작 주입 4,000자, state.md 2,000자, log.md 200줄, 훅 10초다. 측정 뒤 고친다. 출처로 확인된 도구 상한은 Claude Code 훅 주입 10,000자와 Codex 훅 약 2,500토큰, 기본 타임아웃 600초다. 이 임시값은 그 안에서 짧게 잡은 추정이다.

출처: https://code.claude.com/docs/en/hooks , https://developers.openai.com/codex/hooks . 이 환경에는 Codex CLI가 없어 사용자 PC의 0.172.0 여부는 확인하지 못했다.

합치기 승인, 이슈를 닫는 주체, 완료 기준이 그대로인 재계획의 결정은 `docs/adr/0015-merge-approve-scope.md`다. 상태는 제안이다. 규칙 원본과 ADR 0002, ADR 0007 본문은 이 문장이 고치지 않는다.

후보 찾기는 `scripts/review_candidates.py`의 `find_signals`다. 입력은 열린 작업의 task.md 계획, log.md 텍스트, `now`뿐이고 시계와 모델과 네트워크를 읽지 않는다. log.md 마지막 시각이 24시간을 넘긴 작업과, task.md 파일 목록이 1곳 이상 같은 작업 쌍과, log.md에 `종료 판정 실패`가 2줄인 작업을 낸다. 실패가 한 줄이거나 기록이 없으면 그 신호는 없다. 실패 2줄 뒤에 성공이 있어도 그 신호는 남는다. 수거는 같은 시각의 같은 판정을 두 번 적어도 종료 줄은 하나다. 디렉터리 포함도 겹침이다. 시각 줄이 없거나 신호가 없으면 그 항목은 내지 않는다. 같은 입력이면 같은 순서다. 숫자는 임시값이다. 제안 묶음은 `proposal_text`가 문자열로만 만든다. 파일 겹침은 합치기, 24시간 정체는 버리기, 실패 2회는 재계획이다. 항목마다 종류, 신호 근거, 이유 한 줄, 되돌리는 법 한 줄이 있다. 재계획을 되돌릴 때는 재계획 전 커밋의 `.team/sessions/<작업>/task.md`에서 `## 계획` 칸을 다시 쓰고 완료 기준은 그대로 둔다. 합치기는 받는 쪽을 작업 번호가 작은 쪽으로 하고, 넓어지는 범위는 보내는 쪽의 옮겨 오는 완료 기준이다. 그 칸이 비면 그 합치기 항목은 만들지 않는다. 항목 순서는 작업 번호의 숫자 순이라 9가 10보다 앞이다. 이 함수는 파일을 쓰지 않는다. 사람이 `python3 scripts/team-session.py review <작업ID> --request <이슈 링크>`를 부르면 그 링크는 문자열로만 적고, 새 요청을 신호로 잡아 제안 한 줄을 그 작업 state.md 결정 칸에 올린다. 이 저장소 이슈 주소가 아니면 거부한다. 같은 입력으로 두 번 돌려도 줄은 하나다. 신호가 없으면 줄을 쓰지 않는다. 상태 파일이 2,000자를 넘기거나 현황판과 합쳐 시작 주입이 4,000자를 넘기면 항목을 자르고 외 몇 건을 붙이며, 한 줄도 들어가지 않으면 쓰지 않고 이유를 낸다. 그래서 제안이 올라간 뒤에도 시작 출력은 상한 안이고, 상한을 넘었다는 한 줄로 떨어지지 않는다. 이 명령은 board.md, task.md, result.md, log.md와 GitHub 이슈를 바꾸지 않는다. 알림을 되돌리려면 그 결정 줄을 지운다. `python3 scripts/team-session.py go <작업ID> --tool Codex`는 기존 `go` 줄의 내용 칸에 완료 기준 절의 해시 앞 12자를 `기준선`으로 남긴다. 해시는 정규화하지 않는다. 지금 완료 기준이 그 기준선과 한 글자라도 다르거나 기준선이 없으면 범위가 바뀐 것이다. 옛 `go 승인` 줄은 그대로 승인 기록이다. `python3 scripts/team-session.py replan <작업ID> --reason <이유>`는 완료 기준이 그 기준선과 같을 때만 계획 단위 변경을 승인 없이 진행하고, 이유와 바뀐 단위를 기존 `종료` 줄의 내용 접두 `재계획`으로 log.md 한 줄에 남긴다. 같은 입력이면 줄은 하나다. 이유가 없거나 줄바꿈이 있거나 이전 `HEAD`의 계획을 읽지 못하거나 완료 기준이 다르면 진행하지 않고, 완료 기준 절은 고치지 않는다. 이유는 기록 전에 비밀을 가린다. 완료 기준이 기준선과 다르면 파일을 쓰지 않고, 기준선과 맞는 HEAD 완료 기준에서 빠진 줄과 더한 줄을 알린 뒤 HR P 승인 기록 줄을 `go`로 다시 남기게 한다. 안내 명령은 도구 이름의 공백을 셸 인용으로 감싼다. 완료 기준 칸이 없으면 그 칸을 먼저 적은 뒤에 그 명령을 실행하게 한다. HEAD의 줄끝은 해시 비교에서 바꾸지 않는다. `## 계획 밖` 오류, 승인 전 코드 변경 오류, 계획에 없는 단위 거부는 그대로다. 종료 줄에 단위 이름이 있는 단위는 칸을 바꾸거나 빼지 못하고, 고칠 일은 새 단위로 더한다. 단위 이름이 없는 종료 줄은 작업 전체를 끝난 것으로 보지 않는다. `replan --proposal`은 제안의 재계획 항목 이유를 그대로 쓰고, 범위가 다르면 그 제안이 승인을 대신하지 않는다. `start`는 핸들에 이미 있는 `unit` 칸을 채우고, `collect --handle`은 그 이름으로 종료 줄에 `단위 {이름}`을 남긴다.
