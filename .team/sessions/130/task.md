# 작업 130

## 목표

[M6] 승인된 합치기를 실행해 보낸 쪽을 '합침'으로 바꾸고 받는 쪽에 완료 기준을 출처 표시와 함께 옮기며 폴더는 지우지 않는다

https://github.com/rimoir/dam/issues/130

## 완료 기준

- 합치기를 실행하면 보낸 쪽 현황판 상태가 '합침(받는 쪽)'으로 바뀌고 받는 쪽 task.md에 완료 기준이 '(보낸 쪽에서)' 출처 표시와 함께 더해진다 (https://github.com/rimoir/dam/issues/114)
- 보낸 쪽 폴더와 파일은 지워지지 않고 이유와 되돌리는 법이 보낸 쪽 result.md에 있다 (https://github.com/rimoir/dam/issues/114)

## 계획

- 합치기 실행 | 없음 | scripts/team-session.py scripts/merge_execute_test.py scripts/execution_approval_test.py docs/spec.md | python3 scripts/merge_execute_test.py
