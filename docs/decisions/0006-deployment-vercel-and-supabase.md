# 0006. 배포: Vercel Functions + Supabase Postgres

- 상태: 결정됨 (2026-12-15)
- 이 결정에 기대는 것: 공개 URL, database 연결 방식, rate limit의 한계

## 결정

- **Compute**: Vercel Functions (Python, Fluid compute). FastAPI app 하나가 API, dashboard, landing page를 다 내보낸다. Entry point는 repo root의 `app.py`다.
- **Database**: Supabase Postgres, Seoul region(`ap-northeast-2`). Function도 Seoul(`icn1`)에 둔다 (`vercel.json`). Database와 function이 가까워야 요청마다 붙는 왕복 시간이 줄어든다.
- **연결**: Supabase의 transaction pooler(port 6543)를 쓴다.

## 왜 pooler를 거치나

Serverless에서는 instance가 수시로 생겼다 사라진다. 각자 Postgres에 직접 붙으면 연결 수가 금방 한도를 넘는다. Pooler는 그 앞에서 적은 수의 실제 연결을 여러 client가 돌려 쓰게 해준다. 또 Supabase의 직접 연결 주소는 IPv6인데 Vercel Function은 IPv4로만 나가므로, pooler가 유일한 길이기도 하다.

대가가 하나 있다. Transaction mode에서는 문장마다 다른 실제 연결로 갈 수 있어서 prepared statement를 쓸 수 없다. 그래서 `GIMI_DB_TRANSACTION_POOLER=true`일 때 driver의 prepared statement를 끈다 (`db.py`).

## Table을 `public`이 아닌 `gimi` schema에 두는 이유

Supabase는 `public` schema의 table을 Data API(REST)로 자동 노출한다. gimi는 그 API를 쓰지 않는다. 그래서 table을 별도 schema `gimi`에 두고(`GIMI_DB_SCHEMA=gimi`), app은 그 schema만 소유한 role `gimi_app`으로 접속한다. API key hash와 verdict log가 실수로 REST로 열릴 길을 없앤 것이다. 추가로 세 table 모두 RLS를 켜고 policy는 두지 않았다. 소유자인 `gimi_app` 말고는 전부 거부된다.

SQL은 `deploy/supabase/001_schema.sql`에 있다.

## 환경 변수 (Vercel project에 설정)

| 이름 | 값 |
|---|---|
| `GIMI_DATABASE_URL` | `postgresql+psycopg://gimi_app.<project ref>:<password>@<pooler host>:6543/postgres` |
| `GIMI_DB_TRANSACTION_POOLER` | `true` |
| `GIMI_DB_SCHEMA` | `gimi` |
| `GIMI_TRUST_PROXY` | `true` (Vercel이 `X-Forwarded-For`를 직접 채운다) |
| `GIMI_ALLOW_FETCH` | `false` |

## 감수한 것

- **Rate limit이 약해진다.** 횟수를 instance memory에서 세는데, serverless에서는 instance가 여러 개일 수 있고 언제든 새로 뜬다. 공개 demo endpoint를 누가 작정하고 두드리면 한도가 instance 수만큼 늘어난다. 고치려면 횟수를 Redis로 옮겨야 한다 (ADR 0004).
- **Cold start.** 한동안 요청이 없으면 첫 요청이 느리다.
- Hobby plan은 function region이 하나다.

## 다시 볼 때

- 공개 demo가 남용될 때: Redis rate limit, Vercel Firewall.
- 고객이 Seoul 밖에 있을 때: region.
- Login을 붙일 때: Supabase Auth를 쓰면 `public` schema와 RLS policy를 다시 설계해야 한다.
