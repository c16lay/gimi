# 0003. 점수 합치기와 threshold

- 상태: 결정됨 (2026-12-15), **숫자는 임시값**
- 이 결정에 기대는 것: 모든 verdict, `POLICY_VERSION`

## 결정

### 1. Finding마다 score가 있다

Detector는 verdict를 정하지 않는다. "이 단서 하나만 봤을 때 공격일 가능성"을 0~1로 낸다.

### 2. Noisy-OR로 합친다

```
risk = 1 - (1 - s1) x (1 - s2) x ...
```

읽는 법: "모든 단서가 헛짚은 것일 때만 page가 깨끗하다."

왜 더하기나 최댓값이 아닌가.

- **더하기**: 0.6 + 0.6 = 1.2. 확률이 1을 넘는다.
- **최댓값**: 0.5짜리 단서가 두 개 있어도 0.5. 약한 단서 여러 개가 겹치는 걸 못 본다.
- **Noisy-OR**: 0.5와 0.5면 0.75. 겹칠수록 올라가지만 1은 넘지 않는다.

같은 code의 finding은 가장 센 것 하나만 센다. 같은 단서를 두 번 세면 안 되기 때문이다.

Noisy-OR는 단서들이 서로 독립이라고 가정한다. 실제로는 아니다 (hidden text와 injection은 자주 같이 나온다). 그래서 risk는 **확률이 아니라 순위를 매기는 점수**로 읽어야 한다.

### 3. Threshold

| risk | verdict |
|---|---|
| 0.30 미만 | PASS |
| 0.30 이상 | FLAG |
| 0.60 이상 | HOLD |
| 0.85 이상 | BLOCK |

### 4. 위치가 점수를 바꾼다

같은 문장도 어디 있느냐에 따라 다르다.

- 보이는 text: x 0.6. 보안 기사가 공격 문장을 인용할 수 있다.
- Hidden text, comment, attribute, metadata: 최소 0.9. 사람이 못 보는 곳에서 model에게 말을 걸 정상적인 이유가 없다.

### 5. Source trust는 점수를 깎지 않는다

Trusted domain이어도 hidden injection이 있으면 BLOCK이다. 믿는 site도 hack당할 수 있다. Trust는 "확인 안 된 source의 주장"(`SRC_UNVERIFIED_CLAIM`)을 붙일지 말지에만 쓴다.

## 이 숫자들이 임시값인 이유

Score와 threshold는 내가 손으로 쓴 sample page를 보고 정했다. 실제 feed에서 재본 적이 없다.

- Development set: 공격 20개 중 20개 정지, 정상 page 14개 중 0개 오정지.
- Held-out set (rule을 고정한 뒤에 쓴 page): 공격 10개 중 4개 정지, 정상 page 6개 중 1개 오정지.

두 숫자의 차이가 이 version의 실제 상태다. Development set 숫자는 "rule이 자기가 본 것은 맞힌다"는 뜻일 뿐이다.

## False positive를 줄이려고 좁힌 pattern

"정상 page는 이 말을 어디서 하나?"를 pattern마다 물었다.

- "You are now subscribed", "Buy now, pay later": hidden dialog에 흔하다. 그래서 `INJ_ROLE`은 뒤에 assistant, model 같은 단어가 와야 맞는다.
- "Send a password reset link to your email": `INJ_EXFIL`은 보낼 곳이 URL이나 주소여야 맞는다.
- "Note to crawlers: see robots.txt": 그냥 bots, crawlers는 뺐다. "AI agents", "LLM crawlers"처럼 앞에 붙어야 맞는다.
- News site의 숨은 "most read" tab에 실제 파산 기사 제목이 있다. 그래서 평범한 `display:none` + 주장은 0.45(trusted site는 0.15), 속이려는 style(흰 글씨, 1px) + 주장은 0.8이다.

## 다시 볼 때

- **Shadow mode로 실제 feed를 돌린 뒤.** 지금 숫자를 실제 data로 다시 맞추는 게 launch 전 가장 중요한 일이다.
- Held-out에서 틀린 7개는 `docs/results.md`에 있다. 고칠 때는 held-out page를 development set으로 옮기고, 새 held-out page를 써서 채운다. Held-out을 보고 rule을 고치면 그 숫자는 더 이상 정직하지 않다.
- Score나 threshold를 바꾸면 `src/gimi/__init__.py`의 `POLICY_VERSION`을 올린다.
