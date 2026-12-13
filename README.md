# 낱말 분석기

표준국어대사전을 기준으로 우리말 단어의 짜임(어근, 접사, 합성, 파생)을 나무 그림으로 보여 줍니다.

**https://eple12.github.io/korean-word-analyzer/**

처음 접속할 때 사전(약 36MB)을 내려받고, 분석은 모두 브라우저 안에서 합니다.
입력한 단어는 서버로 보내지 않습니다.

## 판정 방식

- 표제어는 사전의 붙임표(직접 구성 성분)를 그대로 따릅니다.
- 붙임표가 말해 주지 않는 안쪽 구조와 사전에 없는 말은 규칙과 유추로 추정하고 점선으로 표시합니다.
- `사전 100%`는 붙임표대로 나눈 곳, `추정 N%`는 처음 나눈 자리가 맞을 확률입니다. 사전 단어 3만 개를
  모르는 척하고 맞혀 잰 값이라, 지어낸 말에서는 실제보다 높을 수 있습니다. 합성, 파생 판정의 정확도는 아닙니다.
  두 글자처럼 나눌 자리가 하나뿐인 곳에는 숫자를 붙이지 않습니다.
- 통사적, 비통사적 구분은 사전에 없는 정보로, 학교 문법 기준의 자동 판정입니다.
- 시제품이므로 틀릴 수 있습니다. 한계는 [analyzer/README.md](analyzer/README.md)에 있습니다.

## 내 컴퓨터에서 쓰기

Python 3.12 이상이 필요합니다. `docs/stdict.db.gz`의 압축을 풀어 `analyzer/stdict.db`로 두거나,
[표준국어대사전](https://stdict.korean.go.kr)에서 전체 사전 XML을 받아 저장소 최상위에 두고
`python analyzer/build_db.py`를 실행합니다.

```
python analyzer/web.py                # 로컬 웹 화면
python analyzer/analyze.py 해품이꽃   # 터미널
python analyzer/test_analyze.py       # 검사
python analyzer/calibrate.py          # 퍼센트 가중치 다시 맞추기
python analyzer/build_site.py         # docs/ 다시 만들기
```

## 출처와 이용 조건

- 사전 데이터: 국립국어원 [표준국어대사전](https://stdict.korean.go.kr) 전체 내려받기(2026-12-05 생성본).
  [CC BY-SA 2.0 KR](https://creativecommons.org/licenses/by-sa/2.0/kr/).
  `docs/stdict.db.gz`는 필요한 항목만 골라 검색용으로 가공한 것이며 같은 조건을 따릅니다.
- 글꼴: [Galmuri](https://github.com/quiple/galmuri) (SIL OFL)
- 브라우저용 Python: [Pyodide](https://pyodide.org)

국립국어원과 관계없는 개인 프로젝트입니다.
