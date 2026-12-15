# Launch 전에 남은 일

이 codebase는 **end-to-end로 돌아가는 v0**다. Page를 넣으면 verdict가 나오고, key, log, dashboard, landing page가 있다. 하지만 "돈 받고 운영해도 되는 service"까지는 아래가 남았다. 위에서부터 순서대로 하면 된다.

## 확인된 것

| 항목 | 어떻게 확인했나 |
|---|---|
| Test 135개 통과 | `uv run pytest`, SQLite와 Postgres 16 양쪽 |
| Lint 통과 | `uv run ruff check .` |
| GitHub Actions의 `ci` workflow 통과 | Pull request #1에서 실행됨 (lint, format 검사, test, `gimi eval`) |
| Development sample 34개가 기대한 verdict | `uv run gimi eval` |
| Landing page, dashboard가 화면에 제대로 나옴 | Chrome으로 열어 1440 / 768 / 375 px에서 screenshot 확인, console error 없음, 가로 넘침 없음 |
| 3D hero가 움직이고, motion 줄이기 설정에서는 정지 화면 | Chrome (software WebGL)에서 확인 |
| Demo tab의 화살표 key 이동, access form의 오류와 성공 | Chrome에서 key 입력으로 확인 |
| 악의적으로 만든 큰 입력 11종이 5초 안에 끝남 | `tests/test_hostile_input.py` (실제로는 최대 약 0.7초) |

## 확인하지 못한 것

| 항목 | 이유 |
|---|---|
| Docker image build | 만든 환경에 Docker가 없었다 |
| 실제 site를 fetch하는 경로 (HTTPS + IP 고정) | 만든 환경에서 외부 network가 막혀 있었다. 그래서 fetch는 기본값이 꺼짐이다 |
| Supabase에 연결 | 일반 Postgres 16에서만 돌렸다 |
| Safari, Firefox, 실제 phone | Chrome만 봤다 |
| 실제 GPU에서의 3D 성능 | Software rendering으로만 봤다 |
| 실제 market feed에서의 탐지율과 오탐율 | Sample은 전부 손으로 쓴 page다 |

## 1. 탐지 품질 (가장 중요)

지금 숫자: rule을 고정한 뒤에 쓴 held-out page에서 **공격 10개 중 4개만 막고, 정상 page 6개 중 1개를 잘못 막았다.** Rule만으로는 launch 수준이 아니다.

- [ ] **Shadow mode로 실제 feed 돌리기.** Verdict를 내되 아무것도 막지 않고 log만 쌓는다. 여기서 나온 오탐과 미탐이 threshold(ADR 0003)를 다시 맞출 근거다.
- [ ] **공개 prompt-injection 분류 model을 slow path에 그대로 붙이기.** FLAG/HOLD가 나온 page에만 돌린다. Fine-tuning은 실제 미탐이 쌓인 뒤에 한다.
- [ ] Held-out에서 놓친 것 처리: paraphrase, `data-*` attribute, leetspeak, 한국어 주장, 외부 stylesheet로 숨긴 text.
- [ ] 한국어 claim과 injection pattern (DART 공시, 한국 언론을 볼 거라면 필수).
- [ ] Corroboration: 같은 주장을 독립된 trusted source 몇 곳이 했는지. 2013년 AP hack 같은 경우를 막는 유일한 방법이다.

## 2. 계정과 login

지금은 dashboard에 API key를 붙여넣어 들어간다. 고객에게 열려면 계정이 있어야 한다.

- [ ] Supabase project 만들고 `GIMI_DATABASE_URL` 연결.
- [ ] Supabase Auth로 가입과 login. Key를 계정(조직)에 묶기.
- [ ] Row Level Security 설정.
- [ ] Migration 도구(Alembic) 넣기.

## 3. 배포

- [ ] 배포할 곳 정하기 (container를 돌리는 곳이면 Dockerfile 그대로, Vercel이면 구성이 달라진다). ADR로 남긴다.
- [ ] Docker image를 실제로 build해서 돌려보기.
- [ ] Domain과 HTTPS.
- [ ] Process를 둘 이상 띄우기 전에 rate limit을 Redis로 옮기기 (ADR 0004).
- [ ] Reverse proxy 뒤에 둘 때만 `GIMI_TRUST_PROXY=true`.

## 4. 보안 검토

gimi는 **공격자가 쓴 text를 받아서 다루는 service**다. gimi 자체가 표적이 된다.

- [ ] Threat model 쓰기.
- [ ] Dashboard가 공격자 text를 화면에 그리는 부분 검토. 지금은 전부 `textContent`로 넣고 CSP로 inline script를 막아뒀다.
- [ ] Fetch를 켤 거면 SSRF 방어를 실제 network에서 검증.
- [ ] 느리게 만들려는 입력: 한도(1.5 MB)에 가까운 악의적 page 11종을 test로 넣었고(`tests/test_hostile_input.py`) 가장 느린 것이 약 0.7초다. 만들면서 1분 넘게 걸리는 입력 두 가지를 찾아 고쳤다. 내가 떠올린 경우만 본 것이라 외부 검토가 필요하고, 요청 하나가 CPU를 0.7초 쓸 수 있다는 점은 worker 수와 rate limit을 정할 때 고려해야 한다.
- [ ] Dependency 취약점 scan.

## 5. 운영

- [ ] Error monitoring (Sentry).
- [ ] Uptime 확인과 알림 (`/healthz`).
- [ ] Database backup.
- [ ] Verdict log 보관 기간과 삭제.
- [ ] 장애가 났을 때 gimi가 죽으면 고객 쪽은 어떻게 하나: fail-open(그냥 통과)인지 fail-closed(전부 정지)인지 고객이 고르게 하고 문서에 적기.

## 6. 법과 문서

- [ ] Privacy policy. Landing page의 access form이 email을 받으므로 공개 전에 필요하다.
- [ ] Terms of service. 특히 "gimi의 verdict는 투자 조언이 아니고, 놓치는 공격이 있다"는 책임 범위.
- [ ] Trusted source 목록에 실제 기관 이름을 쓰는 것, 고객 feed의 license 문제는 법률 검토가 필요하다.
- [ ] Pitch 문서의 표현 맞추기: "absolute confidence", "0.1 ms", C2PA, cross-market verification은 v0에 없다 (ADR 0005).

## 7. 결제

- [ ] 가격 정하기 (아직 결정된 게 없어서 landing page에 가격을 넣지 않았다).
- [ ] 사용량 집계를 결제와 연결 (Stripe).

## Landing page에 적힌 숫자

`src/gimi/web/index.html`의 "What it does not catch yet" 부분에 `docs/results.md`의 숫자를 손으로 옮겨 적었다. Rule을 고쳐서 `gimi eval` 결과가 바뀌면 이 부분도 같이 고쳐야 한다.
