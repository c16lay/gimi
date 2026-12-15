# 0004. 저장소와 API key

- 상태: 결정됨 (2026-12-15)
- 이 결정에 기대는 것: dashboard, 사용량 집계, 나중에 붙일 login과 billing

## 결정

### Database

SQLAlchemy Core로 쓰고, `GIMI_DATABASE_URL`만 바꿔서 두 곳에서 돌린다.

- **SQLite**: 내 laptop. 설치할 게 없다.
- **Postgres**: production (예: Supabase).

같은 test 135개를 SQLite와 Postgres 16 양쪽에서 돌려 통과했다. Supabase 자체에 붙여본 것은 아니다.

Table은 세 개다: `api_keys`, `scans`, `access_requests`.

### Page 원문은 저장하지 않는다

`scans`에는 verdict, finding, 내용의 SHA-256, 280자 preview만 남긴다.

- 고객의 data feed는 고객 것이고, 많은 경우 license가 걸려 있다. 복사본을 쌓아두면 그 자체가 법적 위험이다.
- SHA-256이 있으면 고객이 "이 verdict가 이 page에 대한 것"임을 자기 쪽 원문으로 증명할 수 있다.
- `GIMI_LOG_PREVIEW_CHARS=0`으로 preview도 끌 수 있다.

### API key

- 모양: `gimi_` + 무작위 43자.
- **Key는 저장하지 않고 SHA-256 hash만 저장한다.** Database가 새도 key는 새지 않는다. 만들 때 한 번만 보여준다.
- 왜 bcrypt 같은 느린 hash가 아닌가: 느린 hash는 사람이 고른 짧은 password를 추측하기 어렵게 하려고 쓴다. Key는 256 bit 무작위라서 추측할 게 없다. 그리고 요청마다 확인해야 해서 빨라야 한다.
- Role은 `user`(scan, 자기 log만 봄)와 `admin`(전부 봄, key 관리) 둘이다.
- 마지막 남은 admin key는 revoke할 수 없다.

### Rate limit

Key마다 분당 요청 수를 process memory에서 센다 (sliding window).

**한계**: Server process가 여러 개면 process마다 따로 세서 실제 한도가 (한도 x process 수)가 된다. 재시작하면 잊는다. Process를 둘 이상 띄우기 전에 Redis 같은 공유 저장소로 옮겨야 한다.

### 통계

`/v1/stats`는 row를 읽어서 Python으로 센다. 최대 50,000 row까지만 읽고, 넘으면 응답에 `truncated: true`가 온다.

## 감수한 것

- 사용자 계정이 없다. Dashboard는 API key를 붙여넣어 들어간다. Key는 browser tab의 `sessionStorage`에만 있고 tab을 닫으면 사라진다.
- Migration 도구가 없다. `init_db()`는 없는 table만 만든다. Column을 바꾸면 손으로 옮겨야 한다.
- Verdict log를 지우는 기능(retention)이 없다.

## 다시 볼 때

- Login을 붙일 때: Supabase Auth로 계정을 만들고 key를 계정에 묶는다. 이때 Supabase의 Row Level Security도 같이 본다.
- 처음으로 schema를 바꿔야 할 때: Alembic을 넣는다.
- Scan이 하루 수만 건을 넘을 때: 통계를 요약 table로 바꾼다.
