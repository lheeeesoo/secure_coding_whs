# 보안 체크리스트

검증일: 2026-07-23

| 영역 | 점검 항목 | 검증 방법 | 결과 |
|---|---|---|---|
| 회원 | 사용자명·비밀번호 서버 검증 | 정상·경계·비정상 입력 pytest | PASS |
| 회원 | 비밀번호 평문 미저장 | DB 값과 scrypt 검증 pytest | PASS |
| 회원 | 현재 비밀번호 확인 후 변경 | 오입력·정상 변경 pytest | PASS |
| 회원 | CSRF 토큰 | 토큰 없는 POST 400 확인 | PASS |
| 회원 | 안전한 세션 | 로그인 시 초기화, HttpOnly·SameSite 확인 | PASS |
| 회원 | 실패 로그인 제한 | 5회 실패 후 차단 pytest | PASS |
| 계정 | 휴면 사용자 차단 | 로그인·세션 접근 pytest | PASS |
| 상품 | 제목·설명·가격 검증 | 음수·문자·범위 테스트 | PASS |
| 상품 | SQL Injection 방어 | 모든 입력 쿼리 매개변수 바인딩 검토 | PASS |
| 상품 | 소유권 검사 | 타 사용자 수정·삭제 403 | PASS |
| 상품 | XSS 방어 | Jinja 자동 이스케이프 및 textContent 검토 | PASS |
| 이미지 | 실제 이미지 형식 확인 | 위장 PNG 거부 pytest | PASS |
| 이미지 | 파일명·크기 제한 | UUID 파일명, 요청 5MB 제한 | PASS |
| 검색 | 와일드카드 처리 | `%` 리터럴 검색 pytest | PASS |
| 채팅 | Socket 인증 | 비로그인 연결 거부 pytest | PASS |
| 채팅 | 사용자 사칭 방지 | 서버 DB 사용자명 사용 pytest | PASS |
| 채팅 | 메시지 검증·XSS | 1~500자, 안전한 텍스트 출력 | PASS |
| 채팅 | Rate Limiting | 10초 5회 초과 거부 pytest | PASS |
| 1:1 | 참여자만 대화 조회 | 제3자 조회 차단 pytest | PASS |
| 신고 | 대상·사유 검증 | 대상 존재, 사유 10~500자 | PASS |
| 신고 | 자기·중복 신고 차단 | 반복 및 자기 신고 pytest | PASS |
| 신고 | 자동 제재 | 서로 다른 신고자 3명 테스트 | PASS |
| 송금 | 금액·잔액 검증 | 음수·초과·자기 송금 테스트 | PASS |
| 송금 | 원자적 처리 | SQLite 트랜잭션·잔액 동시 갱신 | PASS |
| 송금 | 중복 요청 방지 | 일회용 토큰 재전송 pytest | PASS |
| 관리자 | RBAC | 일반 사용자 `/admin` 403 | PASS |
| 관리자 | 입력 상태 허용 목록 | 비허용 상태 400 pytest | PASS |
| 관리자 | 감사 로그 | 상태 변경 후 로그 저장 pytest | PASS |
| HTTP | 보안 헤더 | CSP·DENY·nosniff 응답 테스트 | PASS |
| 오류 | 내부 정보 미노출 | 일반 404 화면·Traceback 미노출 | PASS |
| 설정 | 비밀키·디버그 분리 | `.env` 제외 및 환경변수 검토 | PASS |
| 의존성 | 재현 가능한 환경 | Conda YAML 생성·갱신 확인 | PASS |
| 전송 | HTTPS/WSS | 로컬 과제 환경에서는 미적용, 운영 배포 시 필수 | N/A |

## 남은 운영 환경 주의사항

- 로컬 제출용 실행은 HTTP이므로 `Secure` 쿠키와 HTTPS/WSS는 비활성화되어 있다.
- 실제 서비스에서는 TLS 프록시 뒤에서 `SESSION_COOKIE_SECURE=true`로 실행해야 한다.
- SQLite와 메모리 기반 Rate Limiting은 단일 프로세스 과제 환경에 적합하다.
