# 작업 117

## 목표

[M6] 열린 작업의 정체와 파일 겹침 신호를 같은 입력이면 같은 결과로 잡는 후보 찾기 함수를 만든다

https://github.com/rimoir/dam/issues/117

## 완료 기준

- 후보 찾기가 log.md 마지막 줄이 24시간 넘게 그대로인 열린 작업과 task.md 파일 목록이 1곳 이상 같은 열린 두 작업을 잡고, 신호가 없으면 아무것도 내지 않는다 (https://github.com/rimoir/dam/issues/113)
- 같은 입력이면 같은 후보가 나오고 후보 찾기는 모델과 네트워크를 쓰지 않으며 테스트가 확인한다 (https://github.com/rimoir/dam/issues/113)

## 계획

- find_signals가 24시간을 넘긴 작업과 파일이 겹치는 쌍만 같은 순서로 낸다.
