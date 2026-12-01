# 작업 128

## 목표

[M6] 합치기나 버리기는 양쪽 log.md에 승인 기록이 있을 때만 실행하고 없으면 이유와 함께 거부한다

https://github.com/rimoir/dam/issues/128

## 완료 기준

- 합치기나 버리기는 승인 기록이 양쪽 작업 log.md에 남은 뒤에만 실행되고, 기록이 없으면 거부되며 이유가 나온다 (https://github.com/rimoir/dam/issues/114)

## 계획

- 승인 확인 | 없음 | scripts/session_context.py scripts/team-session.py scripts/execution_approval_test.py docs/spec.md | python3 scripts/execution_approval_test.py
