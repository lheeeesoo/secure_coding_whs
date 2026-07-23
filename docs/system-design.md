# 시스템 설계

## 1. 구성

```text
브라우저
  ├─ HTTP/Jinja2: 회원, 상품, 신고, 송금, 관리자
  └─ Socket.IO: 전체 실시간 채팅
             ↓
         Flask 애플리케이션
             ↓
          SQLite DB

상품 이미지 → 검증 → UUID 파일명 → uploads 디렉터리
```

## 2. 사용자 역할

| 역할 | 권한 |
|---|---|
| 비회원 | 공개 상품 목록·검색·상세 조회, 회원가입, 로그인 |
| 일반 사용자 | 프로필, 상품 CRUD, 채팅, 신고, 포인트 송금 |
| 관리자 | 일반 기능, 사용자·상품·신고 상태 관리, 내역·감사 로그 조회 |

서버는 세션의 사용자 ID로 인증하고, DB의 `role`, `status`, 상품의 `seller_id`로 권한을 판단한다.

## 3. 데이터베이스

| 테이블 | 주요 필드 | 용도 |
|---|---|---|
| `user` | id, username, password, bio, role, status, balance | 회원·역할·계정 상태·포인트 |
| `product` | id, title, description, price, seller_id, image_filename, status | 상품과 판매자·차단 상태 |
| `report` | reporter_id, target_type, target_id, reason, status | 사용자·상품 신고 |
| `message` | sender_id, recipient_id, content, created_at | 전체 및 1:1 메시지 |
| `transfer` | sender_id, recipient_id, amount, request_token | 포인트 송금 내역 |
| `audit_log` | admin_id, action, target_type, target_id | 관리자 작업 추적 |

`recipient_id`가 `NULL`인 메시지는 전체 채팅이며 값이 있으면 1:1 메시지다.

## 4. 화면 및 URL

| URL | 기능 | 접근 |
|---|---|---|
| `/` | 공개 상품 목록·검색 | 전체 |
| `/register`, `/login` | 회원가입·로그인 | 비회원 |
| `/dashboard` | 상품 목록·전체 채팅 | 로그인 |
| `/profile` | 소개글 수정 | 본인 |
| `/profile/password` | 비밀번호 변경 | 본인 재인증 |
| `/users`, `/user/<id>` | 사용자 검색·프로필 | 로그인 |
| `/product/new` | 상품 등록 | 로그인 |
| `/product/<id>` | 상품 상세 | 전체 |
| `/product/<id>/edit` | 상품 수정 | 판매자 |
| `/product/<id>/delete` | 상품 삭제 | 판매자 |
| `/messages/<id>` | 1:1 메시지 | 대화 참여자 |
| `/report` | 사용자·상품 신고 | 로그인 |
| `/wallet` | 포인트 송금·내역 | 로그인 |
| `/admin` | 플랫폼 관리 | 관리자 |

## 5. 주요 정책

- 신고 임계치: 서로 다른 사용자 3명
- 상품 신고 누적: 상품 `blocked`
- 사용자 신고 누적: 사용자 `suspended`
- 신규 사용자 초기 포인트: 100,000
- 1회 송금 한도: 1~1,000,000 포인트
- 전체 채팅: 사용자별 10초당 5회
- 로그인 실패: IP·사용자명 기준 5분간 5회
- 이미지: JPG·PNG·WEBP, 요청 전체 5MB 이하

## 6. 보안 흐름

```text
요청
→ 세션·계정 상태 확인
→ CSRF 및 역할·소유권 검사
→ 서버 입력값 검증
→ 매개변수 SQL/트랜잭션 처리
→ Jinja 자동 이스케이프 또는 textContent 출력
→ 보안 헤더가 포함된 응답
```
