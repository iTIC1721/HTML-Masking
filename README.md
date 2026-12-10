# Deidentify-HTML

HTML 문서의 레이아웃은 유지하고 글자만 무의미한 글자로 바꾸는 비식별화 도구이다.
Python 3.9 이상에서 표준 라이브러리만으로 동작한다.

## 동작

- 한글은 한글로, 영문은 같은 대소문자이면서 폭이 비슷한 영문으로, 숫자는 숫자로 한 글자씩 바꾼다.
  공백과 문장 부호는 유지하므로 글자 수, 줄바꿈, 표 모양이 원본과 같다.
- 바꿀 글자는 원본 문서에 쓰인 글자 중에서 고른다. 내장 폰트가 서브셋이어도 글자가 깨지지 않는다.
- 본문, `<title>`, `title`·`alt`·`aria-label` 등의 속성, 작성자 메타 정보, HTML 주석을 바꾼다.
- 태그 구조, class, id, style, `<script>`, `<style>`은 바꾸지 않는다.

## 사용법

```bash
python deidentify_html.py 보고서.html                     # 보고서_deid.html 생성
python deidentify_html.py 보고서.html -o 결과.html
python deidentify_html.py 문서폴더 -r -o 결과폴더 --anon-names
```

주요 옵션은 다음과 같다. 전체 목록은 `python deidentify_html.py --help`로 확인한다.

| 옵션 | 설명 |
| --- | --- |
| `--keep "button,nav,.toc"` | 지정한 요소의 글자를 유지한다 |
| `--keep-words "요약,근거"` | 지정한 단어를 유지한다 |
| `--only-terms @names.txt` | 목록의 단어만 바꾸고 나머지는 유지한다 |
| `--keep-classes digit` | 숫자 등 특정 문자 분류를 유지한다 |
| `--consistent` | 같은 단어를 같은 가짜 단어로 바꾼다 |
| `--images placeholder` | 내장 이미지를 같은 크기의 회색 그림으로 바꾼다 |
| `--check "홍길동,A-1234"` | 결과에 남은 횟수를 보고하고, 남으면 종료 코드 1을 반환한다 |
| `--encoding shift_jis` | 입력 인코딩을 지정한다(기본: 자동 감지) |

### 견본 변환

진짜처럼 읽히는 데모·견본 문서를 만들 때 쓴다. 날짜 간격과 숫자 관계가 남으므로 강한 비식별화가 아니다.

```bash
python deidentify_html.py 보고서.html --sample              # 날짜 이동 + 같은 숫자는 같은 가짜 숫자로
python deidentify_html.py 보고서.html --sample --md-dates   # 12/10 같은 짧은 날짜도 이동
python deidentify_html.py 폴더 -r --sample --key 비밀키     # 같은 키면 문서·실행이 달라도 같은 변환
```

- 날짜는 모두 같은 날수만큼 옮긴다(`--date-shift-range`, `--keep-weekday`로 범위와 요일 유지를 정한다).
- 숫자는 `--numbers consistent`(기본 견본값) 또는 `--numbers scale`(비율 유지, 숫자 하나로 배율이 드러남)로 바꾼다.
- 퍼센트와 시각은 그대로 두고, 영문이 붙은 번호(V12 등)는 일반 치환을 따른다.
- `consistent`는 비율을 지키지 않으므로 그래프 막대 길이와 본문 숫자가 맞지 않게 된다.

## 한계

- `<script>`가 실행 중에 넣는 글자와 CSS `content` 글자는 바꾸지 않는다. 남은 글자 수는 실행 결과에 경고로 표시된다.
- 그림 안의 글자는 읽지 못한다. 필요하면 `--images placeholder`를 쓴다.
- 태국어·힌디어처럼 모음 기호가 따로 붙는 문자는 기호가 바뀌지 않아 표시가 어색해질 수 있다.
- charset 선언이 없는 Shift_JIS·GB2312·Big5 문서는 `--encoding`을 지정해야 한다.

## 라이선스

MIT 라이선스를 따른다. 자세한 내용은 [LICENSE](LICENSE)를 참고한다.
