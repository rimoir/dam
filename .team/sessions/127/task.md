# 작업 127

## 목표

[M6] 현황판 상태 낱말 '합침(받는 쪽)'과 '버림'을 닫힌 상태로 읽어 시작 출력에 열린 줄로 내지 않는다

https://github.com/rimoir/dam/issues/127

## 완료 기준

- 합친 작업과 버린 작업은 새 세션 시작 출력에 열린 줄로 나오지 않는다 (https://github.com/rimoir/dam/issues/114)
- 현황판에서 합침과 버림이 한눈에 구별된다 (사용성 제약) (https://github.com/rimoir/dam/issues/114)

## 계획

- 닫힌 상태 | 없음 | scripts/session_context.py scripts/closed_status_test.py docs/spec.md | python3 scripts/closed_status_test.py
