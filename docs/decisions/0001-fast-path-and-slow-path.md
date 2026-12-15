# 0001. Fast path와 slow path를 어디서 나누는가

- 상태: 결정됨 (2026-12-15)
- 이 결정에 기대는 것: API 모양(0002), detector 추가 순서, 배포 방식

## 왜 이걸 제일 먼저 정하나

gimi는 trading system이 글을 읽기 **직전**에 끼어드는 제품이다. 그래서 "얼마나 잘 잡나"만큼 "얼마나 빨리 답하나"가 중요하다. 느린 검사를 하나라도 기본 경로에 넣으면 모든 요청이 그만큼 느려지고, 나중에 빼기도 어렵다. 그래서 무엇이 기본 경로(fast path)에 들어갈 수 있는지를 먼저 못 박는다.

## 결정

**Fast path** = `engine.scan()` 한 번의 함수 호출. 조건은 세 가지다.

1. Network를 쓰지 않는다 (URL fetch, 외부 API, model 호출 없음).
2. Database를 쓰지 않는다.
3. Rule만 쓴다 (정규식, 문자열 비교, HTML parsing).

**Slow path** = 위 조건을 깨는 모든 것. 지금은 두 가지뿐이고 둘 다 `api.py`에 있다.

- `fetch.py`: caller가 URL만 보냈을 때 page를 대신 가져오기. 기본값은 꺼짐.
- `db.log_scan()`: verdict를 log에 쓰기.

앞으로 model 기반 detector를 넣을 때도 slow path로 넣는다. Fast path가 FLAG나 HOLD를 준 page에만 model을 돌리는 식이다. PASS와 BLOCK은 rule만으로 끝난다.

## 측정한 숫자 (`docs/results.md`)

- Sample page(약 2 KB): engine 시간 median 0.3 ms.
- 실제 기사 모양의 page(HTML 343 KB, 보이는 text 31 KB): median 약 6.6 ms, 처음 한 번은 약 13 ms.

"한 자릿수 millisecond"는 **일반적인 기사 page에서, engine 시간만** 봤을 때 맞는 말이다. Text가 아주 많은 page(279 KB 전체가 text)는 약 26 ms가 걸렸다. Network 왕복, JSON parsing, key 확인, log 쓰기는 이 숫자에 들어 있지 않다.

## 빠르게 만들려고 한 일

Profiling으로 찾은 병목 순서대로 고쳤다. 각각이 왜 느렸는지가 중요하다.

| 병목 | 왜 느렸나 | 고친 방법 |
|---|---|---|
| 모든 element를 Python으로 순회 | element 1,000개당 약 2.5 ms | CSS selector로 후보만 고름 (parser가 C로 처리) |
| `<style>` 안의 rule마다 정규식 12개 | rule이 1,200개면 14,400번 | 문자열을 dict로 쪼개서 조회, 결과를 CSS text 기준으로 cache |
| attribute마다 pattern 검사 | image alt가 400개면 400번 | channel별로 한 문자열로 합쳐서 6번만 |
| 정규식을 긴 text 전체에 실행 | pattern 8개 x text 전체 | trigger 단어가 있을 때만 정규식 실행 (`textnorm.any_in`) |

## 감수한 것

- Rule만 쓰므로 말을 바꾼 공격(paraphrase)은 놓친다. Held-out set에서 공격 10개 중 4개만 막았다.
- 외부 stylesheet나 JavaScript로 숨긴 text는 못 본다. 그걸 보려면 browser로 rendering해야 하고, 그건 수백 ms짜리 slow path다.

## 다시 볼 때

- Model detector를 추가할 때: 어느 verdict에서 model을 부를지, timeout이 나면 어떤 verdict를 줄지.
- 실제 고객 feed에서 p95가 10 ms를 넘을 때.
