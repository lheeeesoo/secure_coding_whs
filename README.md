# Tiny Second-hand Shopping Platform

시큐어 코딩 원칙을 적용한 Flask 기반의 소형 중고거래 플랫폼입니다.
회원, 상품, 채팅, 신고·차단, 테스트 포인트 송금, 검색 및 관리자 기능을 제공합니다.

> 포인트 송금은 과제용 시뮬레이션이며 실제 화폐 가치가 없습니다.

## 주요 기능

- 회원가입, 로그인, 프로필 조회·수정, 비밀번호 변경
- 공개 상품 목록, 검색, 이미지 업로드, 상품 CRUD
- 실시간 전체 채팅과 1:1 메시지
- 사용자·상품 신고, 중복 신고 방지, 신고 3회 자동 제재
- 사용자 간 테스트 포인트 송금과 송금 내역
- 관리자 사용자·상품·신고 관리 및 감사 로그
- 45개 자동 테스트

## 실행 환경

- Ubuntu 24.04 on WSL2
- Python 3.9
- Miniconda
- Flask, Flask-SocketIO, Flask-WTF
- SQLite

## 설치

```bash
git clone https://github.com/lheeeesoo/secure_coding_whs.git
cd secure_coding_whs

conda env create -f enviroments.yaml
conda activate secure_coding
```

이미 환경을 생성했다면 다음 명령으로 갱신합니다.

```bash
conda env update -n secure_coding -f enviroments.yaml --prune
conda activate secure_coding
```

## 환경 설정

실제 비밀값이 들어가는 `.env`는 Git에 포함되지 않습니다.

```bash
python -c "import secrets; print('SECRET_KEY='+secrets.token_hex(32)); print('SESSION_COOKIE_SECURE=false'); print('FLASK_DEBUG=false')" > .env
```

로컬 HTTP 환경에서는 `SESSION_COOKIE_SECURE=false`를 사용합니다.
HTTPS로 운영할 때는 반드시 `SESSION_COOKIE_SECURE=true`로 변경합니다.

## 실행

```bash
python app.py
```

브라우저에서 다음 주소로 접속합니다.

```text
http://localhost:5000
```

DB와 필요한 컬럼은 최초 실행 시 자동으로 생성됩니다.

## 관리자 계정 생성

서버를 종료한 상태에서 실행합니다.

```bash
flask --app app create-admin
```

프롬프트에 관리자 사용자명과 비밀번호를 입력합니다. 비밀번호는 화면에 표시되지 않습니다.

## 테스트

```bash
pytest -q
```

정상 결과:

```text
45 passed
```

테스트는 임시 SQLite DB와 임시 업로드 폴더를 사용하므로 실제 `market.db`를 변경하지 않습니다.

## 기존 강의 DB를 사용하던 경우

초기 강의 코드는 비밀번호를 평문으로 저장합니다. 기존 테스트 DB를 보관하고 새 DB로 시작하려면:

```bash
mv market.db market.legacy.db
python app.py
```

`*.db`, `.env`, 실제 업로드 파일은 `.gitignore`에 의해 GitHub에 올라가지 않습니다.

## 보안 적용 사항

- scrypt 비밀번호 해시
- 서버 측 입력값 검증과 SQL 매개변수 바인딩
- CSRF 토큰, HttpOnly·SameSite 세션 쿠키
- 로그인·채팅 속도 제한
- 상품 소유권 검사와 관리자 RBAC
- 이미지 실제 형식·크기 검증 및 UUID 파일명
- 신고 중복 제한과 관리자 감사 로그
- 송금 트랜잭션과 중복 요청 방지
- CSP, X-Frame-Options, nosniff 등 보안 헤더
- 일반화된 오류 화면과 환경변수 기반 디버그 설정

## 프로젝트 문서

- `docs/requirements.md`: 요구사항
- `docs/system-design.md`: 시스템·DB·권한 설계
- `docs/security-notes.md`: 보안 약점과 개선 기록
- `docs/security-checklist.md`: 보안 체크리스트
- `docs/test-results.md`: 테스트 결과
- `docs/maintenance.md`: 유지보수 기록
- `docs/ai-usage.md`: AI 활용 기록

## 외부 테스트

필요한 경우에만 ngrok을 사용합니다.

```bash
ngrok http 5000
```

ngrok 주소를 공개하면 로컬 서버가 외부에 노출되므로 테스트 후 즉시 종료합니다.
