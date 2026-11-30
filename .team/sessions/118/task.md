# 작업 118

## 목표

[M6] 워커 끝남 판정을 log.md 종료 한 줄로 남기고 같은 작업의 실패 2회를 신호로 잡는다

https://github.com/rimoir/dam/issues/118

## 완료 기준

- 같은 작업의 워커 실패가 2회이면 후보 찾기가 그 작업을 신호로 잡는다 (https://github.com/rimoir/dam/issues/113)

## 계획

- 수거가 종료 판정 한 줄을 남기고 실패 2회면 find_signals가 그 작업을 낸다.
