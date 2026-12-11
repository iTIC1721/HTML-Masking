#!/usr/bin/env python3
"""HTML 문서를 레이아웃은 그대로 두고 내용은 알 수 없게 바꾸는 도구(로렘 입숨 방식).

원문에서 가져오는 것은 어절의 글자 수, 띄어쓰기·문장 부호의 위치, 태그 구조뿐이다.
글은 원문과 무관한 자연스러운 채움 글로 바꾼다. Python 3.10 이상, 표준 라이브러리만 사용한다.

채움 글(--mode lorem, 기본)
- 한글 어절은 같은 음절 수의 채움 어절로 바꾼다. 한자어처럼 보이는 가짜 명사에 받침에 맞는 조사를
  붙이고, 문장 끝(. ? ! 앞)에는 서술어(~합니다 등, --style), 쉼표 앞에는 연결형(~하고 등)을 쓴다.
  원문의 낱말·조사·어미는 남기지 않는다. Korem Ipsum(github.com/sei0/korem-ipsum)의 방식을 참고했다.
- 숫자 바로 뒤의 한글(4건을)은 단위 명사(개, 명, 번 등)로 채운다.
- 영문 낱말은 같은 글자 수의 로렘 입숨 낱말(dolor, amet 등)로 바꾸고 대문자 꼴(첫 글자, 전부)만 맞춘다.
- 숫자는 자릿수만 같은 무작위 숫자로 바꾼다. 날짜(2026-12-10), 시각(14:30), 단위 숫자(12월, 3일)는
  원문과 무관한 유효한 값으로 채운다.
- 그 밖의 문자(일본어, 한자, 키릴 문자 등)는 같은 문자 체계의 글자로 한 글자씩 바꾼다.
- 바꿔 넣는 한글 음절은 문서에 이미 쓰인 음절 중에서 고른다. 내장 글꼴이 일부 글자만 담은 서브셋이어도
  글자가 깨지지 않는다(문서의 한글 음절이 200개 미만이면 확인하지 않는다).
- --mode scramble 은 글자 단위 무작위 치환, --mode mask 는 같은 글자 반복(가가가, xxx)이다.

바꾸는 곳
- 텍스트 노드(인라인 SVG의 <text> 포함), <title>, <textarea>
- 속성: title, alt, aria-label, placeholder 등(--attrs 로 변경), 화면에 보이는 <input>의 value
- <meta name="author|description|keywords|og:*..." content="...">
- 링크 주소(<a href>, <form action> 등): scheme(https://, mailto:)과 문서 안 이동(#id)은 두고 바꾼다.
- 숫자 문자 참조(&#54620; 등). 이름 있는 엔티티(&amp;, &nbsp;)는 유지한다.
- base64 내장 이미지: 같은 크기의 회색 그림으로 바꾼다(--images keep 으로 유지).
- HTML 주석: 지운다(--comments 로 유지·치환 선택).

바꾸지 않는 곳
- 태그 구조, class, id, style 속성(막대 너비 등), 자원 주소(src, <link href>)
- <script>, <style> 안의 내용. 남은 글자 수는 실행 결과에 경고로 표시한다. 스크립트 안의 문자열이
  화면 문구인지 코드가 쓰는 데이터인지 정적으로 구분할 수 없어, 바꾸면 기능이 고장 날 수 있기 때문이다.

사용 예
    python deidentify_html.py 보고서.html                     # 보고서_deid.html 생성
    python deidentify_html.py 보고서.html -o 결과.html
    python deidentify_html.py 문서폴더 -r -o 결과폴더 --anon-names
    python deidentify_html.py 보고서.html --keep "button,nav,.toc"   # 메뉴·버튼 글자 유지
    python deidentify_html.py 보고서.html --keep-words "요약,근거,@ui_words.txt"
    python deidentify_html.py 보고서.html --style plain               # 문장 끝을 ~한다 꼴로
    python deidentify_html.py 보고서.html --check "홍길동,A-1234"      # 남으면 종료 코드 1

목록 인자(--keep, --keep-words, --check, --attrs)는 쉼표로 구분한다.
"@파일" 형식으로 주면 그 파일의 각 줄(또는 쉼표로 구분한 값)을 읽는다.

한계
- 레이아웃을 지키기 위해 어절 길이, 숫자 자릿수, 문장 부호 위치는 원문과 같다. 원본이나 양식을 아는
  사람은 어떤 양식의 문서인지 알아볼 수 있다.
- 영문은 글자 수는 같지만 글자 폭이 달라 비례폭 글꼴에서 줄바꿈이 조금 달라질 수 있다.
- 정식 HTML 파서가 아니라 토크나이저 수준으로 처리한다. 닫는 태그가 생략된 요소는
  p, li, td 등 흔한 경우만 보정하므로, --keep 대상 요소는 닫는 태그가 있어야 정확하다.
- 그림 안의 글자는 읽지 못한다. 외부 이미지는 실행 결과에 표시된 개수를 보고 따로 처리한다.
"""
import argparse
import base64
import codecs
import os
import random
import re
import struct
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------- 상수

VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
        'param', 'source', 'track', 'wbr', 'keygen', 'command', 'basefont', 'frame'}
RAW_KEEP = {'script', 'style'}            # 내용을 바꾸지 않는 요소
RCDATA = {'title', 'textarea'}            # 내용이 글자뿐인 요소(치환)
AUTO_CLOSE = {'p', 'li', 'dt', 'dd', 'option', 'tr', 'td', 'th', 'thead', 'tbody', 'tfoot'}
DEFAULT_ATTRS = ('title,alt,aria-label,aria-description,aria-roledescription,aria-valuetext,'
                 'aria-placeholder,placeholder,label,summary,abbr,'
                 'data-tip,data-tooltip,data-title,data-label,data-print-title,data-original-title')
META_NAMES = {'author', 'description', 'keywords', 'subject', 'creator', 'publisher', 'copyright',
              'owner', 'reply-to', 'designer', 'application-name', 'generator', 'dc.creator',
              'dc.title', 'dc.description', 'og:title', 'og:description', 'og:site_name',
              'og:url', 'twitter:title', 'twitter:description', 'twitter:creator', 'twitter:site'}
# 화면에 보이지 않지만 사람·조직 정보가 들어가기 쉬운 이동용 주소(기본: 치환)
NAV_URL_ATTRS = {('a', 'href'), ('area', 'href'), ('form', 'action'), ('button', 'formaction'),
                 ('input', 'formaction'), ('blockquote', 'cite'), ('q', 'cite'), ('del', 'cite'), ('ins', 'cite')}
# 바꾸면 화면이 깨지는 자원 주소(바꾸지 않고 개수만 보고)
RESOURCE_URL_ATTRS = {'src', 'srcset', 'poster', 'data', 'background'}
URL_SCHEME_RE = re.compile(r'^\s*[a-zA-Z][a-zA-Z0-9+.-]*:(?://)?')
INPUT_TEXT_TYPES = {'', 'text', 'search', 'email', 'tel', 'url', 'button', 'submit', 'reset'}

# 문서에 쓰인 글자가 너무 적을 때 보충하는 글자(KS X 1001 범위의 흔한 음절)
# 영문은 비례폭 글꼴에서 줄바꿈 위치가 바뀌지 않도록 폭이 비슷한 글자끼리 묶는다.
LATIN_WIDTH = {
    'latin-lower-narrow': 'fijlrt',
    'latin-lower-wide': 'mw',
    'latin-lower-normal': 'abcdeghknopqsuvxyz',
    'latin-upper-narrow': 'IJ',
    'latin-upper-wide': 'MW',
    'latin-upper-normal': 'ABCDEFGHKLNOPQRSTUVXYZ',
}
LATIN_GROUP = {c: k for k, chars in LATIN_WIDTH.items() for c in chars}
FALLBACK = {
    **LATIN_WIDTH,
    'digit-ascii': '0123456789',
    'hangul': '가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허고노도로모보소오조초코'
              '토포호구누두루무부수우주추쿠투푸후그느드르므브스으즈츠크트프흐기니디리미비시이지치키티피히',
}
MIN_POOL = 8
MASK = {'hangul': '가', 'latin-lower-normal': 'x', 'latin-lower-narrow': 'i', 'latin-lower-wide': 'm',
        'latin-upper-normal': 'X', 'latin-upper-narrow': 'I', 'latin-upper-wide': 'M', 'digit-ascii': '0'}

TAG_RE = re.compile(r'<(/?)([A-Za-z][^\s/>]*)((?:[^>"\']|"[^"]*"|\'[^\']*\')*)>')
ATTR_RE = re.compile(r'(?P<pre>[\s/]+)(?P<name>[^\s=/>"\']+)'
                     r'(?:(?P<eq>\s*=\s*)(?P<val>"[^"]*"|\'[^\']*\'|[^\s"\'>`=<]+))?')
ENTITY_RE = re.compile(r'&(#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);')
WORD_RE = re.compile(r'\w+')
DATA_URI_RE = re.compile(r'data:[a-z0-9.+-]+/[a-z0-9.+-]+(?:;[^,]*)?,[A-Za-z0-9+/=%._~-]{200,}', re.I)

# ---------------------------------------------------------------- 글자 분류


def char_key(c):
    """치환 풀의 키. None 이면 치환하지 않는 글자(공백, 문장 부호, 기호 등)."""
    o = ord(c)
    if 0xAC00 <= o <= 0xD7A3:
        return 'hangul'
    if c.isdigit():
        return 'digit-ascii' if c.isascii() else 'digit-' + unicodedata.name(c, 'X').split()[0]
    if not c.isalpha():
        return None
    if c.isascii():
        return LATIN_GROUP[c]
    try:
        script = unicodedata.name(c).split()[0]
    except ValueError:
        return None
    case = 'lower' if c.islower() else 'upper' if c.isupper() else ''
    return f'{script}-{case}'




# ---------------------------------------------------------------- 채움 글 생성(--mode lorem)
# Korem Ipsum(github.com/sei0/korem-ipsum, MIT)의 방식을 참고했다. 한자어처럼 보이는 음절을
# 조합해 가짜 명사를 만들고, 받침에 맞는 조사와 문장 끝 서술어를 붙인다. 낱말 목록은 직접 작성했다.
# 원문에서 가져오는 것은 어절의 글자 수와 띄어쓰기·문장 부호 위치뿐이다.

KO_HEAD = ('가감개거검결경계고공과관교구규기내노단대도동마명모문미반발방배변보복부분비사상생서선설성'
           '소수시신실안양연영예완외운원유의이인자재전정제조주지진차참처체초추출통투특판평표하한해행현형화확회효후')
KO_TAIL = ('가각값계과관구권규기단도량력로록료류률면명목물법부비사상서선성세소수순식실안업역용원율의자장적'
           '전점정제지질집차책체축치칙표품학항형화회')
KO_ONE = '값건곳길면방선수안양점축칸판표항틀폭층장몫'
KO_ADV = {1: '더 또 잘 꼭 곧 및 등 각 총 약 즉 단'.split(),
          2: '모두 다시 함께 바로 매우 특히 먼저 이미 아직 항상 다만 또한 주로 각각 서로 이제'.split(),
          3: '그리고 하지만 따라서 그러나 그래서 실제로 대체로 무엇보다'.split()}
KO_COUNTERS = '개명건번회차주장권배점위층호곳쪽편대'
# 받침 종류(other, none, rieul)에 따라 고르는 조사. ㄹ받침은 '으로/로'에서만 받침 없음처럼 '로'를 쓴다.
KO_PARTICLE_1 = [('은', '는', '은'), ('이', '가', '이'), ('을', '를', '을'), ('과', '와', '과'),
                 ('의', '의', '의'), ('에', '에', '에'), ('도', '도', '도'), ('만', '만', '만')]
KO_PARTICLE_2 = [('으로', '로', '로'), ('에서', '에서', '에서'), ('까지', '까지', '까지'), ('부터', '부터', '부터'),
                 ('처럼', '처럼', '처럼'), ('보다', '보다', '보다'), ('에게', '에게', '에게'), ('마다', '마다', '마다')]
KO_ENDINGS = {'formal': ['합니다', '됩니다', '입니다'], 'plain': ['한다', '된다', '이다'], 'polite': ['해요', '돼요']}
KO_CONNECT = ['하고', '하며', '되어', '하여', '해서']
LOREM_WORDS = (
    'lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore et dolore '
    'magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris nisi aliquip ex ea commodo '
    'consequat duis aute irure in reprehenderit voluptate velit esse cillum fugiat nulla pariatur excepteur sint '
    'occaecat cupidatat non proident sunt culpa qui officia deserunt mollit anim id est laborum at vero eos '
    'accusamus iusto odio dignissimos ducimus blanditiis praesentium voluptatum deleniti atque corrupti quos '
    'dolores quas molestias excepturi obcaecati cupiditate provident similique mollitia animi dolorum fuga harum '
    'quidem rerum facilis expedita distinctio nam libero tempore cum soluta nobis eligendi optio cumque nihil '
    'impedit quo minus maxime placeat facere possimus omnis voluptas assumenda repellendus temporibus autem '
    'quibusdam officiis debitis aut necessitatibus saepe eveniet voluptates repudiandae recusandae itaque earum '
    'hic tenetur sapiente delectus reiciendis voluptatibus maiores alias perferendis doloribus asperiores repellat'
).split()
LOREM_BY_LEN = {}
for _w in LOREM_WORDS:
    LOREM_BY_LEN.setdefault(len(_w), []).append(_w)

TOKEN_RE = re.compile(r'[가-힣]+|[A-Za-z]+|[0-9]+')
DATE_YMD_RE = re.compile(r'(?<![0-9])([0-9]{4})([-./])([0-9]{1,2})\2([0-9]{1,2})(?![0-9])')
TIME_RE = re.compile(r'(?<![0-9:])([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?(?![0-9:])')
KO_UNIT_RE = re.compile(r'(?<![0-9])([0-9]{1,4})(년|월|일|시|분|초)(?![가-힣])')
UNIT_RANGE = {'년': None, '월': (1, 12), '일': (1, 28), '시': (0, 23), '분': (0, 59), '초': (0, 59)}
SENTENCE_END = '.?!。'


def final_class(word):
    """마지막 한글 음절의 받침 종류(none, rieul, other). 한글로 끝나지 않으면 None."""
    if not word or not 0xAC00 <= ord(word[-1]) <= 0xD7A3:
        return None
    jong = (ord(word[-1]) - 0xAC00) % 28
    return 'none' if jong == 0 else 'rieul' if jong == 8 else 'other'


def _pick_particle(noun, table, rng):
    trio = rng.choice(table)
    return trio[{'other': 0, 'none': 1, 'rieul': 2}[final_class(noun) or 'none']]


class LoremFiller:
    """원문과 무관한 자연스러운 채움 글로 같은 길이의 글자를 만든다."""

    def __init__(self, rnd, style='formal'):
        self.rnd = rnd
        self.style = style
        self.allowed = None          # 문서 글꼴에 있을 것으로 보는 한글 음절(문서에 쓰인 음절)
        self.banned = set()          # 만들지 않을 낱말: 원문에 쓰인 낱말(우연히 원문이 드러나지 않게)
        self.banned_terms = []       # 들어가면 안 되는 글자열: --check 단어
        self.banned_years = set()    # 원문에 쓰인 연도

    def set_allowed(self, syllables):
        self.allowed = set(syllables) if len(syllables) >= 200 else None

    def _ok(self, word):
        if word in self.banned or any(t in word for t in self.banned_terms):
            return False
        return self.allowed is None or all(c in self.allowed for c in word)

    def _retry(self, make, n):
        for _ in range(40):
            w = make()
            if len(w) == n and self._ok(w):
                return w
        return None

    def noun(self, n):
        r = self.rnd
        if n == 1:
            return r.choice(KO_ONE)
        mid = KO_HEAD + KO_TAIL
        return r.choice(KO_HEAD) + ''.join(r.choice(mid) for _ in range(n - 2)) + r.choice(KO_TAIL)

    def hangul(self, n, before, after):
        """n 음절 어절. before/after 는 붙어 있는 앞·뒤 글자(문맥 판단용)."""
        r = self.rnd
        if before.isdigit():                                  # 4건을, 12개
            def make():
                c = r.choice(KO_COUNTERS)
                if n == 1:
                    return c
                if n == 2:
                    return c + _pick_particle(c, KO_PARTICLE_1, r)
                return c + self.noun(n - 1)
        elif before and not before.isspace() and before.isascii() and before.isalnum():  # PoC를
            def make():
                if n == 1:
                    return r.choice(['을', '를', '이', '가', '은', '는', '의', '에', '도'])
                if n == 2:
                    return r.choice(['에서', '으로', '까지', '처럼', '보다', '에게'])
                return self.plain(n)
        elif after in SENTENCE_END and n >= 3:                # 문장 끝 서술어
            def make():
                end = r.choice(KO_ENDINGS[self.style])
                if n - len(end) < 1:
                    return self.plain(n)
                return self.noun(n - len(end)) + end
        elif after == ',' and n >= 3:                          # 쉼표 앞 연결형
            def make():
                return self.noun(n - 2) + r.choice(KO_CONNECT)
        else:
            def make():
                return self.plain(n)
        return self._retry(make, n)

    def plain(self, n):
        r = self.rnd
        x = r.random()
        if n in KO_ADV and x < (0.35 if n == 1 else 0.2 if n == 2 else 0.08):
            return r.choice(KO_ADV[n])
        if n == 1:
            return r.choice(KO_ONE)
        if n == 2:
            if x < 0.6:
                return self.noun(2)
            stem = self.noun(1)
            return stem + _pick_particle(stem, KO_PARTICLE_1, r)
        if x < 0.75:
            stem = self.noun(n - 1)
            return stem + _pick_particle(stem, KO_PARTICLE_1, r)
        if x < 0.9 and n >= 4:
            stem = self.noun(n - 2)
            return stem + _pick_particle(stem, KO_PARTICLE_2, r)
        return self.noun(n)

    def latin(self, word):
        for _ in range(20):
            w = self._latin(word)
            if self._ok(w) and w.lower() not in self.banned:
                return w
        return w

    def _latin(self, word):
        r = self.rnd
        n = len(word)
        out, left = [], n
        while left > 0:
            take = left if left <= 13 else r.randint(4, 9)
            if left - take in (1, 2, 3) and left > 13:
                take = left - 4
            cands = LOREM_BY_LEN.get(take)
            out.append(r.choice(cands) if cands else ''.join(r.choice('aeiounrstl') for _ in range(take)))
            left -= take
        w = ''.join(out)[:n]
        if word.isupper() and n > 1:
            return w.upper()
        if word[0].isupper():
            return w[0].upper() + w[1:]
        return w

    def digits(self, s):
        r = self.rnd
        first = s[0] != '0' and len(s) > 1
        for _ in range(10):
            d = ''.join(str(r.randint(1 if (i == 0 and first) else 0, 9)) for i in range(len(s)))
            if (d != s or len(s) == 1) and not any(t in d for t in self.banned_terms):
                return d
        return d

    def num_in_range(self, orig, lo, hi):
        """orig 와 자릿수가 같은 lo~hi 의 무작위 값(가능하면)."""
        r = self.rnd
        width = len(orig)
        cands = [v for v in range(lo, hi + 1) if len(str(v)) == width or (orig.startswith('0') and len(str(v)) <= width)]
        v = r.choice(cands) if cands else r.randint(lo, hi)
        return str(v).zfill(width) if orig.startswith('0') else str(v)

    def year(self, orig):
        if len(orig) == 4:
            years = [y for y in range(1980, 2031) if str(y) not in self.banned_years and str(y) != orig]
            return str(self.rnd.choice(years))
        return self.digits(orig)


# ---------------------------------------------------------------- 치환기


class Scrambler:
    """글자를 바꾼다. lorem: 원문과 무관한 자연스러운 채움 글(기본), scramble: 글자 단위 무작위, mask: 같은 글자 반복."""

    def __init__(self, mode, rnd, keep_words=(), style='formal', check_terms=()):
        self.mode = mode
        self.rnd = rnd
        self.collecting = True
        self.seen = {}
        self.pools = {}
        self.changed = 0
        self.keep_re = _alternation(keep_words)
        self.filler = LoremFiller(rnd, style)
        self.filler.banned_terms = [t for t in check_terms if t]
        self.doc_tokens = set()

    # 1차 실행(수집)이 끝난 뒤 호출한다.
    def finalize(self):
        self.collecting = False
        warnings, small = [], []
        for key, chars in self.seen.items():
            pool = sorted(chars)
            if len(pool) < min(MIN_POOL, len(FALLBACK.get(key, ' ' * MIN_POOL))):
                if key in FALLBACK:
                    pool = sorted(set(pool) | set(FALLBACK[key]))
                else:
                    # 위첨자·원 숫자·그리스 문자처럼 드문 글자는 폰트에 없는 글자를 만들지 않도록
                    # 문서에 있던 글자끼리만 섞는다(한 종류뿐이면 그대로 남는다).
                    small.append(f'{key}({"".join(pool)})')
            self.pools[key] = pool
        if small:
            warnings.append('종류가 적은 글자는 문서에 있던 글자끼리만 섞었다: ' + ', '.join(small))
        hangul = self.seen.get('hangul', set())
        self.filler.set_allowed(hangul)
        self.filler.banned = self.doc_tokens
        if self.mode == 'lorem' and hangul and self.filler.allowed is None:
            warnings.append('문서에 쓰인 한글 음절이 적어(200개 미만) 내장 글꼴에 있는지 확인하지 않고 채움 글을 만들었다.')
        return warnings

    def char(self, c):
        key = char_key(c)
        if key is None:
            return c
        if self.collecting:
            self.seen.setdefault(key, set()).add(c)
            return c
        pool = self.pools.get(key) or [c]
        if self.mode == 'mask':
            new = MASK.get(key) if MASK.get(key) in pool else pool[0]
        else:
            new = self.rnd.choice(pool)
        self.changed += 1
        return new

    def word(self, w):
        return ''.join(self.char(c) for c in w)

    # ---- lorem
    def _lorem(self, t):
        f = self.filler
        spans = []      # (시작, 끝, 바꿀 글): 날짜·시각·단위 숫자는 형식에 맞는 무작위 값
        for m in DATE_YMD_RE.finditer(t):
            rep = (f.year(m.group(1)) + m.group(2) + f.num_in_range(m.group(3), 1, 12) + m.group(2)
                   + f.num_in_range(m.group(4), 1, 28))
            spans.append((m.start(), m.end(), rep))
        for m in TIME_RE.finditer(t):
            rep = f.num_in_range(m.group(1), 0, 23) + ':' + f.num_in_range(m.group(2), 0, 59)
            if m.group(3):
                rep += ':' + f.num_in_range(m.group(3), 0, 59)
            spans.append((m.start(), m.end(), rep))
        for m in KO_UNIT_RE.finditer(t):
            rng = UNIT_RANGE[m.group(2)]
            num = f.year(m.group(1)) if rng is None else f.num_in_range(m.group(1), *rng)
            spans.append((m.start(), m.end(), num + m.group(2)))
        spans.sort()
        kept = []
        for sp in spans:                 # 겹치는 구간은 앞의 것만 쓴다
            if not kept or sp[0] >= kept[-1][1]:
                kept.append(sp)
        spans = kept
        out, pos, si = [], 0, 0
        for m in TOKEN_RE.finditer(t):
            while si < len(spans) and spans[si][1] <= m.start():
                s0, s1, rep = spans[si]
                si += 1
                if s0 >= pos:
                    out.append(self._other(t[pos:s0]))
                    out.append(rep)
                    self.changed += s1 - s0
                    pos = s1
            if m.start() < pos:
                continue
            if si < len(spans) and spans[si][0] <= m.start() < spans[si][1]:
                continue
            out.append(self._other(t[pos:m.start()]))
            tok = m.group()
            before = t[m.start() - 1] if m.start() else ''
            after = t[m.end()] if m.end() < len(t) else ''
            c0 = tok[0]
            if '가' <= c0 <= '힣':
                new = f.hangul(len(tok), before, after) or self.word(tok)
            elif c0.isascii() and c0.isalpha():
                new = f.latin(tok)
            elif after == '%' and len(tok) == 3 and before != '.':
                new = '100'
            else:
                new = f.digits(tok)
            out.append(new)
            self.changed += len(tok)
            pos = m.end()
        for s0, s1, rep in spans[si:]:
            if s0 >= pos:
                out.append(self._other(t[pos:s0]))
                out.append(rep)
                self.changed += s1 - s0
                pos = s1
        out.append(self._other(t[pos:]))
        return ''.join(out)

    def _other(self, s):
        """한글·영문·숫자 밖의 글자(일본어, 한자, 키릴 문자 등)는 글자 단위로 바꾼다."""
        return ''.join(self.char(c) if char_key(c) is not None else c for c in s)

    def _core(self, t):
        if self.collecting:
            for c in t:
                self.char(c)
            for m in TOKEN_RE.finditer(t):
                tok = m.group()
                if tok.isdigit():
                    if len(tok) == 4 and tok[:2] in ('19', '20'):
                        self.filler.banned_years.add(tok)
                else:
                    self.doc_tokens.add(tok.lower() if tok.isascii() else tok)
            return t
        if self.mode == 'lorem':
            return self._lorem(t)
        return WORD_RE.sub(lambda m: self.word(m.group()), t)

    def _plain(self, t):
        if self.keep_re is None:
            return self._core(t)
        parts = self.keep_re.split(t)
        return ''.join(p if i % 2 else self._core(p) for i, p in enumerate(parts))

    def text(self, t):
        """엔티티를 보존하며 글자를 치환한다."""
        out, pos = [], 0
        for m in ENTITY_RE.finditer(t):
            out.append(self._plain(t[pos:m.start()]))
            out.append(self._entity(m))
            pos = m.end()
        out.append(self._plain(t[pos:]))
        return ''.join(out)

    def _entity(self, m):
        body = m.group(1)
        if not body.startswith('#'):
            return m.group(0)
        try:
            cp = int(body[2:], 16) if body[1] in 'xX' else int(body[1:])
            c = chr(cp)
        except (ValueError, OverflowError):
            return m.group(0)
        new = self.char(c)
        if new == c:
            return m.group(0)
        return f'&#x{ord(new):X};' if body[1] in 'xX' else f'&#{ord(new)};'


def _alternation(words):
    words = sorted({w for w in words if w}, key=len, reverse=True)
    if not words:
        return None
    return re.compile('(' + '|'.join(re.escape(w) for w in words) + ')')




# ---------------------------------------------------------------- 선택자(--keep)


def parse_selectors(items):
    """'button', '.cls', '#id', 'tag.cls' 형태의 단순 선택자만 지원한다."""
    sels = []
    for it in items:
        m = re.fullmatch(r'([A-Za-z][\w-]*)?((?:\.[\w-]+)*)(#[\w-]+)?((?:\.[\w-]+)*)', it.strip())
        if not m or not it.strip():
            raise SystemExit(f'--keep 선택자를 해석할 수 없다: {it!r} (tag, .class, #id, tag.class 형태만 지원)')
        classes = [c for c in (m.group(2) + m.group(4)).split('.') if c]
        sels.append(((m.group(1) or '').lower(), set(classes), (m.group(3) or '')[1:]))
    return sels


def _attr_value(attrs, name):
    m = re.search(r'(?:^|[\s/])%s\s*=\s*("([^"]*)"|\'([^\']*)\'|([^\s>]+))' % re.escape(name), attrs, re.I)
    if not m:
        return None
    return next(g for g in m.groups()[1:] if g is not None)


def matches(sels, name, attrs):
    if not sels:
        return False
    classes = set((_attr_value(attrs, 'class') or '').split())
    ident = _attr_value(attrs, 'id') or ''
    for tag, cls, idv in sels:
        if (not tag or tag == name) and cls <= classes and (not idv or idv == ident):
            return True
    return False


# ---------------------------------------------------------------- 문서 변환


class Stats:
    def __init__(self):
        self.attrs = 0
        self.comments = 0
        self.images = 0
        self.images_unknown = 0
        self.external_resources = 0
        self.urls = 0
        self.raw_letters = 0
        self.kept_regions = 0


def rewrite_tag(m, sc, opts, stats):
    name = m.group(2).lower()
    attrs = m.group(3)
    meta_text = name == 'meta' and (
        (_attr_value(attrs, 'name') or _attr_value(attrs, 'property') or '').lower() in META_NAMES)
    input_value = name == 'input' and (_attr_value(attrs, 'type') or '').lower() in INPUT_TEXT_TYPES

    def fix(am):
        val = am.group('val')
        an = am.group('name').lower()
        if val is None:
            return am.group(0)
        q = val[0] if val[0] in '"\'' else ''
        inner = val[1:-1] if q else val
        if (name, an) in NAV_URL_ATTRS:
            if opts.urls == 'keep':
                return am.group(0)
            new = scramble_url(inner, sc)
            if new != inner:
                stats.urls += 1
            return am.group('pre') + am.group('name') + am.group('eq') + q + new + q
        if an in RESOURCE_URL_ATTRS or (name == 'link' and an == 'href'):
            if _is_external_url(inner) and not sc.collecting:
                stats.external_resources += 1
            return am.group(0)
        if not (an in opts.attrs or (meta_text and an == 'content') or (input_value and an == 'value')):
            return am.group(0)
        q = val[0] if val[0] in '"\'' else ''
        inner = val[1:-1] if q else val
        new = sc.text(inner)
        if new != inner:
            stats.attrs += 1
        return am.group('pre') + am.group('name') + am.group('eq') + q + new + q

    return '<' + m.group(2) + ATTR_RE.sub(fix, attrs) + '>'


def _is_external_url(u):
    u = u.strip().lower()
    return bool(u) and not u.startswith(('#', 'data:', 'javascript:', 'about:'))


def scramble_url(u, sc):
    """이동용 주소에서 scheme(https://, mailto:)과 문서 안 이동(#id)은 두고 나머지 글자를 바꾼다."""
    if not _is_external_url(u):
        return u
    m = URL_SCHEME_RE.match(u)
    head = m.group(0) if m else ''
    return head + sc.text(u[len(head):])


def transform(s, sc, opts, stats):
    out, pos, n = [], 0, len(s)
    stack = []  # (태그 이름, 유지 여부)

    def keeping():
        return any(k for _, k in stack)

    while pos < n:
        lt = s.find('<', pos)
        if lt < 0:
            lt = n
        if lt > pos:
            seg = s[pos:lt]
            out.append(seg if keeping() else sc.text(seg))
        if lt >= n:
            break

        if s.startswith('<!--', lt):
            end = s.find('-->', lt + 4)
            end = n if end < 0 else end + 3
            block = s[lt:end]
            if opts.comments == 'keep' or keeping():
                out.append(block)
            elif opts.comments == 'remove':
                stats.comments += 1
            else:
                closed = block.endswith('-->') and len(block) >= 7
                inner = block[4:-3] if closed else block[4:]
                out.append('<!--' + sc.text(inner) + ('-->' if closed else ''))
                stats.comments += 1
            pos = end
            continue

        if s.startswith('<![CDATA[', lt):
            end = s.find(']]>', lt)
            end = n if end < 0 else end + 3
            block = s[lt:end]
            out.append(block if keeping() else '<![CDATA[' + sc.text(block[9:-3]) + ']]>')
            pos = end
            continue

        if s[lt + 1:lt + 2] in ('!', '?'):
            end = s.find('>', lt)
            end = n if end < 0 else end + 1
            out.append(s[lt:end])
            pos = end
            continue

        m = TAG_RE.match(s, lt)
        if not m:
            out.append('<')
            pos = lt + 1
            continue

        closing, name, attrs = m.group(1) == '/', m.group(2).lower(), m.group(3)
        pos = m.end()

        if closing:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] == name:
                    del stack[i:]
                    break
            out.append(m.group(0))
            continue

        if name in AUTO_CLOSE and stack and stack[-1][0] == name:
            stack.pop()
        inherited = keeping()
        keep_this = inherited or matches(opts.keep, name, attrs)
        if keep_this and not inherited:
            stats.kept_regions += 1
        out.append(m.group(0) if keep_this else rewrite_tag(m, sc, opts, stats))


        if name in RAW_KEEP or name in RCDATA:
            close = re.compile(r'</%s[\s/>]' % re.escape(name), re.I).search(s, pos)
            cend = close.start() if close else n
            content = s[pos:cend]
            if name in RCDATA and not keep_this:
                content = sc.text(content)
            elif name in RAW_KEEP and not sc.collecting:
                stats.raw_letters += sum(1 for c in content if not c.isascii() and c.isalpha())
            out.append(content)
            pos = cend
            continue

        if name not in VOID and not attrs.rstrip().endswith('/'):
            stack.append((name, keep_this))
    return ''.join(out)


# ---------------------------------------------------------------- 이미지


def image_size(mime, raw):
    try:
        if raw[:8] == b'\x89PNG\r\n\x1a\n':
            return struct.unpack('>II', raw[16:24])
        if raw[:6] in (b'GIF87a', b'GIF89a'):
            return struct.unpack('<HH', raw[6:10])
        if raw[:2] == b'BM':
            w, h = struct.unpack('<ii', raw[18:26])
            return w, abs(h)
        if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
            chunk = raw[12:16]
            if chunk == b'VP8X':
                return 1 + int.from_bytes(raw[24:27], 'little'), 1 + int.from_bytes(raw[27:30], 'little')
            if chunk == b'VP8 ':
                w, h = struct.unpack('<HH', raw[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if chunk == b'VP8L':
                bits = int.from_bytes(raw[21:25], 'little')
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if raw[:2] == b'\xff\xd8':
            i = 2
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                marker = raw[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack('>HH', raw[i + 5:i + 9])
                    return w, h
                if marker in (0xD8, 0x01, 0xFF) or 0xD0 <= marker <= 0xD7:
                    i += 2 if marker != 0xFF else 1
                    continue
                i += 2 + struct.unpack('>H', raw[i + 2:i + 4])[0]
        if 'svg' in mime:
            t = raw.decode('utf-8', 'ignore')
            w = re.search(r'<svg[^>]*\swidth=["\']?([\d.]+)', t)
            h = re.search(r'<svg[^>]*\sheight=["\']?([\d.]+)', t)
            if w and h:
                return round(float(w.group(1))), round(float(h.group(1)))
            vb = re.search(r'viewBox=["\']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', t)
            if vb:
                return round(float(vb.group(1))), round(float(vb.group(2)))
    except (struct.error, IndexError, ValueError):
        pass
    return None


def placeholder_uri(w, h):
    sw = max(1, min(w, h) // 100)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
           f'<rect width="100%" height="100%" fill="#d9d9d9"/>'
           f'<path d="M0 0L{w} {h}M{w} 0L0 {h}" stroke="#bdbdbd" stroke-width="{sw}"/></svg>')
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()


def replace_images(s, stats):
    out, pos = [], 0
    for m in re.finditer(r'data:image/', s, re.I):
        start = m.start()
        if start < pos:
            continue
        prev = s[start - 1] if start else ''
        if prev in '"\'':
            stop = s.find(prev, start)
        elif prev == '(':
            stop = s.find(')', start)
        else:
            stop = re.compile(r'[\s>]').search(s, start)
            stop = stop.start() if stop else -1
        stop = len(s) if stop < 0 else stop
        uri = s[start:stop]
        head, _, data = uri.partition(',')
        mime = head[5:].split(';')[0].lower()
        try:
            if ';base64' in head.lower():
                raw = base64.b64decode(re.sub(r'\s', '', data) + '===')
            else:
                from urllib.parse import unquote_to_bytes
                raw = unquote_to_bytes(data)
        except ValueError:
            raw = b''
        size = image_size(mime, raw)
        if not size or not all(size):
            stats.images_unknown += 1
            size = (300, 150)
        out.append(s[pos:start])
        out.append(placeholder_uri(*size))
        stats.images += 1
        pos = stop
    out.append(s[pos:])
    return ''.join(out)


# ---------------------------------------------------------------- 입출력


def read_html(path, encoding=None):
    b = path.read_bytes()
    if encoding:
        return b.decode(encoding), encoding
    for bom, enc in ((codecs.BOM_UTF8, 'utf-8-sig'), (codecs.BOM_UTF16_LE, 'utf-16'),
                     (codecs.BOM_UTF16_BE, 'utf-16')):
        if b.startswith(bom):
            return b.decode(enc), enc
    m = re.search(rb'<meta[^>]+charset\s*=\s*["\']?\s*([A-Za-z0-9_\-]+)', b[:4096], re.I)
    candidates = ([m.group(1).decode('ascii')] if m else []) + ['utf-8', 'cp949']
    for enc in candidates:
        try:
            return b.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return b.decode('latin-1'), 'latin-1'


def split_list(values):
    items = []
    for v in values or []:
        for part in v.split(','):
            part = part.strip()
            if part.startswith('@'):
                text = Path(part[1:]).read_text(encoding='utf-8-sig')
                items += [x.strip() for line in text.splitlines() for x in line.split(',') if x.strip()]
            elif part:
                items.append(part)
    return items


def collect_inputs(paths, recursive, suffix):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            it = p.rglob('*') if recursive else p.glob('*')
            files += sorted(f for f in it if f.suffix.lower() in ('.html', '.htm')
                            and not f.stem.endswith(suffix))
        elif p.is_file():
            files.append(p)
        else:
            raise SystemExit(f'입력을 찾을 수 없다: {p}')
    return files


def output_path(src, index, args, single):
    if args.output and single and Path(args.output).suffix.lower() in ('.html', '.htm'):
        return Path(args.output)
    out_dir = Path(args.output) if args.output else src.parent
    name = f'deid_{index:03d}{src.suffix}' if args.anon_names else f'{src.stem}{args.suffix}{src.suffix}'
    return out_dir / name


def visible_count(s, term):
    return DATA_URI_RE.sub('', s).count(term)


def process(src, dst, args, seed):
    html, enc = read_html(src, args.encoding)
    stats = Stats()
    if args.images == 'placeholder':
        html = replace_images(html, stats)

    sc = Scrambler(args.mode, random.Random(seed), args.keep_words, args.style, args.check)
    transform(html, sc, args, Stats())          # 1차: 문서에 쓰인 글자 수집
    warnings = sc.finalize()
    result = transform(html, sc, args, stats)   # 2차: 치환

    if args.images == 'keep':
        n_img = len(re.findall(r'data:image/(?!svg)', html, re.I))
        if n_img:
            warnings.append(f'내장 이미지 {n_img}개를 바꾸지 않았다(--images keep).')
    if stats.images_unknown:
        warnings.append(f'크기를 읽지 못한 이미지 {stats.images_unknown}개는 300x150 그림으로 바꿨다.')
    if stats.external_resources:
        warnings.append(f'외부 자원 주소(src, <link href> 등) {stats.external_resources}개는 화면이 깨지지 않도록 '
                        '바꾸지 않았다. 그림이나 주소에 정보가 있으면 따로 확인한다.')
    if stats.urls:
        warnings.append(f'링크 주소(<a href> 등) {stats.urls}개의 글자를 바꿨다(링크는 동작하지 않음, --urls keep 으로 유지).')
    if stats.raw_letters:
        warnings.append(f'<script>/<style> 안의 비ASCII 글자 {stats.raw_letters}자는 바꾸지 않았다(UI 문구, CSS content 등).')

    checks = []
    for term in args.check:
        if term not in [c[0] for c in checks]:
            checks.append((term, visible_count(result, term)))

    if not args.dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(result.encode(enc, errors='xmlcharrefreplace'))

    print(f'\n[{src.name}] -> {dst if not args.dry_run else "(dry-run, 저장 안 함)"}')
    print(f'  인코딩 {enc}, 바꾼 글자 {sc.changed:,}자, 속성 {stats.attrs}개, '
          f'주석 {stats.comments}개, 이미지 {stats.images}개, 유지 영역 {stats.kept_regions}개')
    if len(result) != len(html):
        print(f'  문서 길이 {len(html):,} -> {len(result):,}자(이미지·주석 처리로 달라짐)')
    for w in warnings:
        print('  경고:', w)
    for term, cnt in checks:
        print(f'  확인: "{term}" {cnt}회 남음' + ('' if cnt == 0 else '  <-- 확인 필요'))
    return all(cnt == 0 for _, cnt in checks)


def main(argv=None):
    if sys.version_info < (3, 10):
        raise SystemExit('Python 3.10 이상이 필요하다.')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(
        description='HTML 문서의 레이아웃은 그대로 두고 내용은 알 수 없게 바꾼다(로렘 입숨 방식).',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='자세한 설명은 이 파일 맨 위의 설명을 본다. 목록 인자는 쉼표로 구분하고 "@파일"로 읽을 수 있다.')
    ap.add_argument('inputs', nargs='+', help='HTML 파일 또는 폴더')
    ap.add_argument('-o', '--output', help='결과 파일(입력이 파일 하나일 때) 또는 결과 폴더')
    ap.add_argument('-r', '--recursive', action='store_true', help='폴더의 하위 폴더까지 처리')
    ap.add_argument('--suffix', default='_deid', help='결과 파일 이름 뒤에 붙일 말(기본: _deid)')
    ap.add_argument('--anon-names', action='store_true', help='결과 파일 이름을 deid_001.html 형식으로 바꿈')
    ap.add_argument('--mode', choices=('lorem', 'scramble', 'mask'), default='lorem',
                    help='lorem: 자연스러운 채움 글(기본), scramble: 글자 단위 무작위, mask: 같은 글자 반복(가가가, xxx)')
    ap.add_argument('--style', choices=('formal', 'plain', 'polite'), default='formal',
                    help='lorem 의 문장 끝 서술어: formal(~합니다, 기본), plain(~한다), polite(~해요)')
    ap.add_argument('--seed', type=int, help='난수 시드. 같은 시드면 같은 결과(기본: 매번 무작위, 출력하지 않음)')
    ap.add_argument('--keep', action='append', default=[], metavar='SELECTORS',
                    help='글자를 유지할 요소. 예: "button,nav,.toc,#menu,pre.code"')
    ap.add_argument('--keep-words', action='append', default=[], metavar='WORDS',
                    help='그대로 둘 단어(메뉴 이름 등). 예: "요약,근거,@ui_words.txt"')
    ap.add_argument('--attrs', default=DEFAULT_ATTRS, help='치환할 속성 이름 목록')
    ap.add_argument('--urls', choices=('scramble', 'keep'), default='scramble',
                    help='링크 주소(<a href>, <form action> 등) 처리. scramble: scheme과 #id 이동은 두고 글자를 바꿈(기본)')
    ap.add_argument('--comments', choices=('remove', 'scramble', 'keep'), default='remove',
                    help='HTML 주석 처리(기본: remove)')
    ap.add_argument('--images', choices=('placeholder', 'keep'), default='placeholder',
                    help='base64 내장 이미지: placeholder 는 같은 크기의 회색 그림으로 교체(기본)')
    ap.add_argument('--check', action='append', default=[], metavar='TERMS',
                    help='결과에 남으면 안 되는 단어. 남은 횟수를 보고하고, 남으면 종료 코드 1')
    ap.add_argument('--encoding', help='입력 인코딩 강제 지정(기본: 자동 감지, 같은 인코딩으로 저장)')
    ap.add_argument('--dry-run', action='store_true', help='저장하지 않고 보고서만 출력')
    args = ap.parse_args(argv)

    args.keep = parse_selectors(split_list(args.keep))
    args.keep_words = split_list(args.keep_words)
    args.check = split_list(args.check)
    args.attrs = {a.lower() for a in split_list([args.attrs])}

    files = collect_inputs(args.inputs, args.recursive, args.suffix)
    if not files:
        raise SystemExit('처리할 HTML 파일이 없다.')
    base_seed = args.seed if args.seed is not None else int.from_bytes(os.urandom(4), 'big')

    ok = True
    for i, src in enumerate(files, 1):
        dst = output_path(src, i, args, single=len(files) == 1)
        if dst.resolve() == src.resolve():
            print(f'\n[{src.name}] 건너뜀: 결과 경로가 원본과 같다.')
            ok = False
            continue
        ok &= process(src, dst, args, base_seed + i - 1)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
