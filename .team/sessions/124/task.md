# 작업 124

## 목표

[M6] replan 명령이 완료 기준이 그대로인 계획 단위 조정을 이유 한 줄과 함께 승인 없이 진행하게 한다

https://github.com/rimoir/dam/issues/124

## 완료 기준

- 완료 기준 목록이 그대로이고 계획 단위만 바뀌는 재계획(단위 추가, 빼기, 순서 바꾸기, 단위별 파일 바꾸기)은 사람의 승인 없이 진행된다 (https://github.com/rimoir/dam/issues/115)
- 그런 재계획마다 이유와 바뀐 단위가 log.md에 한 줄로 남고 이유가 없으면 재계획이 진행되지 않는다 (https://github.com/rimoir/dam/issues/115)

## 계획

- 재계획 명령 | 없음 | scripts/team-session.py scripts/session_context.py scripts/replan_test.py docs/spec.md | python3 scripts/replan_test.py
