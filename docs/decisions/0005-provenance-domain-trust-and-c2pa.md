# 0005. 출처 확인: domain trust가 주 신호, C2PA는 아직 안 함

- 상태: 결정됨 (2026-12-15)
- 이 결정에 기대는 것: lookalike detector, microdata detector의 publisher 검사, pitch 문구

## 결정

1. **출처의 주 신호는 domain이다.** Page가 온 URL의 등록 domain(`reuters.com`)을 trusted source 목록과 비교한다.
2. **C2PA는 v0에서 검사하지 않는다.** 응답의 `source.c2pa`는 항상 `"not_checked"`다. "검사했는데 없었다"와 "검사 안 했다"는 다른 말이라서 field를 남겨뒀다.

## 왜 C2PA가 주 신호가 될 수 없나

2026-12-15에 찾아본 내용이다.

- C2PA(Content Credentials)는 image, video 같은 media file에 서명을 넣는 표준으로 쓰이고 있다.
- C2PA 구현 지침은 text처럼 서명을 file 안에 넣을 수 없는 형식은 manifest를 따로 보관하는 방식을 쓴다고 설명한다. 즉 기사 HTML 안에서 바로 읽을 수 있는 서명이 아니다.
- News 쪽에서는 IPTC가 검증된 publisher 인증서 목록(Verified News Publishers List)을 운영하고, 방송사들이 media에 서명하기 시작한 단계다.

정리하면 gimi가 보는 것(기사 text와 metadata)에는 C2PA 서명이 거의 없다. 없는 걸 기준으로 삼으면 모든 page가 "서명 없음"이 된다. 그래서 있으면 가점인 bonus 신호로만 둔다.

## Domain trust가 하는 일

`src/gimi/data/trusted_sources.json`에 두 tier가 있다.

- `trusted`: 규제기관, 거래소, 통신사.
- `known`: 자리 잡은 언론사.

이 목록으로 세 가지를 한다.

1. **Lookalike 비교**: `reuterz.com`, `xn--...`(Cyrillic 글자), `reuters.com.alerts.example`, `sec-gov.example`.
2. **Publisher 사칭**: Metadata는 Reuters라고 하는데 실제 domain은 다른 곳인 경우. 단, `yahoo.com` 같은 known site가 Reuters 기사를 싣는 건 정상 syndication이라 통과시킨다.
3. **확인 안 된 주장**: 목록에 없는 domain이 시장을 움직일 주장을 하면 FLAG.

## 이 목록에 대해 알아야 할 것

- **시작용 목록이다.** 내가 골랐고, 어느 기관의 승인도 받지 않았다. 고객은 `GIMI_TRUST_FILE`로 자기 목록을 써야 한다.
- Domain이 진짜여도 내용이 진짜라는 뜻은 아니다. 2013년 AP Twitter 계정 hack처럼 **진짜 계정이 거짓말을 올리면 domain trust로는 못 막는다.** 이건 여러 source를 맞춰보는 corroboration이 있어야 하고, v0에는 없다.
- 등록 domain을 뽑을 때 Public Suffix List 전체가 아니라 `co.uk`, `co.kr` 같은 짧은 내장 목록을 쓴다. 드문 suffix에서는 틀릴 수 있다.
- 짧은 이름(`ft`, `sec`, `bbc`)은 다른 ending 비교를 하지 않는다. 관계없는 domain과 너무 자주 겹친다.

## Pitch 문서와 맞출 것

Pitch 문서에는 "cryptographic origin verification (C2PA)"와 "multi-modal cross-market verification"이 지금 되는 기능처럼 적혀 있다. v0에는 둘 다 없다. 대회 제출물이나 고객에게 보여줄 때는 "계획"으로 옮겨야 한다.

## 다시 볼 때

- 기사 text에 서명을 붙이는 publisher가 실제로 생길 때.
- Corroboration(같은 주장을 독립된 trusted source 몇 곳이 했는지)을 설계할 때. 이건 새 ADR이다.
- Public Suffix List 전체를 넣을 때.

## 참고한 자료

- C2PA Implementation Guidance: https://c2pa.org/specifications/specifications/2.2/guidance/Guidance.html
- IPTC, media provenance 도입 방법: https://iptc.org/media-provenance/how-do-i-implement/
- IPTC Verified News Publishers: https://www.iptc.org/news/iptc-c2pa-verified-news-publishers
