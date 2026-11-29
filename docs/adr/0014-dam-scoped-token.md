# 0014. dam 저장소에만 둔 토큰

## 상태

채택. 2026-11-29. HR P가 PM 채팅에서 답한 기록을 이 결정으로 적는다. 출처: https://github.com/rimoir/dam/issues/88#issuecomment-7260963950

## 결정

워커와 검증 세션의 GitHub 인증은 rimoir/dam 저장소에만 권한을 좁힌 fine-grained 토큰 하나다. 그 하나만 허용한다.

발급, 저장, 회수는 HR P가 한다. 데브와 워커는 스스로 새 토큰은 만들지 않는다.

토큰 값은 저장소, 이슈, PR, 로그, `.team` 어디에도 남기지 않는다.

Administration 권한과 Workflows 권한은 주지 않는다.

main 보호는 검사 세 개(python test, rulesync regen, gitleaks) 통과를 필수로 하고 관리자 우회를 막는다. 설정은 HR P가 직접 건다. 이 문서는 저장소 설정을 바꾸지 않는다.

ADR 0003의 공개 여부 문장은 이 결정이 고치지 않는다. 그 문구는 https://github.com/rimoir/dam/issues/60 몫이다.

## 이유

도구를 건너뛴 머지가 GitHub 쪽 규칙으로 거절되는지 확인하려면, 워커가 쓰는 인증의 범위가 먼저 정해져야 한다. 계정 전체 권한 대신 이 저장소 하나의 토큰으로 좁힌다.

Covers: 도구를 건너뛴 머지가 GitHub 쪽 규칙으로 거절되는지 확인하기 위한 인증 범위 결정 기록 (https://github.com/rimoir/dam/issues/59)
