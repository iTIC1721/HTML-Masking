#!/usr/bin/env python3
"""HTML 문서의 레이아웃은 그대로 두고 내용을 바꾸는 비식별화 도구.

  --level 1  원문은 두고 이름·개인정보·날짜·숫자만 같은 형식의 가짜 값으로 바꾼다.
  --level 2  원문과 무관한 자연스러운 채움 글로 바꾼다(기본).
  --level 3  글자 단위로 무작위 글자로 바꾼다.

Python 3.10 이상, 표준 라이브러리만 사용한다. 사용법은 python deidentify_html.py --help 로 본다.
자세한 설명: https://github.com/iTIC1721/Deidentify-HTML
"""
import argparse
import base64
import codecs
import datetime
import hashlib
import hmac
import json
import os
import random
import re
import secrets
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




# ---------------------------------------------------------------- 2단계: 채움 글 생성
# Korem Ipsum(github.com/sei0/korem-ipsum, MIT)의 방식을 참고했다. 문장의 대부분을 실제 문장 틀
# (서술어, 꾸밈말, 조사)로 채우고 명사 자리에만 무관한 낱말을 넣는다. 어절마다 문장 안 역할(주제어,
# 목적어, 꾸밈말, 연결형, 서술어)을 정하고, 표 칸·제목처럼 문장이 아닌 글은 조사 없는 명사구로 채운다.
# 원문에서 가져오는 것은 어절의 글자 수와 띄어쓰기·문장 부호 위치뿐이다. 낱말 목록은 직접 작성했다.

KO_COUNTERS = '개명건번회차주장권배점위층호곳쪽편대'
# 받침 종류(other, none, rieul)에 따라 고르는 조사. ㄹ받침은 '으로/로'에서만 받침 없음처럼 '로'를 쓴다.
KO_PARTICLE_1 = [('은', '는', '은'), ('이', '가', '이'), ('을', '를', '을'), ('과', '와', '과'),
                 ('의', '의', '의'), ('에', '에', '에'), ('도', '도', '도'), ('만', '만', '만')]
KO_PARTICLE_2 = [('으로', '로', '로'), ('에서', '에서', '에서'), ('까지', '까지', '까지'), ('부터', '부터', '부터'),
                 ('처럼', '처럼', '처럼'), ('보다', '보다', '보다'), ('에게', '에게', '에게'), ('마다', '마다', '마다')]
CASES = {'topic': ('은', '는', '은'), 'subj': ('이', '가', '이'), 'obj': ('을', '를', '을'),
         'with': ('과', '와', '과'), 'gen': ('의', '의', '의'), 'loc': ('에', '에', '에'), 'also': ('도', '도', '도'),
         'loc2': ('에서', '에서', '에서'), 'dir': ('으로', '로', '로'), 'from': ('부터', '부터', '부터'),
         'to': ('까지', '까지', '까지')}

# 낱말 목록(직접 작성). 업무·기술 문서에 흔한 일반 낱말이며, 원문과는 무관하게 무작위로 고른다.
KO_NOUNS = (
    '일 것 수 점 값 안 때 곳 면 표 '
    '설정 기능 화면 결과 기준 항목 구조 요소 과정 방식 범위 단계 영역 정보 자료 목록 계획 일정 목표 품질 '
    '성능 속도 비용 효율 옵션 모듈 버전 파일 폴더 계정 권한 메뉴 버튼 양식 문서 검색 조건 순서 상태 기록 '
    '이력 알림 연결 환경 정책 규칙 형식 표시 입력 출력 요청 응답 서버 장치 도구 작업 업무 회의 부서 조직 '
    '고객 제품 상품 주문 배송 재고 매출 예산 지표 통계 기간 주기 대상 내용 영향 효과 방법 기술 '
    '사용자 관리자 데이터 서비스 시스템 프로그램 이용자 결과물 기본값 설정값 작업량 처리량 사용량 정확도 '
    '안정성 효율성 접근성 호환성 신뢰성 확장성 일관성 가용성 완성도 만족도 참여율 전환율 응답률 진행률 '
    '템플릿 플랫폼 콘텐츠 리포트 이벤트 메시지 대시보드 프로세스 카테고리 네트워크 우선순위 체크리스트'
).split()
KO_NOUN_SUFFIX = '값율량화별용표안'
# 하다·되다가 모두 붙는 낱말(동작)과 하다만 붙는 낱말(상태)
KO_VERBAL = ('설정 확인 적용 변경 진행 반영 검토 개선 제공 지원 관리 처리 완료 준비 점검 분석 정리 공유 요청 '
             '수정 추가 등록 저장 연동 측정 배포 운영 구성 선택 활용 유지 보완 조정 검증 실행 비교 정의 표시 '
             '입력 생성 활성화 최적화 자동화 표준화 단순화 고도화 시각화 안정화').split()
KO_STATIVE = '필요 중요 가능 적합 유용 충분 명확 간단 다양 동일 원활'.split()
KO_ADVERBS = ('더 또 잘 꼭 곧 다 각 즉 모두 다시 함께 바로 매우 특히 먼저 이미 아직 항상 주로 각각 서로 이제 직접 '
              '자주 쉽게 즉시 충분히 정확히 간단히 빠르게 실제로 대체로 자동으로 별도로 효과적으로 지속적으로 '
              '안정적으로 일반적으로 순차적으로').split()
KO_CONJ = '즉 또한 다만 특히 한편 결국 물론 그리고 하지만 그러나 따라서 그래서 게다가 실제로 반면에 더욱이 그럼에도'.split()
KO_DETERMINERS = '각 모든 기존 주요 전체 해당 일부 새로운 다양한 추가적인'.split()
KO_FINAL = {   # 말투별 서술어 어미(앞에 동작 낱말이 붙음)와 단독 서술어
    'formal': {'do': ['합니다', '했습니다', '하였습니다'], 'be': ['됩니다', '됐습니다', '되었습니다'],
               'alone': ['있습니다', '없습니다', '같습니다', '많습니다', '합니다', '됩니다'],
               'can': '있습니다', 'must': '합니다'},
    'plain': {'do': ['한다', '했다', '하였다'], 'be': ['된다', '됐다', '되었다'],
              'alone': ['있다', '없다', '같다', '많다', '한다', '된다'], 'can': '있다', 'must': '한다'},
    'polite': {'do': ['해요', '했어요'], 'be': ['돼요', '됐어요'],
               'alone': ['있어요', '없어요', '같아요', '많아요', '해요', '돼요'], 'can': '있어요', 'must': '해요'},
}
KO_CONNECT = ['하고', '하며', '하여', '하면', '해서', '하지만', '하므로', '하도록', '했지만']
KO_CONNECT_BE = ['되어', '되며', '되면', '되고', '되도록', '되지만']
# 문장 안에서 다음 어절의 역할을 고르는 확률(Korem Ipsum의 문장 틀을 역할 단위로 나눈 것)
ROLE_NEXT = {
    'start': [('conj', .15), ('topic', .4), ('subj', .2), ('adn', .15), ('adv', .1)],
    'conj': [('topic', .5), ('subj', .3), ('adn', .2)],
    'topic': [('obj', .3), ('loc', .2), ('adn', .2), ('adv', .15), ('gen', .15)],
    'subj': [('obj', .3), ('loc', .2), ('adn', .2), ('adv', .15), ('gen', .15)],
    'obj': [('adv', .2), ('adn', .3), ('loc', .2), ('subj', .2), ('with', .1)],
    'loc': [('obj', .35), ('adn', .3), ('adv', .15), ('subj', .2)],
    'adv': [('obj', .3), ('adn', .35), ('loc', .2), ('subj', .15)],
    'adn': [('topic', .2), ('subj', .25), ('obj', .35), ('loc', .2)],
    'gen': [('obj', .4), ('subj', .3), ('loc', .3)],
    'with': [('obj', .4), ('subj', .3), ('adn', .3)],
    'conn': [('topic', .2), ('subj', .3), ('obj', .3), ('adv', .2)],
}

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


def _is_end(c):
    """문장 끝 부호인지. 빈 문자열(글 조각의 끝)은 문장 끝으로 보지 않는다."""
    return bool(c) and c in SENTENCE_END


def final_class(word):
    """마지막 한글 음절의 받침 종류(none, rieul, other). 한글로 끝나지 않으면 None."""
    if not word or not 0xAC00 <= ord(word[-1]) <= 0xD7A3:
        return None
    jong = (ord(word[-1]) - 0xAC00) % 28
    return 'none' if jong == 0 else 'rieul' if jong == 8 else 'other'


def _pick_particle(noun, table, rng):
    trio = rng.choice(table)
    return trio[{'other': 0, 'none': 1, 'rieul': 2}[final_class(noun) or 'none']]


def _attach(noun, trio):
    return noun + trio[{'other': 0, 'none': 1, 'rieul': 2}[final_class(noun) or 'none']]


def _by_len(words):
    out = {}
    for w in words:
        out.setdefault(len(w), []).append(w)
    return out


NOUNS_BY_LEN = _by_len(KO_NOUNS)
VERBAL_BY_LEN = _by_len(KO_VERBAL)
STATIVE_BY_LEN = _by_len(KO_STATIVE)
ADV_BY_LEN = _by_len(KO_ADVERBS)
CONJ_BY_LEN = _by_len(KO_CONJ)
DET_BY_LEN = _by_len(KO_DETERMINERS)


def plan_roles(lengths, afters, rng, can_len=4):
    """한 글 조각의 한글 어절마다 역할을 정한다. 문장 끝은 서술어, 쉼표 앞은 연결형, 그 밖은 역할 사슬로."""
    roles = [None] * len(lengths)
    prose = any(_is_end(a) for a in afters) or len(lengths) >= 10
    if not prose:                                   # 표 칸·제목·라벨: 조사 없는 명사구
        return ['label'] * len(lengths)
    prev = 'start'
    i = 0
    while i < len(lengths):
        if _is_end(afters[i]):
            roles[i] = 'final'
            # 마지막 세 어절이 [x, 1, 4] 꼴이면 '~할 수 있습니다'
            if (i >= 2 and roles[i - 1] != 'final' and lengths[i - 1] == 1 and lengths[i] == can_len
                    and lengths[i - 2] >= 3 and rng.random() < 0.7):
                roles[i - 2], roles[i - 1], roles[i] = 'can_adn', 'su', 'can'
            prev = 'start'
        elif afters[i] == ',':
            roles[i] = 'conn'
            prev = 'conn'
        elif afters[i] == ':':
            roles[i] = 'label'
        else:
            choices = ROLE_NEXT.get(prev, ROLE_NEXT['start'])
            x, acc = rng.random(), 0.0
            for role, p in choices:
                acc += p
                if x <= acc:
                    break
            roles[i] = role
            prev = role
        i += 1
    return roles


class LoremFiller:
    """원문과 무관한 자연스러운 채움 글로 같은 길이의 어절을 만든다."""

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

    def _retry(self, make, n, tries=40):
        for _ in range(tries):
            w = make()
            if w and len(w) == n and self._ok(w):
                return w
        return None

    # ---- 낱말 만들기
    def noun(self, n):
        r = self.rnd
        if n <= 0:
            return ''
        x = r.random()
        if n in NOUNS_BY_LEN and x < 0.7:
            return r.choice(NOUNS_BY_LEN[n])
        if n == 3 and x < 0.85:
            return r.choice(NOUNS_BY_LEN[2]) + r.choice(KO_NOUN_SUFFIX)
        if n == 2:
            return r.choice(NOUNS_BY_LEN[2])
        if n >= 4:                                           # 낱말을 이어 붙인 합성 명사(설정항목, 운영기준)
            a = r.randint(2, min(3, n - 2)) if n >= 5 else 2
            return self.noun(a) + self.noun(n - a)
        if n == 2:
            return r.choice(NOUNS_BY_LEN[1]) + r.choice(KO_NOUN_SUFFIX)
        return r.choice(NOUNS_BY_LEN.get(n) or NOUNS_BY_LEN[1])

    def _np(self, n, case):
        trio = CASES[case]
        plen = len(trio[0]) if case != 'dir' else None
        if case == 'dir':                       # 으로/로: 받침에 따라 길이가 다르다
            for _ in range(10):
                stem = self.noun(n - 1)
                if final_class(stem) in ('none', 'rieul'):
                    return stem + '로'
                stem = self.noun(n - 2)
                if stem and final_class(stem) == 'other':
                    return stem + '으로'
            return None
        if n - plen < 1:
            return None
        return _attach(self.noun(n - plen), trio)

    def _verbal(self, k, stative=False):
        pool = STATIVE_BY_LEN if stative else VERBAL_BY_LEN
        if k in pool:
            return self.rnd.choice(pool[k])
        if k >= 3 and not stative:
            return self.noun(k - 2) + self.rnd.choice(VERBAL_BY_LEN[2])   # 데이터 + 분석 → 데이터분석
        return None

    def make(self, role, n):
        """역할에 맞는 n 음절 어절을 하나 만든다(만들 수 없으면 None)."""
        r = self.rnd
        st = KO_FINAL[self.style]
        if role in ('topic', 'subj', 'obj', 'loc', 'gen', 'with', 'also'):
            if n == 2 and r.random() < 0.55:          # 두 음절 어절은 부사·관형사·명사도 섞는다
                return r.choice(ADV_BY_LEN[2] + DET_BY_LEN[2] + NOUNS_BY_LEN[2])
            case = role if role != 'loc' else r.choice(['loc', 'loc', 'loc2', 'dir'])
            return self._np(n, case)
        if role == 'label':
            if n == 1 and r.random() < 0.1:
                return r.choice(['및', '등'])
            return self.noun(n)
        if role == 'adv':
            return r.choice(ADV_BY_LEN[n]) if n in ADV_BY_LEN else None
        if role == 'conj':
            return r.choice(CONJ_BY_LEN[n]) if n in CONJ_BY_LEN else None
        if role == 'adn':
            x = r.random()
            if x < 0.25 and n in DET_BY_LEN:
                return r.choice(DET_BY_LEN[n])
            if x < 0.4:
                s = self._verbal(n - 1, stative=True)
                return s + '한' if s else None
            end = r.choice(['하는', '되는', '한', '된', '할'])
            v = self._verbal(n - len(end))
            return v + end if v else None
        if role == 'conn':
            end = r.choice(KO_CONNECT + KO_CONNECT_BE)
            v = self._verbal(n - len(end))
            return v + end if v else self._np(n, 'with')
        if role == 'can_adn':
            v = self._verbal(n - 1)
            return v + '할' if v else None
        if role == 'su':
            return '수' if n == 1 else None
        if role == 'can':
            return st['can'] if len(st['can']) == n else None
        if role == 'final':
            x = r.random()
            if x < 0.55:
                end = r.choice(st['do'] + st['be'])
                v = self._verbal(n - len(end))
                if v:
                    return v + end
            if x < 0.75:
                end = r.choice(st['do'])
                s = self._verbal(n - len(end), stative=True)
                if s:
                    return s + end
            if x < 0.9:                                     # 명사 + 입니다/이다/예요
                for stem_len in range(max(1, n - 3), n):
                    stem = self.noun(stem_len)
                    cons = final_class(stem) != 'none'
                    cop = {'formal': '입니다', 'plain': '이다' if cons else '다',
                           'polite': '이에요' if cons else '예요'}[self.style]
                    if len(stem) + len(cop) == n:
                        return stem + cop
            alone = [w for w in st['alone'] if len(w) == n]
            return r.choice(alone) if alone else None
        return None

    def hangul(self, n, before, after, role='label'):
        """n 음절 어절. before/after 는 붙어 있는 앞·뒤 글자, role 은 plan_roles 가 정한 역할."""
        r = self.rnd
        if before.isdigit():                                  # 4건을, 12개, 12/10에
            def make():
                c = r.choice(KO_COUNTERS)
                if n == 1:
                    return c
                if n == 2:
                    return c + _pick_particle(c, KO_PARTICLE_1, r)
                return c + self.noun(n - 1)
            return self._retry(make, n)
        if before and ((before.isascii() and before.isalnum()) or before in ')]}"\'”’」』》>'):  # PoC를, (…)이
            def make():
                if n == 1:
                    return r.choice(['을', '를', '이', '가', '은', '는', '의', '에', '도'])
                if n == 2:
                    return r.choice(['에서', '으로', '까지', '처럼', '보다', '에게'])
                return self.make('obj', n)
            return self._retry(make, n)
        w = self._retry(lambda: self.make(role, n), n, tries=25)
        if w is None:                                         # 역할에 맞는 낱말이 없으면 명사구로
            for fallback in ('obj', 'topic', 'loc', 'label'):
                w = self._retry(lambda: self.make(fallback, n), n, tries=15)
                if w:
                    break
        return w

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

    def digits(self, s, after=''):
        r = self.rnd
        first = s[0] != '0' and (len(s) > 1 or after == ',')     # 1,250 의 1 은 0이 되면 안 된다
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


# ---------------------------------------------------------------- 1단계: 받침 종류(조사 맞춤)
# 바꾼 말 뒤의 조사(이/가, 은/는, 을/를, 과/와, 으로/로)가 그대로 맞도록, 가짜 값의 마지막 소리를
# 원래 값과 같은 받침 종류로 고른다. ㄹ받침은 '으로/로'에서 받침 없음과 같이 '로'를 쓰므로 따로 나눈다.
DIGIT_FINAL = {'0': 'other', '1': 'rieul', '2': 'none', '3': 'other', '4': 'none',   # 영 일 이 삼 사
               '5': 'none', '6': 'other', '7': 'rieul', '8': 'rieul', '9': 'none'}  # 오 육 칠 팔 구


def number_final_class(intpart, dec=''):
    """숫자를 한국어로 읽을 때 마지막 소리의 받침 종류. 10, 200처럼 0으로 끝나면 십·백·천·만(받침 있음)."""
    if dec:
        return DIGIT_FINAL[dec[-1]]
    digits = intpart.replace(',', '')
    if not digits.strip('0') or digits.endswith('0'):
        return 'other'
    return DIGIT_FINAL[digits[-1]]


# ---------------------------------------------------------------- 1단계: 날짜·숫자 견본 변환

EN_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
             'September', 'October', 'November', 'December']
EN_MON_RE = (r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|'
             r'Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)')
KO_WEEKDAYS = '월화수목금토일'
EN_WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
D = '[0-9]'
SPAN_RE = re.compile(rf'''
 (?P<ymd>(?<![0-9])(?P<y1>{D}{{4}})(?P<s1>[-./])(?P<m1>{D}{{1,2}})(?P=s1)(?P<d1>{D}{{1,2}})(?![0-9]))
|(?P<kymd>(?<![0-9])(?P<y2>{D}{{4}})(?P<a2>\s*년\s*)(?P<m2>{D}{{1,2}})(?P<b2>\s*월\s*)(?P<d2>{D}{{1,2}})(?P<c2>\s*일))
|(?P<kym>(?<![0-9])(?P<y3>{D}{{4}})(?P<a3>\s*년\s*)(?P<m3>{D}{{1,2}})(?P<b3>\s*월))
|(?P<kmd>(?<![0-9])(?P<m4>{D}{{1,2}})(?P<b4>\s*월\s*)(?P<d4>{D}{{1,2}})(?P<c4>\s*일))
|(?P<en1>(?P<mon5>(?i:{EN_MON_RE}))(?P<p5>\.?\s+)(?P<d5>{D}{{1,2}})(?P<c5>,?\s+)(?P<y5>{D}{{4}})(?![0-9]))
|(?P<en2>(?<![0-9])(?P<d6>{D}{{1,2}})(?P<p6>\s+)(?P<mon6>(?i:{EN_MON_RE}))(?P<c6>\.?,?\s+)(?P<y6>{D}{{4}})(?![0-9]))
|(?P<time>(?<![0-9:])(?:[01]?{D}|2[0-3]):[0-5]{D}(?::[0-5]{D})?(?![0-9:]))
|(?P<year>(?<![0-9.,])(?P<yv>(?:19|20){D}{{2}})(?:(?P<yn>\s*년)|(?=[^\w]|$)))
|(?P<md>(?<![0-9.,/-])(?P<m7>{D}{{1,2}})(?P<s7>[/.-])(?P<d7>{D}{{1,2}})(?![0-9]|[/.-][0-9]))
|(?P<num>(?<![0-9.,])(?:{D}{{1,3}}(?:,{D}{{3}})+|{D}+)(?:\.{D}+)?)
''', re.X)
NUM_ONLY_RE = re.compile(r'(?<![0-9.,])(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?')
WEEKDAY_RE = re.compile(r'(\s*\(\s*)([월화수목금토일])(요일)?(\s*\))|(\s*)([월화수목금토일])(요일)'
                        r'|(\s*\(\s*)(Mon|Tue|Wed|Thu|Fri|Sat|Sun)([a-z]*\.?)(\s*\))')


def _is_ascii_word(c):
    """영문 글자인지(V12, R-41 같은 식별 번호 판단용). 밑줄은 파일 이름의 구분 기호로 보아 넣지 않는다."""
    return c.isascii() and c.isalpha()


class DateNumberTransformer:
    """날짜를 같은 날수만큼 옮기고 숫자를 일관되게 바꾼다(견본용 변환).

    매개변수는 문서 묶음 전체에서 한 번 정한다. 같은 --key 를 주면 실행할 때마다,
    문서마다 같은 이동 날수와 같은 숫자 대응을 쓴다. 키가 없으면 실행마다 새 비밀 값을 만들어 쓴다
    (--seed 만 준 경우에는 시드로 정한다).
    """

    def __init__(self, seed, key=None, shift_dates=False, shift_range=(-365, 365), keep_weekday=False,
                 md_dates=False, numbers='random', today=None):
        self.key = key
        self.seed = seed
        self.shift_on = shift_dates
        self.md_dates = md_dates
        self.numbers = numbers
        self.today = today or datetime.date.today()
        rng = self._rng('date-shift')
        lo, hi = shift_range
        choices = [d for d in range(lo, hi + 1) if abs(d) >= 7 and (not keep_weekday or d % 7 == 0)]
        if not choices:
            raise SystemExit('--date-shift-range 범위에 쓸 수 있는 날수가 없다(7일 미만은 제외, 요일 유지 시 7의 배수만).')
        self.shift = rng.choice(choices)
        r = self._rng('number-scale')
        self.factor = r.choice([r.uniform(0.6, 0.85), r.uniform(1.15, 1.6)])
        self.begin_doc()

    def _rng(self, label):
        if self.key is not None:
            digest = hmac.new(self.key.encode('utf-8'), label.encode('utf-8'), hashlib.sha256).digest()
            return random.Random(int.from_bytes(digest, 'big'))
        return random.Random(f'{self.seed}:{label}')

    # ---- 문서 단위 상태
    def begin_doc(self):
        self.full_dates = []
        self.dates = 0
        self.numbers_changed = 0

    def end_collect(self):
        years = [d.year for d in self.full_dates]
        self.ref_year = max(set(years), key=years.count) if years else self.today.year
        self.months = {m for d in self.full_dates for m in ((d.month - 2) % 12 + 1, d.month, d.month % 12 + 1)}
        ref = max(set(self.full_dates), key=self.full_dates.count) if self.full_dates else \
            datetime.date(self.ref_year, 7, 1)
        self.year_delta = (ref + datetime.timedelta(days=self.shift)).year - ref.year

    @property
    def active(self):
        return self.shift_on or self.numbers != 'random'

    # ---- 변환
    def apply(self, t, fallback, collecting):
        if collecting:
            for m in SPAN_RE.finditer(t):
                kind = m.lastgroup
                parsed = self._parse(m, kind)
                if parsed and kind in ('ymd', 'kymd', 'kym', 'en1', 'en2'):
                    self.full_dates.append(parsed)
            return fallback(t)

        out, pos = [], 0
        while True:
            m = SPAN_RE.search(t, pos)
            if not m:
                break
            out.append(fallback(t[pos:m.start()]))
            rep, end = self._span(t, m)
            out.append(rep)
            pos = end
        out.append(fallback(t[pos:]))
        return ''.join(out)

    def _span(self, t, m):
        kind = m.lastgroup
        s = m.group()
        prev = t[m.start() - 1] if m.start() else ''
        nxt = t[m.end()] if m.end() < len(t) else ''
        prev2 = t[m.start() - 2] if m.start() >= 2 else ''
        # 영문이 붙은 번호(V12, R-41, 2nd)는 식별 번호로 보고 일반 치환에 맡긴다.
        if _is_ascii_word(prev) or _is_ascii_word(nxt) or (prev == '-' and _is_ascii_word(prev2)):
            return self.fallback(s), m.end()

        if kind == 'time':
            return (s if self.active else self.fallback(s)), m.end()
        if kind in ('ymd', 'kymd', 'kym', 'kmd', 'en1', 'en2'):
            if not self.shift_on:
                return self._numbers_in(s), m.end()
            return self._date(t, m, kind)
        if kind == 'year':
            if self.shift_on:
                self.dates += 1
                return str(int(m.group('yv')) + self.year_delta) + (m.group('yn') or ''), m.end()
            return self._numbers_in(m.group('yv')) + (m.group('yn') or ''), m.end()
        if kind == 'md':
            mo, da = int(m.group('m7')), int(m.group('d7'))
            if self.shift_on and self.md_dates and 1 <= mo <= 12 and 1 <= da <= 31 and mo in self.months:
                return self._date(t, m, kind)
            if m.group('s7') == '.':      # 날짜가 아니면 소수(88.5% 등)로 본다.
                return self._number(s, t, m.end()), m.end()
            first_end = m.start('s7')     # 42/49, 10-29: 앞 숫자만 처리하고 뒤 숫자는 다음 차례에
            return self._number(m.group('m7'), t, first_end), first_end
        return self._number(s, t, m.end()), m.end()

    # 일반 치환(무작위 글자)으로 넘기는 함수. Scrambler 가 설정한다.
    fallback = staticmethod(lambda s: s)

    def _numbers_in(self, s):
        if self.numbers == 'random':
            return self.fallback(s)
        return NUM_ONLY_RE.sub(lambda m: self._number(m.group(), s, m.end()), s)

    def _number(self, s, t, end):
        if self.numbers == 'random':
            return self.fallback(s)
        if t[end:end + 1] == '%' or t[end:end + 2] == ' %':
            return s          # 퍼센트는 그래프 너비 등과 맞물리므로 그대로 둔다.
        intpart, _, dec = s.partition('.')
        commas = ',' in intpart
        digits = intpart.replace(',', '')
        self.numbers_changed += 1
        if self.numbers == 'scale':
            v = float(digits + ('.' + dec if dec else '')) * self.factor
            nd = len(dec)
            if v and round(v, nd) == 0:
                v = 10 ** -nd
            new = f'{v:,.{nd}f}' if commas else f'{v:.{nd}f}'
            if digits.startswith('0') and len(digits) > 1 and not commas:
                ip, _, dp = new.partition('.')
                new = ip.zfill(len(digits)) + ('.' + dp if dp else '')
            return new
        # consistent: 같은 숫자는 늘 같은 가짜 숫자. 자릿수와 구분 기호를 유지한다.
        # 읽을 때 마지막 소리의 받침 종류도 맞춰 뒤의 조사(3을/4를)가 어긋나지 않게 한다.
        rng = self._rng('number:' + digits + '.' + dec)
        want = number_final_class(digits, dec)
        for _ in range(100):
            if set(digits) == {'0'}:
                nd_int = digits
            else:
                first = digits[0] if digits[0] == '0' else str(rng.randint(1, 9))
                nd_int = first + ''.join(str(rng.randint(0, 9)) for _ in digits[1:])
            new_dec = ''.join(str(rng.randint(0, 9)) for _ in dec)
            if number_final_class(nd_int, new_dec) == want and (nd_int, new_dec) != (digits, dec):
                break
        if commas:
            nd_int = f'{int(nd_int):,}'.rjust(len(intpart), '0') if nd_int[0] != '0' else intpart
        return nd_int + ('.' + new_dec if dec else '')

    def _parse(self, m, kind):
        g = m.group
        try:
            if kind == 'ymd':
                return datetime.date(int(g('y1')), int(g('m1')), int(g('d1')))
            if kind == 'kymd':
                return datetime.date(int(g('y2')), int(g('m2')), int(g('d2')))
            if kind == 'kym':
                return datetime.date(int(g('y3')), int(g('m3')), 15)
            if kind == 'kmd':
                return datetime.date(self.ref_year, int(g('m4')), int(g('d4')))
            if kind == 'en1':
                return datetime.date(int(g('y5')), _en_month(g('mon5')), int(g('d5')))
            if kind == 'en2':
                return datetime.date(int(g('y6')), _en_month(g('mon6')), int(g('d6')))
            if kind == 'md':
                return datetime.date(self.ref_year, int(g('m7')), int(g('d7')))
        except (ValueError, AttributeError):
            return None
        return None

    def _date(self, t, m, kind):
        d = self._parse(m, kind)
        if d is None:
            return self._numbers_in(m.group()), m.end()
        nd = d + datetime.timedelta(days=self.shift)
        g = m.group
        mo_s, da_s = {'ymd': ('m1', 'd1'), 'kymd': ('m2', 'd2'), 'kym': ('m3', 'm3'), 'kmd': ('m4', 'd4'),
                      'en1': ('d5', 'd5'), 'en2': ('d6', 'd6'), 'md': ('m7', 'd7')}[kind]
        mo_o, da_o = g(mo_s), g(da_s)
        # 0 채우기: 원래 어느 한쪽이 0으로 시작하면 채운다. ISO 형식(2026-12-10)은 두 자리끼리면 채운다.
        padded = mo_o.startswith('0') or da_o.startswith('0') or (kind == 'ymd' and len(mo_o) == len(da_o) == 2)
        pad = lambda n, orig: str(n).zfill(2) if padded else str(n)
        if kind == 'ymd':
            rep = f"{nd.year}{g('s1')}{pad(nd.month, g('m1'))}{g('s1')}{pad(nd.day, g('d1'))}"
        elif kind == 'kymd':
            rep = f"{nd.year}{g('a2')}{pad(nd.month, g('m2'))}{g('b2')}{pad(nd.day, g('d2'))}{g('c2')}"
        elif kind == 'kym':
            rep = f"{nd.year}{g('a3')}{pad(nd.month, g('m3'))}{g('b3')}"
        elif kind == 'kmd':
            rep = f"{pad(nd.month, g('m4'))}{g('b4')}{pad(nd.day, g('d4'))}{g('c4')}"
        elif kind == 'en1':
            rep = f"{_en_name(nd.month, g('mon5'))}{g('p5')}{pad(nd.day, g('d5'))}{g('c5')}{nd.year}"
        elif kind == 'en2':
            rep = f"{pad(nd.day, g('d6'))}{g('p6')}{_en_name(nd.month, g('mon6'))}{g('c6')}{nd.year}"
        else:  # md
            rep = f"{pad(nd.month, g('m7'))}{g('s7')}{pad(nd.day, g('d7'))}"
        self.dates += 1
        end = m.end()
        # 날짜 바로 뒤의 요일 표기가 원래 날짜의 요일과 맞으면 새 요일로 고친다.
        w = WEEKDAY_RE.match(t, end)
        if w and kind != 'kym':
            if w.group(2) or w.group(6):
                ko = w.group(2) or w.group(6)
                if KO_WEEKDAYS.index(ko) == d.weekday():
                    new = KO_WEEKDAYS[nd.weekday()]
                    rep += (w.group(1) + new + (w.group(3) or '') + w.group(4)) if w.group(2) \
                        else (w.group(5) + new + w.group(7))
                    end = w.end()
            elif w.group(9) and EN_WEEKDAYS.index(w.group(9)) == d.weekday():
                rep += w.group(8) + EN_WEEKDAYS[nd.weekday()] + w.group(10) + w.group(11)
                end = w.end()
        return rep, end


def _en_month(token):
    t = token.lower()[:3]
    return [m.lower()[:3] for m in EN_MONTHS].index(t) + 1


def _en_name(month, orig):
    full = EN_MONTHS[month - 1]
    name = full if len(orig) > 3 and orig.lower() != 'sept' else full[:3]
    if orig.isupper():
        return name.upper()
    return name


# ---------------------------------------------------------------- 1단계: 가짜 이름(가명)

KO_SURNAMES = '김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허남심노하곽성차주우구민진나엄채원천방공현'
KO_GIVEN = ('민서지현준우윤도하은수영예진주원재성연혜승아유태동희경호철용석보미소나라다빈규건율시찬'
            '세인정훈상혁기범종선별솔결담온')
EN_FIRST = ['James', 'Mary', 'John', 'Linda', 'Robert', 'Susan', 'Michael', 'Karen', 'David', 'Nancy',
            'Daniel', 'Laura', 'Paul', 'Emma', 'Mark', 'Alice', 'Kevin', 'Grace', 'Brian', 'Helen',
            'Eric', 'Julia', 'Adam', 'Sara', 'Ryan', 'Clara', 'Owen', 'Nora', 'Ian', 'Eva']
EN_LAST = ['Smith', 'Brown', 'Taylor', 'Wilson', 'Clark', 'Lewis', 'Walker', 'Hall', 'Young', 'King',
           'Wright', 'Hill', 'Green', 'Baker', 'Adams', 'Nelson', 'Carter', 'Mitchell', 'Turner', 'Parker',
           'Evans', 'Collins', 'Stewart', 'Morris', 'Cook', 'Bell', 'Murphy', 'Bailey', 'Cooper', 'Ward',
           'Lee', 'Kim', 'Park', 'Choi', 'Moon', 'Han', 'Shin', 'Yoon', 'Kang', 'Lim']
ORG_AFFIXES = ['주식회사', '유한회사', '재단법인', '사단법인', '(주)', '㈜', 'Co., Ltd.', 'Co.,Ltd.', 'Ltd.',
               'Inc.', 'Inc', 'Corp.', 'Corporation', 'LLC', 'GmbH', 'Group', '그룹', '연구소', '연구원',
               '병원', '의원', '치과', '대학교', '대학', '학교', '은행', '협회', '재단', '센터', '전자', '건설']
LEGAL_FORMS = {'주식회사', '유한회사', '재단법인', '사단법인', '(주)', '㈜', 'Co., Ltd.', 'Co.,Ltd.', 'Ltd.',
               'Inc.', 'Inc', 'Corp.', 'Corporation', 'LLC', 'GmbH'}
LATIN_SYLLABLES = ['ka', 'ri', 'no', 've', 'ta', 'lu', 'mo', 'se', 'di', 'ra', 'ne', 'to', 'li', 'ma', 'ko',
                   'ze', 'pa', 'vi', 'lo', 'ni', 'de', 'su', 'ga', 'ro']


def _hangul(s):
    return bool(s) and all(0xAC00 <= ord(c) <= 0xD7A3 for c in s)


def _latin_name(s):
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z'.-]*(?: [A-Za-z][A-Za-z'.-]*)*", s))


# ---------------------------------------------------------------- 1단계: 개인정보 패턴 탐지(--detect)

PII_LABELS = {'email': '이메일', 'phone': '전화번호', 'rrn': '주민·외국인등록번호', 'card': '카드번호',
              'bizno': '사업자등록번호', 'license': '운전면허번호', 'ip': 'IP 주소'}
PII_ALL = ('email', 'phone', 'rrn', 'card', 'bizno', 'license')     # ip 는 버전 번호와 겹쳐 따로 지정
PII_RE = re.compile(r'''
 (?P<email>(?<![\w.+-])[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![\w-]))
|(?P<card>(?<![\d-])(?:[0-9]{4}[- ]?){3}[0-9]{4}(?![\d-])|(?<![\d-])[0-9]{4}[- ]?[0-9]{6}[- ]?[0-9]{5}(?![\d-]))
|(?P<rrn>(?<![\d-])[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[- ]?[1-8][0-9]{6}(?![\d-]))
|(?P<bizno>(?<![\d-])[0-9]{3}-[0-9]{2}-[0-9]{5}(?![\d-]))
|(?P<license>(?<![\d-])[0-9]{2}-[0-9]{2}-[0-9]{6}-[0-9]{2}(?![\d-]))
|(?P<phone>(?<![\d+])(?:\+82[- .]?(?:0?1[016789]|0?[2-6][0-9]?)|01[016789]|02|0[3-6][1-5]|070|050[0-9]?)
           [- .)]?[0-9]{3,4}[- .]?[0-9]{4}(?![0-9])
          |(?<![\d-])1[5-9][0-9]{2}-[0-9]{4}(?![\d-]))
|(?P<ip>(?<![\d.])(?:(?:25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])\.){3}(?:25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])(?![\d.]))
''', re.X)
PHONE_PREFIX_RE = re.compile(r'^(?:\+82[- .]?(?:0?1[016789]|0?2|0?[3-6][0-9])|01[016789]|02|0[3-6][1-5]|070|050[0-9]?|1[5-9][0-9]{2})')


def _luhn_ok(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _bizno_ok(digits):
    w = [1, 3, 7, 1, 3, 7, 1, 3, 5]
    total = sum(int(digits[i]) * w[i] for i in range(9)) + int(digits[8]) * 5 // 10
    return (10 - total % 10) % 10 == int(digits[9])


def _rrn_ok(digits, today=None):
    """생년월일과 성별 자리로 판단한다. 2020년 10월 이후 번호는 뒷자리가 임의번호라 체크섬을 쓰지 않는다."""
    century = {'1': 1900, '2': 1900, '5': 1900, '6': 1900, '3': 2000, '4': 2000, '7': 2000, '8': 2000}
    try:
        born = datetime.date(century[digits[6]] + int(digits[:2]), int(digits[2:4]), int(digits[4:6]))
    except (KeyError, ValueError):
        return False
    return born <= (today or datetime.date.today())


def _rrn_old_checksum_ok(digits):
    w = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
    return (11 - sum(int(digits[i]) * w[i] for i in range(12)) % 11) % 10 == int(digits[12])


def pii_valid(kind, value):
    digits = re.sub(r'[^0-9]', '', value)
    if kind == 'card':
        return _luhn_ok(digits)
    if kind == 'bizno':
        return _bizno_ok(digits)
    if kind == 'rrn':
        return _rrn_ok(digits)
    return True


def _redigit(value, rng, start=0, first_nonzero=False):
    """start 위치부터 숫자만 무작위 숫자로 바꾼다(구분 기호 유지)."""
    out, first = list(value), True
    for i in range(start, len(out)):
        if out[i].isdigit():
            out[i] = str(rng.randint(1 if (first and first_nonzero) else 0, 9))
            first = False
    return ''.join(out)


def fake_pii(kind, value, rng):
    """형식(길이·구분 기호)을 유지한 가짜 값. 실제로 쓰일 수 있는 번호가 되지 않도록 검증 규칙을 일부러 어긴다."""
    if kind == 'email':
        local, _, domain = value.partition('@')
        labels = domain.split('.')

        def word(s):
            return ''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') if c.isalpha() and c.islower()
                           else rng.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ') if c.isalpha()
                           else str(rng.randint(0, 9)) if c.isdigit() else c for c in s)
        return word(local) + '@' + '.'.join([word(lb) for lb in labels[:-1]] + labels[-1:])
    if kind == 'phone':
        m = PHONE_PREFIX_RE.match(value)
        return _redigit(value, rng, m.end() if m else 0, first_nonzero=True)
    digits_at = [i for i, c in enumerate(value) if c.isdigit()]
    for _ in range(200):
        if kind == 'rrn':
            born = datetime.date(1950, 1, 1) + datetime.timedelta(days=rng.randint(0, 20000))
            g = value[digits_at[6]]
            g = rng.choice('12' if g in '12' else '34' if g in '34' else '56' if g in '56' else '78')
            if born.year >= 2000 and g in '1256':
                g = str(int(g) + 2)
            if born.year < 2000 and g in '3478':
                g = str(int(g) - 2)
            new_digits = born.strftime('%y%m%d') + g + ''.join(str(rng.randint(0, 9)) for _ in range(6))
            ok = not _rrn_old_checksum_ok(new_digits)
        elif kind == 'card':
            new_digits = value[digits_at[0]] + ''.join(str(rng.randint(0, 9)) for _ in digits_at[1:])
            ok = not _luhn_ok(new_digits)
        elif kind == 'bizno':
            new_digits = ''.join(str(rng.randint(0, 9)) for _ in digits_at)
            ok = new_digits[0] != '0' and not _bizno_ok(new_digits)
        elif kind == 'license':
            new_digits = str(rng.randint(11, 28)) + ''.join(str(rng.randint(0, 9)) for _ in digits_at[2:])
            ok = True
        elif kind == 'ip':
            octets = value.split('.')
            return '.'.join(str(rng.randint(10 ** (len(o) - 1) if len(o) > 1 else 0,
                                            min(255, 10 ** len(o) - 1))) for o in octets)
        else:
            return _redigit(value, rng)
        if ok:
            break
    out = list(value)
    for i, d in zip(digits_at, new_digits):
        out[i] = d
    return ''.join(out)


def term_pattern(t):
    """대응표의 글자열을 찾는 정규식. 영문·숫자로 시작하거나 끝나면 단어 경계를 둔다."""
    p = re.escape(t)
    if t[:1].isascii() and t[:1].isalnum():
        p = r'(?<![A-Za-z0-9])' + p
    if t[-1:].isascii() and t[-1:].isalnum():
        p = p + r'(?![A-Za-z0-9])'
    return p


class Pseudonymizer:
    """사람 이름·조직명 목록을 같은 글자 수의 그럴듯한 가짜 이름으로 바꾼다.

    가짜 이름은 비밀 키와 원래 이름으로 정하므로, 같은 키면 문서와 실행이 달라도 같다.
    Faker 가 설치되어 있으면 사람 이름에 쓰고, 없으면 내장 목록을 쓴다.
    """

    def __init__(self, seed, key=None, people=(), orgs=(), variants=False, detect=()):
        self.seed, self.key = seed, key
        self.detect = set(detect)
        self.found = {}              # 탐지 종류 → 탐지한 원래 값 개수
        self._dirty = False
        self.mapping = {}            # 원래 → 가짜
        self.kind = {}               # 원래 → person / org
        self.replaced = 0
        try:
            import faker  # noqa: F401
            self.faker = True
        except ImportError:
            self.faker = False
        originals = set(people) | set(orgs)
        used = set(originals)
        for name in sorted(set(people), key=len, reverse=True):
            self._add(name, self._person(name, used), 'person', used)
        org_parts = {}
        for name in sorted(set(orgs), key=len, reverse=True):
            if name not in self.mapping:
                fake, parts = self._org(name, used)
                self._add(name, fake, 'org', used)
                org_parts[name] = parts
        if variants:     # 이름 일부: 흔한 낱말(지원, Grace 등)과 겹칠 수 있어 선택 기능이다.
            for name in sorted(set(people), key=len, reverse=True):
                fake = self.mapping[name]
                if _hangul(name) and len(name) == 3 and len(fake) == 3:
                    self._variant(name[1:], fake[1:], originals)          # 성을 뺀 이름(원배 씨)
                elif _latin_name(name) and ' ' in name and len(name.split()) == len(fake.split()):
                    for a, b in zip(name.split(), fake.split()):
                        if len(a) >= 2:
                            self._variant(a, b, originals)                # 영문 이름·성 각각
        # 법인 표기를 뺀 조직명(주식회사 한빛전자 → 한빛전자). 흔한 낱말과 겹치지 않게 세 글자 이상만.
        for name, (pre, core, suf, fpre, fcore, fsuf) in org_parts.items():
            if pre in LEGAL_FORMS and len((core + suf).strip()) >= 3:
                self._variant((core + suf).strip(), (fcore + fsuf).strip(), originals, 'org')
            if suf in LEGAL_FORMS and len((pre + core).strip()) >= 3:
                self._variant((pre + core).strip(), (fpre + fcore).strip(), originals, 'org')
        self.rebuild()

    def rebuild(self):
        terms = sorted(self.mapping, key=len, reverse=True)
        self.regex = re.compile('|'.join(term_pattern(t) for t in terms)) if terms else None
        self._dirty = False

    @property
    def active(self):
        return bool(self.mapping) or bool(self.detect)

    def scan(self, t):
        """개인정보 패턴을 찾아 대응표에 더한다(1차 수집 단계에서 호출)."""
        if not self.detect:
            return
        used = set(self.mapping) | set(self.mapping.values())
        for m in PII_RE.finditer(t):
            kind, value = m.lastgroup, m.group()
            if kind not in self.detect or value in self.mapping or not pii_valid(kind, value):
                continue
            for attempt in range(50):
                fake = fake_pii(kind, value, self._rng(kind + ':' + value, attempt))
                if fake not in used and fake != value:
                    break
            self.mapping[value] = fake
            self.kind[value] = kind
            used.update((value, fake))
            self.found[kind] = self.found.get(kind, 0) + 1
            self._dirty = True

    def finish_scan(self):
        if self._dirty:
            self.rebuild()

    def _add(self, name, fake, kind, used):
        self.mapping[name] = fake
        self.kind[name] = kind
        used.add(fake)

    def _variant(self, part, fake_part, originals, kind='person'):
        if part not in self.mapping and part not in originals and fake_part not in self.mapping.values():
            self.mapping[part] = fake_part
            self.kind[part] = kind

    def _rng(self, label, attempt):
        label = f'{label}#{attempt}'
        if self.key is not None:
            digest = hmac.new(self.key.encode('utf-8'), label.encode('utf-8'), hashlib.sha256).digest()
            return random.Random(int.from_bytes(digest, 'big'))
        return random.Random(f'{self.seed}:{label}')

    def _person(self, name, used):
        for attempt in range(200):
            rng = self._rng('person:' + name, attempt)
            if _hangul(name):
                fake = self._ko_name(len(name), rng, attempt)
            elif _latin_name(name):
                fake = self._en_name(name, rng, attempt)
            else:
                fake = self._shape(name, rng)
            if fake and fake not in used and fake != name and final_class(fake) == final_class(name):
                return fake
        return self._shape(name, self._rng('person:' + name, 999))

    def _ko_name(self, n, rng, attempt):
        if self.faker and attempt < 100:
            from faker import Faker
            f = Faker('ko_KR')
            f.seed_instance(rng.getrandbits(64))
            for _ in range(30):
                cand = f.last_name() + f.first_name()
                if len(cand) == n:
                    return cand
        if n < 2:
            return rng.choice(KO_GIVEN)
        return rng.choice(KO_SURNAMES) + ''.join(rng.choice(KO_GIVEN) for _ in range(n - 1))

    def _en_name(self, name, rng, attempt):
        parts = name.split()
        if self.faker and attempt < 100:
            from faker import Faker
            f = Faker('en_US')
            f.seed_instance(rng.getrandbits(64))
            firsts = [f.first_name() for _ in range(20)]
            lasts = [f.last_name() for _ in range(20)]
        else:
            firsts, lasts = EN_FIRST, EN_LAST
        out = []
        for i, p in enumerate(parts):
            pool = lasts if (i == len(parts) - 1 and len(parts) > 1) else firsts
            # 폭을 비슷하게: 글자 수 차이가 가장 작은 후보 중에서 고른다.
            best = min(abs(len(c) - len(p)) for c in pool)
            cand = rng.choice([c for c in pool if abs(len(c) - len(p)) == best])
            out.append(cand.upper() if p.isupper() and len(p) > 1 else cand)
        return ' '.join(out)

    def _org(self, name, used):
        prefix, core, suffix = '', name, ''
        for a in sorted(ORG_AFFIXES, key=len, reverse=True):
            if core.startswith(a) and len(core) > len(a):
                prefix, core = core[:len(a)], core[len(a):]
                break
        for a in sorted(ORG_AFFIXES, key=len, reverse=True):
            if core.endswith(a) and len(core) > len(a):
                core, suffix = core[:-len(a)], core[-len(a):]
                break
        lead = core[:len(core) - len(core.lstrip())]
        trail = core[len(core.rstrip()):]
        body = core.strip()
        for attempt in range(200):
            fcore = lead + self._shape(body, self._rng('org:' + name, attempt)) + trail
            fake = prefix + fcore + suffix
            if fake not in used and fake != name and final_class(fake) == final_class(name):
                break
        return fake, (prefix, core, suffix, prefix, fcore, suffix)

    def _shape(self, s, rng):
        """글자 수와 문자 체계를 유지한 그럴듯한 단어를 만든다(조직명 핵심어 등)."""
        out, i = [], 0
        while i < len(s):
            c = s[i]
            if 0xAC00 <= ord(c) <= 0xD7A3:
                out.append(rng.choice(KO_GIVEN + KO_SURNAMES))
                i += 1
            elif c.isascii() and c.isalpha():
                j = i
                while j < len(s) and s[j].isascii() and s[j].isalpha():
                    j += 1
                word = ''
                while len(word) < j - i:
                    word += rng.choice(LATIN_SYLLABLES)
                word = word[:j - i]
                orig = s[i:j]
                if orig.isupper():
                    word = word.upper()
                elif orig[0].isupper():
                    word = word[0].upper() + word[1:]
                out.append(word)
                i = j
            elif c.isdigit():
                out.append(str(rng.randint(0, 9)))
                i += 1
            else:
                out.append(c)
                i += 1
        return ''.join(out)

    def replace(self, t, other):
        """목록의 이름은 가짜 이름으로, 나머지 구간은 other 로 처리한다."""
        if self.regex is None:
            return other(t)
        out, pos = [], 0
        for m in self.regex.finditer(t):
            out.append(other(t[pos:m.start()]))
            out.append(self.mapping[m.group()])
            self.replaced += 1
            pos = m.end()
        out.append(other(t[pos:]))
        return ''.join(out)

    def save(self, path):
        data = {'note': '원래 값과 가짜 값의 대응표다. 원래 값을 되찾는 열쇠이므로 문서와 함께 공유하지 않는다.'}
        group = {'person': 'people', 'org': 'orgs'}
        for k, v in self.mapping.items():
            data.setdefault(group.get(self.kind[k], self.kind[k]), {})[k] = v
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def restore_text(text, mapping):
    """가짜 이름을 원래 이름으로 되돌린다(긴 것부터)."""
    reverse = {}
    for group, pairs in mapping.items():
        if isinstance(pairs, dict):
            for orig, fake in pairs.items():
                reverse[fake] = orig
    if not reverse:
        return text, 0
    terms = sorted(reverse, key=len, reverse=True)
    rx = re.compile('|'.join(term_pattern(t) for t in terms))
    count = len(rx.findall(text))
    return rx.sub(lambda m: reverse[m.group()], text), count


# ---------------------------------------------------------------- 치환기


class Scrambler:
    """글자를 바꾼다.

    mode: keep(1단계, 원문을 두고 이름·개인정보·날짜·숫자만 가짜 값으로), lorem(2단계, 원문과 무관한
    자연스러운 채움 글), scramble(3단계, 글자 단위 무작위), mask(3단계 변형, 같은 글자 반복)
    """

    def __init__(self, mode, rnd, keep_words=(), style='formal', check_terms=(), dates_numbers=None,
                 pseudonyms=None):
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
        self.dn = dates_numbers if dates_numbers is not None and dates_numbers.active else None
        self.ps = pseudonyms if pseudonyms is not None and pseudonyms.active else None
        self.names = 0
        if self.dn is not None:
            self.dn.begin_doc()
            self.dn.fallback = lambda x: x        # 1단계: 영문이 붙은 번호 등은 그대로 둔다

    # 1차 실행(수집)이 끝난 뒤 호출한다.
    def finalize(self):
        self.collecting = False
        if self.dn is not None:
            self.dn.end_collect()
        if self.ps is not None:
            self.ps.finish_scan()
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
        # 한 음절 낱말(수, 것, 점)은 원문 내용을 드러내지 않으므로 금지 목록에서 뺀다.
        self.filler.banned = {w for w in self.doc_tokens if len(w) >= 2}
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
        # 문장 단위로 한글 어절의 역할(주제어, 목적어, 꾸밈말, 서술어 등)을 미리 정한다.
        attached = lambda b: b.isdigit() or (b.isascii() and b.isalnum()) or b in ')]}"\'”’」』》>'  # noqa: E731
        plan = []
        for m in TOKEN_RE.finditer(t):
            if '가' <= m.group()[0] <= '힣' and not any(s0 <= m.start() < s1 for s0, s1, _ in spans):
                before = t[m.start() - 1] if m.start() else ''
                if not (before and attached(before)):
                    plan.append((m.start(), len(m.group()), t[m.end()] if m.end() < len(t) else ''))
        can_len = len(KO_FINAL[f.style]['can'])
        roles = dict(zip((p[0] for p in plan),
                         plan_roles([p[1] for p in plan], [p[2] for p in plan], self.rnd, can_len)))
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
                new = f.hangul(len(tok), before, after, roles.get(m.start(), 'label')) or self.word(tok)
            elif c0.isascii() and c0.isalpha():
                new = f.latin(tok)
            elif after == '%' and len(tok) == 3 and before != '.':
                new = '100'
            else:
                new = f.digits(tok, after)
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

    def _level1(self, t):
        """1단계: 원문을 두고 목록의 이름·탐지한 개인정보, (선택) 날짜·숫자만 바꾼다."""
        if self.dn is not None:
            other = lambda x: self.dn.apply(x, self.dn.fallback, self.collecting)  # noqa: E731
        else:
            other = lambda x: x  # noqa: E731
        if self.ps is None:
            return other(t)
        if self.collecting:
            self.ps.scan(t)
        before = self.ps.replaced
        out = self.ps.replace(t, other)
        if self.collecting:
            self.ps.replaced = before
        else:
            self.names += self.ps.replaced - before
        return out

    def _core(self, t):
        if self.mode == 'keep':
            return self._level1(t)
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
        if not body.startswith('#') or self.mode == 'keep':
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


def process(src, dst, args, seed, dn=None, ps=None):
    html, enc = read_html(src, args.encoding)
    stats = Stats()
    if args.images == 'placeholder':
        html = replace_images(html, stats)

    sc = Scrambler(args.mode, random.Random(seed), args.keep_words, args.style, args.check, dn, ps)
    transform(html, sc, args, Stats())          # 1차: 문서에 쓰인 글자·날짜·개인정보 수집
    warnings = sc.finalize()
    result = transform(html, sc, args, stats)   # 2차: 치환

    if sc.dn is not None:
        warnings.append(f'날짜 {sc.dn.dates}개를 같은 날수만큼 옮기고 숫자 {sc.dn.numbers_changed}개를 바꿨다. '
                        '날짜 간격과 같은 숫자끼리의 관계는 남는다.')
        if args.numbers == 'scale':
            warnings.append('--numbers scale: 원래 숫자 하나를 아는 사람은 배율을 계산해 나머지 숫자를 되살릴 수 있다.')
    if sc.ps is not None:
        found = ', '.join(f'{PII_LABELS[k]} {n}개' for k, n in sorted(sc.ps.found.items()))
        warnings.append(f'가짜 값: 목록의 이름과 탐지한 값 {sc.names}곳을 바꿨다'
                        + (f'(지금까지 탐지: {found})' if found else '')
                        + ('. 이름은 Faker 사용.' if sc.ps.faker else '.'))
    if args.level == 1:
        named_hits = sc.names if sc.ps is not None else 0
        date_hits = (sc.dn.dates + sc.dn.numbers_changed) if sc.dn is not None else 0
        if named_hits == 0 and date_hits == 0:
            warnings.append('1단계에서 바뀐 곳이 없다. 사람 이름·조직명 목록(--people, --orgs)을 주거나 '
                            '내용까지 감추려면 2·3단계를 쓴다.')
        elif named_hits == 0:
            warnings.append('이름은 하나도 바뀌지 않았다. 1단계는 목록(--people, --orgs)에 없는 이름을 찾지 못한다.')
        warnings.append('1단계: 이름·개인정보·날짜·숫자 밖의 글은 원문 그대로다. 내용을 감춰야 하면 2·3단계를 쓴다.')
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
    named = [k for k in ps.mapping if ps.kind[k] in ('person', 'org')] if ps is not None else []
    for term in args.check + named:
        if term not in [c[0] for c in checks]:
            checks.append((term, visible_count(result, term)))
    # 탐지한 값은 개인정보이므로 화면에 출력하지 않고 남은 개수만 알린다.
    detected = [k for k in ps.mapping if ps.kind[k] not in ('person', 'org')] if ps is not None else []
    leftover = sum(1 for k in detected if visible_count(result, k))

    if not args.dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(result.encode(enc, errors='xmlcharrefreplace'))

    print(f'\n[{src.name}] -> {dst if not args.dry_run else "(dry-run, 저장 안 함)"} ({args.level}단계)')
    print(f'  인코딩 {enc}, 바꾼 글자 {sc.changed:,}자, 속성 {stats.attrs}개, '
          f'주석 {stats.comments}개, 이미지 {stats.images}개, 유지 영역 {stats.kept_regions}개')
    if len(result) != len(html):
        print(f'  문서 길이 {len(html):,} -> {len(result):,}자(이미지·주석·날짜 처리로 달라짐)')
    for w in warnings:
        print('  경고:', w)
    for term, cnt in checks:
        print(f'  확인: "{term}" {cnt}회 남음' + ('' if cnt == 0 else '  <-- 확인 필요'))
    if detected:
        print(f'  확인: 탐지한 값 {len(detected)}종 중 {leftover}종이 결과에 남음'
              + ('' if leftover == 0 else '  <-- <script> 안 등 바꾸지 않는 곳에 있음. 확인 필요'))
    return all(cnt == 0 for _, cnt in checks) and leftover == 0


LEVEL1_ONLY = ('people', 'orgs', 'name_variants', 'detect', 'shift_dates', 'keep_weekday', 'md_dates',
               'numbers', 'key', 'mapping_out', 'date_shift_range')


def main(argv=None):
    if sys.version_info < (3, 10):
        raise SystemExit('Python 3.10 이상이 필요하다.')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(
        description='HTML 문서 비식별화: 레이아웃은 그대로 두고 단계에 따라 내용을 바꾼다. '
                    '1단계는 이름·개인정보·날짜·숫자만, 2단계(기본)는 채움 글로, 3단계는 무작위 글자로 바꾼다.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='목록 인자는 쉼표로 구분하고 "@파일"로 읽을 수 있다. '
               '자세한 설명: https://github.com/iTIC1721/Deidentify-HTML')
    ap.add_argument('inputs', nargs='+', help='HTML 파일 또는 폴더(--restore 일 때는 되돌릴 파일)')
    ap.add_argument('-o', '--output', help='결과 파일(입력이 파일 하나일 때) 또는 결과 폴더')
    ap.add_argument('-r', '--recursive', action='store_true', help='폴더의 하위 폴더까지 처리')
    ap.add_argument('--suffix', default='_deid', help='결과 파일 이름 뒤에 붙일 말(기본: _deid)')
    ap.add_argument('--anon-names', action='store_true', help='결과 파일 이름을 deid_001.html 형식으로 바꿈')
    ap.add_argument('--level', type=int, choices=(1, 2, 3), default=2,
                    help='1: 원문 유지, 이름·개인정보·날짜·숫자만 가짜 값, 2: 원문과 무관한 채움 글(기본), 3: 글자 단위 무작위')
    ap.add_argument('--style', choices=('formal', 'plain', 'polite'), default='formal',
                    help='2단계 문장 끝 서술어: formal(~합니다, 기본), plain(~한다), polite(~해요)')
    ap.add_argument('--mask', action='store_true', help='3단계에서 무작위 대신 같은 글자 반복(가가가, xxx, 000)')
    ap.add_argument('--seed', type=int, help='난수 시드. 같은 시드면 같은 결과(기본: 매번 무작위, 출력하지 않음)')
    ap.add_argument('--keep', action='append', default=[], metavar='SELECTORS',
                    help='글자를 유지할 요소. 예: "button,nav,.toc,#menu,pre.code"')
    ap.add_argument('--keep-words', action='append', default=[], metavar='WORDS',
                    help='그대로 둘 단어(메뉴 이름 등). 예: "요약,근거,@ui_words.txt"')
    ap.add_argument('--attrs', default=DEFAULT_ATTRS, help='치환할 속성 이름 목록')
    ap.add_argument('--urls', choices=('scramble', 'keep'), default='scramble',
                    help='링크 주소(<a href>, <form action> 등) 처리. scramble: scheme과 #id 이동은 두고 바꿈(기본)')
    ap.add_argument('--comments', choices=('remove', 'scramble', 'keep'), default='remove',
                    help='HTML 주석 처리(기본: remove)')
    ap.add_argument('--images', choices=('placeholder', 'keep'), default='placeholder',
                    help='base64 내장 이미지: placeholder 는 같은 크기의 회색 그림으로 교체(기본)')
    ap.add_argument('--check', action='append', default=[], metavar='TERMS',
                    help='결과에 남으면 안 되는 단어. 남은 횟수를 보고하고, 남으면 종료 코드 1(2단계는 채움 글에도 만들지 않음)')
    ap.add_argument('--encoding', help='입력 인코딩 강제 지정(기본: 자동 감지, 같은 인코딩으로 저장)')
    ap.add_argument('--dry-run', action='store_true', help='저장하지 않고 보고서만 출력')

    n = ap.add_argument_group('1단계 전용',
                              '원문은 두고 이름·개인정보를 같은 형식의 가짜 값으로 바꾼다. 대응표로 되돌릴 수 있다.')
    n.add_argument('--people', action='append', default=[], metavar='NAMES',
                   help='사람 이름 목록. 예: "홍길동,Jane Doe,@people.txt"')
    n.add_argument('--orgs', action='append', default=[], metavar='NAMES',
                   help='조직명 목록. 예: "주식회사 한빛전자,Acme Corp.,@orgs.txt"(법인 표기를 뺀 이름도 함께 바뀜)')
    n.add_argument('--name-variants', action='store_true',
                   help='이름 일부도 바꿈: 한국어 세 글자 이름의 성을 뺀 이름, 영문 이름·성 각각(흔한 낱말과 겹칠 수 있음)')
    n.add_argument('--detect', default=None, metavar='TYPES',
                   help='개인정보 패턴: email, phone, rrn, card, bizno, license, ip. "all" 은 ip 를 뺀 전부(1단계 기본), '
                        '"none" 은 끔')
    n.add_argument('--shift-dates', action=argparse.BooleanOptionalAction, default=None,
                   help='날짜를 모두 같은 날수만큼 옮김(1단계 기본: 켬)')
    n.add_argument('--date-shift-range', default='-365:365', metavar='LO:HI',
                   help='이동 날수를 고를 범위(기본: -365:365, 7일 미만은 제외)')
    n.add_argument('--keep-weekday', action=argparse.BooleanOptionalAction, default=None,
                   help='7의 배수만큼 옮겨 요일을 유지(1단계 기본: 켬, 요일 패턴은 남음)')
    n.add_argument('--md-dates', action=argparse.BooleanOptionalAction, default=None,
                   help='12/10 같은 짧은 날짜도 옮김. 문서의 다른 날짜와 가까운 달일 때만 날짜로 봄(1단계 기본: 켬)')
    n.add_argument('--numbers', choices=('consistent', 'keep', 'scale'), default=None,
                   help='consistent: 같은 숫자는 같은 가짜 숫자로(1단계 기본), keep: 숫자 유지, '
                        'scale: 같은 배율을 곱해 비율 유지(위험: 숫자 하나로 배율이 드러남)')
    n.add_argument('--key', help='비밀 키. 같은 키면 실행과 문서가 달라도 같은 가짜 값·이동 날수를 씀')
    n.add_argument('--mapping-out', metavar='JSON', help='원래 값 → 가짜 값 대응표를 저장(공유 금지)')
    ap.add_argument('--restore', metavar='JSON',
                    help='대응표로 입력 파일의 가짜 값을 원래 값으로 되돌림(HTML·텍스트 모두, 다른 처리는 안 함)')
    args = ap.parse_args(argv)

    defaults = {a: ap.get_default(a) for a in LEVEL1_ONLY}
    if args.level != 1:
        used = [a for a in LEVEL1_ONLY if getattr(args, a) not in (defaults[a], None)]
        if used:
            ap.error('1단계 전용 옵션이다: ' + ', '.join('--' + a.replace('_', '-') for a in used)
                     + f'. {args.level}단계는 글 전체를 바꾸므로 필요 없다.')
    if args.mask and args.level != 3:
        ap.error('--mask 는 3단계 옵션이다.')
    args.mode = {1: 'keep', 2: 'lorem', 3: 'mask' if args.mask else 'scramble'}[args.level]

    args.keep = parse_selectors(split_list(args.keep))
    args.keep_words = split_list(args.keep_words)
    args.check = split_list(args.check)
    args.attrs = {a.lower() for a in split_list([args.attrs])}
    args.people = split_list(args.people)
    args.orgs = split_list(args.orgs)
    detect = split_list([args.detect if args.detect is not None else ('all' if args.level == 1 else '')])
    if 'none' in detect:
        detect = []
    if 'all' in detect:
        detect = sorted((set(detect) - {'all'}) | set(PII_ALL))
    bad = set(detect) - set(PII_LABELS)
    if bad:
        ap.error(f'알 수 없는 탐지 종류: {", ".join(sorted(bad))}')
    args.detect = detect

    if args.restore:
        return restore_files(args)
    files = collect_inputs(args.inputs, args.recursive, args.suffix)
    if not files:
        raise SystemExit('처리할 HTML 파일이 없다.')
    base_seed = args.seed if args.seed is not None else int.from_bytes(os.urandom(4), 'big')

    dn = ps = None
    if args.level == 1:
        # 기본값만 써도 변화가 보이도록 날짜·숫자 변환을 기본으로 켠다.
        args.shift_dates = True if args.shift_dates is None else args.shift_dates
        args.keep_weekday = True if args.keep_weekday is None else args.keep_weekday
        args.md_dates = True if args.md_dates is None else args.md_dates
        args.numbers = args.numbers or 'consistent'
        # 가짜 값은 원래 값으로 계산한다. 키가 없으면 이번 실행에서만 쓰는 비밀 값을 만들어 쓰고 출력하지 않는다.
        key = args.key
        if key is None:
            if args.seed is None:
                key = secrets.token_hex(32)
            else:
                print('경고: --key 없이 --seed 로 가짜 값을 고정했다. 시드를 아는 사람은 같은 시드로 원래 날짜·숫자·'
                      '이름을 되짚을 수 있으므로, 재현이 필요하면 추측하기 어려운 --key 를 쓴다.')
        try:
            lo, hi = (int(x) for x in args.date_shift_range.split(':'))
        except ValueError:
            ap.error('--date-shift-range 는 LO:HI 형식의 정수여야 한다. 예: -365:365')
        numbers = 'random' if args.numbers == 'keep' else args.numbers
        dn = DateNumberTransformer(base_seed, key, args.shift_dates, (min(lo, hi), max(lo, hi)),
                                   args.keep_weekday, args.md_dates, numbers)
        if args.people or args.orgs or args.detect:
            ps = Pseudonymizer(base_seed, key, args.people, args.orgs, args.name_variants, args.detect)

    ok = True
    for i, src in enumerate(files, 1):
        dst = output_path(src, i, args, single=len(files) == 1)
        if dst.resolve() == src.resolve():
            print(f'\n[{src.name}] 건너뜀: 결과 경로가 원본과 같다.')
            ok = False
            continue
        ok &= process(src, dst, args, base_seed + i - 1, dn, ps)
    if ps is not None and args.mapping_out and not args.dry_run:
        ps.save(args.mapping_out)
        print(f'\n대응표 저장: {args.mapping_out} (원래 값을 되찾는 열쇠이므로 공유하지 않는다)')
    return 0 if ok else 1


def restore_files(args):
    mapping = json.loads(Path(args.restore).read_text(encoding='utf-8-sig'))
    files = [Path(p) for p in args.inputs]
    for p in files:
        if not p.is_file():
            raise SystemExit(f'입력 파일을 찾을 수 없다: {p}')
    for p in files:
        text, enc = read_html(p, args.encoding)
        restored, count = restore_text(text, mapping)
        if args.output and len(files) == 1 and Path(args.output).suffix:
            dst = Path(args.output)
        else:
            dst = (Path(args.output) if args.output else p.parent) / f'{p.stem}_restored{p.suffix}'
        if dst.resolve() == p.resolve():
            print(f'[{p.name}] 건너뜀: 결과 경로가 원본과 같다.')
            continue
        if not args.dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(restored.encode(enc, errors='xmlcharrefreplace'))
        print(f'[{p.name}] -> {dst}: 가짜 값 {count}곳을 원래 값으로 되돌렸다.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
