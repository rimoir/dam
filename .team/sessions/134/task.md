# 작업 134

## 목표

[M6] 노트에 적힌 되돌리는 법대로 합침과 버림을 실행 전 상태로 되돌리고 되살린 사실을 log.md에 남긴다

https://github.com/rimoir/dam/issues/134

## 완료 기준

- 노트에 적힌 되돌리는 법대로 하면(현황판 상태 원래대로, 받는 쪽 출처 표시 줄 제거) 실행 전 상태로 돌아가고 되살린 사실이 log.md에 남는다. 합치기와 버리기 각각 시험이 확인한다 (https://github.com/rimoir/dam/issues/114)

## 계획

- 되살리기 | 없음 | scripts/team-session.py scripts/undo_execute_test.py docs/spec.md | python3 scripts/undo_execute_test.py
