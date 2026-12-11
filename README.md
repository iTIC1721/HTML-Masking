# Deidentify-HTML

HTML 문서의 레이아웃은 유지하고 글자만 무의미한 글자로 바꾸는 비식별화 도구이다.
Python 3.10 이상에서 표준 라이브러리만으로 동작한다.

## 동작

- 한글은 한글로, 영문은 같은 대소문자이면서 폭이 비슷한 영문으로, 숫자는 숫자로 한 글자씩 바꾼다.
  공백과 문장 부호는 유지하므로 글자 수, 줄바꿈, 표 모양이 원본과 같다.
- 바꿀 글자는 원본 문서에 쓰인 글자 중에서 고른다. 내장 폰트가 서브셋이어도 글자가 깨지지 않는다.
- 본문, `<title>`, `title`·`alt`·`aria-label` 등의 속성, 작성자 메타 정보, HTML 주석을 바꾼다.
- 링크 주소(`<a href>`, `<form action>` 등)는 scheme(`https://`, `mailto:`)과 문서 안 이동(`#id`)을 두고 글자를 바꾼다(`--urls keep`으로 유지).
- 태그 구조, class, id, style, `<script>`, `<style>`, 자원 주소(`src`, `<link href>`)는 바꾸지 않는다.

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

### 가짜 이름(가명 처리)

목록의 사람 이름·조직명을 같은 글자 수의 그럴듯한 가짜 이름으로 바꾸고, 나중에 되돌릴 수 있다.
외부 AI에 문서를 맡길 때 원래 이름을 보내지 않는 용도로 쓴다.

```bash
python deidentify_html.py 보고서.html --people @people.txt --orgs @orgs.txt --text keep \
    --key 비밀키 --mapping-out map.json      # 이름만 가짜로, 나머지 글은 그대로
python deidentify_html.py 답변.txt --restore map.json   # AI 답변의 가짜 이름을 원래 이름으로
```

- [Faker](https://faker.readthedocs.io/)가 설치되어 있으면 사람 이름에 쓰고, 없으면 내장 목록을 쓴다(`pip install faker`).
- 같은 `--key`면 문서와 실행이 달라도 같은 가짜 이름이 된다.
- 조직명은 법인 표기와 업종어(주식회사, 전자, 병원 등)를 유지한다. 법인 표기를 뺀 이름도 세 글자 이상이면 함께 바꾼다.
- `--name-variants`는 성을 뺀 이름, 영문 이름·성 각각도 바꾼다. 흔한 낱말과 겹칠 수 있어 기본으로 꺼 둔다.
- 가짜 이름은 마지막 글자의 받침 종류(받침 없음, ㄹ받침, 그 밖의 받침)를 원래 이름과 맞춰, 뒤에 붙은 조사(이/가, 을/를, 으로/로 등)가 그대로 맞는다. `--numbers consistent`도 숫자를 읽을 때 마지막 소리의 받침 종류를 맞춘다.
- 대응표는 원래 이름을 되찾는 열쇠이므로 공유하지 않는다. 목록에 없는 이름은 찾지 못한다.

### 개인정보 탐지

이름 목록 없이도 형식이 정해진 개인정보를 찾아 형식을 유지한 가짜 값으로 바꾼다.

```bash
python deidentify_html.py 보고서.html --detect all --text keep --mapping-out map.json
```

- 종류: `email`, `phone`(휴대폰·지역번호·+82·대표번호), `rrn`(주민·외국인등록번호), `card`, `bizno`(사업자등록번호), `license`(운전면허번호), `ip`. `all`은 `ip`를 뺀 전부다(버전 번호 1.2.3.4와 겹치기 때문).
- 오탐을 줄이려고 카드번호는 Luhn, 사업자등록번호는 검증번호, 주민등록번호는 생년월일과 성별 자리가 유효할 때만 바꾼다. 2020년 10월 이후 주민등록번호는 뒷자리가 임의번호라 체크섬을 쓰지 않는다.
- 가짜 값은 길이와 구분 기호를 유지하고, 휴대폰 앞자리(010 등)와 이메일 최상위 도메인은 남긴다. 가짜 카드·주민·사업자번호는 검증 규칙을 일부러 어겨 실제 번호와 겹치지 않게 한다.
- 탐지한 값은 실행 결과에 출력하지 않고, 결과에 남은 개수만 알린다(`<script>` 안 등). 남으면 종료 코드 1을 반환한다.
- 대응표와 `--restore`로 되돌릴 수 있다. 계좌번호·여권번호·주소처럼 형식만으로 가려내기 어려운 값은 찾지 않는다.

### 키와 시드

- 견본 변환과 가짜 이름은 원래 값으로 가짜 값을 계산한다. `--key`가 없으면 실행마다 새 비밀 값을 만들어 쓰고 출력하지 않는다.
- 여러 문서·여러 실행에서 같은 결과가 필요하면 추측하기 어려운 `--key`를 쓴다. `--seed`만으로 고정하면 시드를 아는 사람이 결과를 되짚을 수 있어 경고가 출력된다.
- 시드는 실행 결과에 출력하지 않는다.

## 한계

- 자원 주소(`src`, `<link href>`)는 바꾸지 않는다. 개수는 실행 결과에 경고로 표시된다.
- `<script>`가 실행 중에 넣는 글자와 CSS `content` 글자는 바꾸지 않는다. 남은 글자 수는 실행 결과에 경고로 표시된다.
- 그림 안의 글자는 읽지 못한다. 필요하면 `--images placeholder`를 쓴다.
- 태국어·힌디어처럼 모음 기호가 따로 붙는 문자는 기호가 바뀌지 않아 표시가 어색해질 수 있다.
- charset 선언이 없는 Shift_JIS·GB2312·Big5 문서는 `--encoding`을 지정해야 한다.

## 테스트

```bash
python -m unittest discover -s tests -v
```

표준 라이브러리 `unittest`만 사용한다. Faker 관련 테스트는 Faker가 설치되어 있을 때만 실행된다.
GitHub Actions에서 Windows·macOS·Linux와 Python 3.10·3.13, Faker 설치 환경으로 실행한다.

## 라이선스

MIT 라이선스를 따른다. 자세한 내용은 [LICENSE](LICENSE)를 참고한다.
