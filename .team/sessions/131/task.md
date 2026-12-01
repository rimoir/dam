# 작업 131

## 목표

[M6] 승인된 버리기를 실행해 현황판 상태를 '버림'으로 바꾸고 이유와 근거 링크를 result.md에 남기며 폴더는 지우지 않는다

https://github.com/rimoir/dam/issues/131

## 완료 기준

- 버리기를 실행하면 현황판 상태가 '버림'으로 바뀌고 이유와 근거 링크가 result.md에 남으며 폴더는 지워지지 않는다 (https://github.com/rimoir/dam/issues/114)

## 계획

- 버리기 실행 | 없음 | scripts/team-session.py scripts/discard_execute_test.py scripts/execution_approval_test.py scripts/worker_block_test.py scripts/merge_execute_test.py docs/spec.md | python3 scripts/discard_execute_test.py
