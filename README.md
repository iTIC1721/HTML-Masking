<div align="center">

# Deidentify-HTML

**HTML 문서의 레이아웃은 그대로, 내용은 단계별로 감추는 비식별화 도구**

[![test](https://github.com/iTIC1721/Deidentify-HTML/actions/workflows/test.yml/badge.svg)](https://github.com/iTIC1721/Deidentify-HTML/actions/workflows/test.yml) ![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white) ![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

보고서나 대시보드 같은 HTML 문서를 외부에 보여 주거나 견본으로 쓸 때, 화면 구성은 그대로 두고 내용만 감춘다.
파일 하나(`deidentify_html.py`)로 동작하며 Python 표준 라이브러리만 사용한다.

| 원문 | 1단계 · 그럴듯하게 |
| :---: | :---: |
| ![원문](docs/images/sample_report.png) | ![1단계](docs/images/level1.png) |
| **2단계 · 로렘 입숨 (기본)** | **3단계 · 완전 무작위** |
| ![2단계](docs/images/level2.png) | ![3단계](docs/images/level3.png) |

<sub>예시 문서와 결과는 [`examples/`](examples)에 있다. 이름·연락처는 모두 가상의 값이다.</sub>

## 한눈에 보기

| 단&#8288;계 | 바뀌는 것 | 남는 것 | 쓰임새 | 되돌리기 |
| :---: | --- | --- | --- | :---: |
| **1** | 이름·조직명(목록), 개인정보(탐지), 날짜, 숫자 | 그 밖의 글 전부 | 외부 AI·협력사에 내용을 맡길 때 | 이름·개인정보 가능 |
| **2** | 모든 글 → 자연스러운 채움 글 | 어절 길이, 띄어쓰기, 문장 부호, 태그 구조 | 화면 시안·발표 자료·버그 보고 | 불가 |
| **3** | 모든 글 → 무작위 글자 | 어절 길이, 띄어쓰기, 문장 부호, 태그 구조 | 내용이 전혀 읽히면 안 될 때 | 불가 |

모든 단계에서 링크 주소, 내장 이미지(같은 크기의 회색 그림), HTML 주석(삭제), 작성자 메타 정보도 처리한다.

## 빠른 시작

```bash
git clone https://github.com/iTIC1721/Deidentify-HTML.git
cd Deidentify-HTML

python deidentify_html.py 보고서.html              # 2단계 → 보고서_deid.html
python deidentify_html.py 보고서.html --level 3    # 3단계
python deidentify_html.py 보고서.html --level 1 --people "홍길동,김철수"   # 1단계
```

폴더째 처리하려면 `python deidentify_html.py 문서폴더 -r -o 결과폴더 --anon-names`를 쓴다.

## 단계별 설명

### 1단계 · 그럴듯하게

글은 원문 그대로 두고, 사람·조직을 알아볼 수 있는 값만 같은 형식의 가짜 값으로 바꾼다.

- **이름·조직명**: `--people`, `--orgs` 목록의 이름을 같은 글자 수의 가짜 이름으로 바꾼다. 마지막 글자의 받침 종류를 맞춰 뒤의 조사(`이/가`, `을/를`)가 그대로 맞는다. [Faker](https://faker.readthedocs.io/)가 설치되어 있으면 쓴다.
- **개인정보 탐지**(기본 켬): 이메일, 전화번호, 주민·외국인등록번호, 카드번호, 사업자등록번호, 운전면허번호를 찾아 바꾼다. 검증 규칙으로 오탐을 줄이고, 가짜 번호는 실제 번호와 겹치지 않게 만든다.
- **날짜·숫자**(기본 켬): 날짜를 모두 같은 날수만큼 옮기고(요일 유지), 같은 숫자는 같은 가짜 숫자로 바꾼다.
- **되돌리기**: `--mapping-out`으로 대응표를 저장하면 `--restore`로 이름·개인정보를 원래대로 돌린다.

```bash
python deidentify_html.py 보고서.html --level 1 --people @people.txt --orgs @orgs.txt \
    --key 비밀키 --mapping-out map.json
python deidentify_html.py AI답변.txt --restore map.json
```

> [!WARNING]
> 1단계는 목록에 없는 이름을 찾지 못하며, 나머지 글은 원문 그대로 남는다. 이름이 하나도 바뀌지 않으면 실행 결과에 경고가 나온다. 대응표는 원래 값을 되찾는 열쇠이므로 공유하지 않는다.

<details>
<summary>1단계 옵션</summary>

| 옵션 | 설명 |
| --- | --- |
| `--people`, `--orgs` | 사람 이름·조직명 목록(쉼표 구분, `@파일`로 읽기) |
| `--name-variants` | 성을 뺀 이름, 영문 이름·성 각각도 바꾼다(흔한 낱말과 겹칠 수 있어 기본 꺼짐) |
| `--detect TYPES` | `email`, `phone`, `rrn`, `card`, `bizno`, `license`, `ip`. 기본 `all`(ip 제외), `none`은 끔 |
| `--no-shift-dates`, `--no-keep-weekday`, `--no-md-dates` | 날짜 이동, 요일 유지, 짧은 날짜(`12/10`) 처리를 끈다 |
| `--date-shift-range LO:HI` | 이동 날수를 고를 범위(기본 `-365:365`) |
| `--numbers keep\|consistent\|scale` | 숫자 유지 / 같은 숫자는 같은 가짜 숫자(기본) / 같은 배율(비율 유지, 숫자 하나로 배율이 드러남) |
| `--key` | 같은 키면 문서·실행이 달라도 같은 가짜 값을 쓴다(없으면 실행마다 새 비밀 값) |
| `--mapping-out`, `--restore` | 대응표 저장, 가짜 값을 원래 값으로 되돌리기 |

</details>

### 2단계 · 로렘 입숨 (기본)

원문과 무관한, 얼핏 보면 자연스러운 한국어 채움 글로 바꾼다.

- 한자어처럼 보이는 가짜 명사에 받침에 맞는 조사를 붙이고, 문장 끝에는 서술어(`~합니다`), 쉼표 앞에는 연결형(`~하고`), 숫자 뒤에는 단위 명사(`개`, `명`)를 쓴다.
- 영문은 로렘 입숨 낱말로, 날짜·시각은 원문과 무관한 유효한 값으로 채운다.
- 원문의 낱말·연도는 우연히라도 다시 만들지 않는다. 바꿔 넣는 한글은 문서에 이미 쓰인 음절에서 골라 내장 글꼴이 깨지지 않는다.
- `--style plain`이면 `~한다`, `--style polite`이면 `~해요`로 끝맺는다.

생성 방식은 [Korem Ipsum](https://github.com/sei0/korem-ipsum)(MIT)을 참고했고, 낱말 목록은 직접 작성했다.

### 3단계 · 완전 무작위

글자 하나하나를 같은 문자 체계의 무작위 글자로 바꾼다. 영문은 폭이 비슷한 글자(좁은 `i`·`l`, 넓은 `m`·`w`)끼리 바꿔 줄바꿈을 유지한다. `--mask`를 주면 같은 글자를 반복한다(`가가가`, `xxx`).

## 공통 옵션

| 옵션 | 설명 |
| --- | --- |
| `--level 1\|2\|3` | 단계(기본 2) |
| `-o`, `-r`, `--anon-names` | 결과 경로, 하위 폴더 처리, 결과 파일 이름을 `deid_001.html` 꼴로 |
| `--keep "button,nav,.toc"` | 지정한 요소의 글자를 유지한다(메뉴·버튼 등) |
| `--keep-words "요약,근거"` | 지정한 단어를 유지한다 |
| `--check "홍길동,A-1234"` | 결과에 남은 횟수를 보고하고, 남으면 종료 코드 1을 반환한다 |
| `--images keep`, `--comments keep`, `--urls keep` | 내장 이미지·주석·링크 주소를 유지한다 |
| `--encoding shift_jis` | 입력 인코딩을 지정한다(기본: 자동 감지, 같은 인코딩으로 저장) |
| `--seed 123` | 같은 결과를 다시 만든다(기본: 매번 무작위, 시드는 출력하지 않음) |
| `--dry-run` | 저장하지 않고 실행 결과만 본다 |

전체 목록은 `python deidentify_html.py --help`로 확인한다.

## 바꾸지 않는 것과 한계

- 태그 구조, class, id, style 속성(막대 너비 등), 자원 주소(`src`, `<link href>`), `<script>`·`<style>` 안의 내용은 바꾸지 않는다. 남은 글자 수는 실행 결과에 경고로 표시된다.
- 레이아웃을 지키기 위해 어절 길이, 숫자 자릿수, 문장 부호 위치는 원문과 같다. 원본이나 양식을 아는 사람은 어떤 양식의 문서인지 알아볼 수 있다.

<details>
<summary>그 밖의 한계</summary>

- 2단계의 영문은 글자 수는 같지만 글자 폭이 달라 비례폭 글꼴에서 줄바꿈이 조금 달라질 수 있다.
- 그림 안의 글자는 읽지 못한다(내장 이미지는 회색 그림으로 바꾼다).
- 1단계에서 옮긴 날짜와 바꾼 숫자는 대응표에 들어가지 않아 되돌아오지 않는다.
- 태국어·힌디어처럼 모음 기호가 따로 붙는 문자, 분해된 한글(NFD)은 제대로 처리하지 못한다.
- charset 선언이 없는 Shift_JIS·GB2312·Big5 문서는 `--encoding`을 지정해야 한다.
- 정식 HTML 파서가 아니라 토크나이저 수준으로 처리한다. `--keep` 대상 요소는 닫는 태그가 있어야 정확하다.

</details>

## 개발

```bash
python -m unittest discover -s tests -v
```

테스트는 표준 라이브러리 `unittest`만 사용하며, GitHub Actions에서 Windows·macOS·Linux와 Python 3.10·3.13, Faker 설치 환경으로 실행한다.
README의 예시 이미지는 `examples/sample_report.html`을 각 단계로 바꾼 결과를 캡처한 것이다.

## 라이선스

[MIT](LICENSE)
