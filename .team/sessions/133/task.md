# 작업 133

## 목표

[M6] 합치기와 버리기 실행이 GitHub 이슈를 닫거나 라벨을 바꾸지 않게 하고 PM이 닫을 때 읽을 이유와 링크를 노트에 남긴다

https://github.com/rimoir/dam/issues/133

## 완료 기준

- 합치거나 버린 작업의 이슈는 PM이 이유 코멘트(합침은 받는 쪽 이슈 링크, 버림은 이유와 근거 링크)와 함께 닫는다. 워커가 닫거나 라벨을 바꾼 이슈는 없다 (https://github.com/rimoir/dam/issues/114)

## 계획

- PM 한 줄 | 없음 | scripts/team-session.py scripts/pm_close_note_test.py scripts/discard_execute_test.py docs/spec.md | python3 scripts/pm_close_note_test.py
