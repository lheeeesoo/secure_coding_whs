# 테스트 결과

## 실행 환경

- 실행일: 2026-07-23
- OS: Ubuntu 24.04 on WSL2
- Python: 3.9
- 명령: `pytest -q`
- 최종 결과: `45 passed in 18.12s`

## 테스트 구성

| 파일 | 검증 범위 |
|---|---|
| `tests/test_auth.py` | 회원가입, 비밀번호 해시·변경, 로그인, 세션, CSRF, 보안 헤더 |
| `tests/test_products.py` | 상품 CRUD, 소유권, 가격, 검색, 이미지 |
| `tests/test_reports.py` | 중복·자기 신고, 상품 차단, 사용자 휴면 |
| `tests/test_messages.py` | Socket 인증, 사칭 방지, 도배 제한, 1:1 접근 |
| `tests/test_transfers.py` | 잔액, 자기 송금, 원자성, 중복 요청 |
| `tests/test_admin.py` | 관리자 RBAC, 사용자·상품 상태, 감사 로그 |

## 테스트 전략

- 정상 테스트: 올바른 회원가입, 로그인, 수정, 송금 등
- 경계값 테스트: 길이, 가격, 송금액, 파일 크기 정책
- 공격 테스트: CSRF 누락, IDOR, 사용자 사칭, 반복 신고, 요청 재전송
- 무결성 테스트: 거부 응답 후 DB 데이터가 변경되지 않았는지 확인

테스트는 매번 임시 SQLite DB와 임시 업로드 폴더에서 실행되며 실제 사용자 데이터를 변경하지 않는다.
