# 0002. API 모양

- 상태: 결정됨 (2026-12-15)
- 이 결정에 기대는 것: dashboard, 고객 쪽 integration code, verdict log schema

## 결정

### 요청

```
POST /v1/scan
Authorization: Bearer gimi_...
{"url": "https://...", "html": "<html>...</html>"}
```

- `html` 또는 `text` 중 하나를 보낸다. `url`은 "이 내용이 어디서 왔는지"를 알려주는 값이다.
- **내용을 caller가 보내는 게 기본이다.** 고객은 이미 자기 scraper가 있고, 그 scraper가 본 것과 gimi가 검사한 것이 정확히 같아야 한다. gimi가 따로 fetch하면 그 사이에 page가 바뀔 수 있다.
- `url`만 보내면 gimi가 fetch한다. 기본값은 꺼짐(`GIMI_ALLOW_FETCH`).

### 응답

| Field | 뜻 |
|---|---|
| `verdict` | `PASS` / `FLAG` / `HOLD` / `BLOCK` |
| `risk` | 0~1. Finding들을 합친 값 (0003) |
| `reasons` | Reason code 목록. 센 것부터 |
| `findings` | Detector가 찾은 것 하나하나. `code`, `score`, `location`, `message`, `evidence` |
| `claims` | 보이는 text에 있는 시장 영향 주장의 종류 |
| `source` | Domain, trust tier, HTTPS 여부 |
| `clean_text` | 숨은 text와 injection 문장을 뺀 보이는 text. `BLOCK`이면 `null` |
| `latency_ms` | `total`, `fetch`, `extract`, `detect` |
| `policy_version` | 이 verdict를 만든 rule의 version |

### Verdict 네 개의 뜻

Verdict는 "위험한 정도"가 아니라 **caller가 할 행동**으로 정의한다. 그래야 고객 code가 `if verdict == ...` 네 줄로 끝난다.

- `PASS`: 쓴다.
- `FLAG`: `clean_text`를 쓰고 경고를 남긴다.
- `HOLD`: 사람이나 두 번째 source가 확인할 때까지 trading에 쓰지 않는다.
- `BLOCK`: 버린다. Text를 돌려주지 않는다.

### Reason code

`INJ_`(injection), `HID_`(hidden text), `DOM_`(domain), `MD_`(metadata), `SRC_`(source)로 시작한다. **한 번 내보낸 code의 뜻은 바꾸지 않는다.** 고객이 code별로 처리를 나눠 놓기 때문이다. 뜻이 달라지면 새 code를 만든다.

### Error

모든 error는 같은 모양이다: `{"error": {"code": "rate_limited", "message": "..."}}`. `code`는 program이 읽고 `message`는 사람이 읽는다.

### 그 외 endpoint

- `GET /v1/scans`, `GET /v1/scans/{id}`, `GET /v1/stats`: verdict log와 통계. User key는 자기 것만, admin key는 전부 본다.
- `GET/POST/DELETE /v1/keys`: admin만.
- `POST /v1/demo/scan`: landing page용. Key 없이 쓰고, IP당 분당 10번, 20,000자, fetch 없음.
- `POST /v1/access-requests`: landing page의 신청 form.

## 감수한 것

- Batch endpoint가 없다. Page를 여러 개 보내려면 요청을 여러 번 해야 한다.
- Page 원문을 저장하지 않으므로, 나중에 "그때 그 page"를 다시 볼 수 없다 (0004).

## 다시 볼 때

- 첫 design partner가 batch나 streaming을 요구할 때.
- `/v2`가 필요해지는 변경: field를 지우거나 verdict 뜻을 바꾸는 것. Field 추가는 `/v1` 안에서 한다.
