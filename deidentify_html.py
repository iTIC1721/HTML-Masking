#!/usr/bin/env python3
"""HTML 문서 비식별화 도구.

레이아웃은 유지하고, 화면에 보이는 글자와 숨은 글자(툴팁, 대체 텍스트, 메타 정보 등)를
무의미한 글자로 바꾼다. Python 3.9 이상, 표준 라이브러리만 사용한다.

동작 원칙
- 글자 단위로 치환한다. 한글은 한글로, 영문은 같은 대소문자의 영문으로, 숫자는 숫자로,
  그 밖의 문자(일본어, 한자, 키릴 문자 등)는 같은 문자 체계의 글자로 바꾼다.
  공백, 문장 부호, 기호, 이모지는 그대로 두므로 글자 수와 줄바꿈이 원본과 같다.
- 치환에 쓰는 글자는 그 문서에서 치환 대상인 글자 중에서 고른다. 문서에 내장된 폰트가
  일부 글자만 담은 서브셋이어도 글자가 깨지지 않고, 원본 인코딩(cp949 등)으로도 저장된다.
- 태그 구조, class, id, href, style 속성(막대 너비 등)은 바꾸지 않는다.
- <script>, <style> 안의 내용은 바꾸지 않는다. 그 안에 남은 글자 수는 보고서에 경고로 표시한다.

치환 대상
- 텍스트 노드(인라인 SVG의 <text> 포함), <title>, <textarea>
- 속성: title, alt, aria-label, placeholder 등(--attrs 로 변경), 화면에 보이는 <input>의 value
- <meta name="author|description|keywords|og:*..." content="...">
- HTML 주석(기본: 치환, --comments 로 유지·삭제 선택)
- 숫자 문자 참조(&#54620; 등). 이름 있는 엔티티(&amp;, &nbsp;)는 유지한다.
- 선택: base64로 내장된 이미지(--images placeholder 일 때 같은 크기의 회색 그림으로 교체)

사용 예
    python deidentify_html.py 보고서.html                     # 보고서_deid.html 생성
    python deidentify_html.py 보고서.html -o 결과.html
    python deidentify_html.py 문서폴더 -r -o 결과폴더 --anon-names
    python deidentify_html.py 보고서.html --keep "button,nav,.toc"   # 메뉴·버튼 글자 유지
    python deidentify_html.py 보고서.html --keep-words "요약,근거,@ui_words.txt"
    python deidentify_html.py 보고서.html --only-terms "@names.txt"   # 지정한 단어만 치환
    python deidentify_html.py 보고서.html --keep-classes digit        # 숫자는 유지
    python deidentify_html.py 보고서.html --consistent                # 같은 단어 → 같은 가짜 단어
    python deidentify_html.py 보고서.html --images placeholder --check "홍길동,A-1234"

목록 인자(--keep, --keep-words, --only-terms, --check, --attrs)는 쉼표로 구분한다.
"@파일" 형식으로 주면 그 파일의 각 줄(또는 쉼표로 구분한 값)을 읽는다.

한계
- 정식 HTML 파서가 아니라 토크나이저 수준으로 처리한다. 닫는 태그가 생략된 요소는
  p, li, td 등 흔한 경우만 보정하므로, --keep 대상 요소는 닫는 태그가 있어야 정확하다.
- 그림 안의 글자는 읽지 못한다. --images placeholder 로 내장 이미지를 가리거나,
  외부 이미지는 보고서에 표시된 개수를 보고 따로 처리한다.
- JavaScript가 실행 중에 넣는 글자와 CSS content 속성의 글자는 바꾸지 않는다. 스크립트 안의
  문자열이 화면 문구인지 코드가 쓰는 데이터인지 정적으로 구분할 수 없어, 바꾸면 기능이 고장 날 수
  있기 때문이다. 남은 글자 수는 보고서의 경고로 확인한다.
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
INPUT_TEXT_TYPES = {'', 'text', 'search', 'email', 'tel', 'url', 'button', 'submit', 'reset'}

# 문서에 쓰인 글자가 너무 적을 때 보충하는 글자(KS X 1001 범위의 흔한 음절)
FALLBACK = {
    'latin-lower': 'abcdefghijklmnopqrstuvwxyz',
    'latin-upper': 'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
    'digit-ascii': '0123456789',
    'hangul': '가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허고노도로모보소오조초코'
              '토포호구누두루무부수우주추쿠투푸후그느드르므브스으즈츠크트프흐기니디리미비시이지치키티피히',
}
MIN_POOL = 8
MASK = {'hangul': '가', 'latin-lower': 'x', 'latin-upper': 'X', 'digit-ascii': '0'}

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
        return 'latin-lower' if c.islower() else 'latin-upper'
    try:
        script = unicodedata.name(c).split()[0]
    except ValueError:
        return None
    case = 'lower' if c.islower() else 'upper' if c.isupper() else ''
    return f'{script}-{case}'


def key_class(key):
    """--keep-classes 에 쓰는 분류 이름."""
    if key == 'hangul' or key.startswith('HANGUL'):
        return 'hangul'
    if key.startswith('digit'):
        return 'digit'
    if key.startswith('latin') or key.startswith('LATIN'):
        return 'latin'
    if key.startswith('CJK'):
        return 'cjk'
    if key.startswith(('HIRAGANA', 'KATAKANA')):
        return 'kana'
    return 'other'


# ---------------------------------------------------------------- 치환기


class Scrambler:
    def __init__(self, mode, rnd, keep_classes=(), consistent=False, keep_words=(), only_terms=()):
        self.mode = mode
        self.rnd = rnd
        self.keep_classes = set(keep_classes)
        self.consistent = consistent or bool(only_terms)
        self.collecting = True
        self.seen = {}
        self.pools = {}
        self.memo = {}
        self.changed = 0
        self.keep_re = _alternation(keep_words)
        self.terms_re = _alternation(only_terms)

    # 1차 실행(수집)이 끝난 뒤 호출한다.
    def finalize(self):
        self.collecting = False
        warnings, small = [], []
        for key, chars in self.seen.items():
            pool = sorted(chars)
            if len(pool) < MIN_POOL:
                if key in FALLBACK:
                    pool = sorted(set(pool) | set(FALLBACK[key]))
                    if key == 'hangul':
                        warnings.append('한글 글자 종류가 적어 흔한 음절로 보충했다'
                                        '(내장 폰트에 없으면 다른 글꼴로 표시될 수 있음).')
                else:
                    # 위첨자·원 숫자·그리스 문자처럼 드문 글자는 폰트에 없는 글자를 만들지 않도록
                    # 문서에 있던 글자끼리만 섞는다(한 종류뿐이면 그대로 남는다).
                    small.append(f'{key}({"".join(pool)})')
            self.pools[key] = pool
        if small:
            warnings.append('종류가 적은 글자는 문서에 있던 글자끼리만 섞었다: ' + ', '.join(small))
        return warnings

    def char(self, c):
        key = char_key(c)
        if key is None or key_class(key) in self.keep_classes:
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
        if self.collecting or not self.consistent:
            return ''.join(self.char(c) for c in w)
        if w not in self.memo:
            self.memo[w] = ''.join(self.char(c) for c in w)
        else:
            self.changed += sum(1 for c in w if char_key(c))
        return self.memo[w]

    def _plain(self, t):
        if self.terms_re is not None:
            return self.terms_re.sub(lambda m: self.word(m.group()), t)
        if self.keep_re is None:
            return WORD_RE.sub(lambda m: self.word(m.group()), t)
        parts = self.keep_re.split(t)
        return ''.join(p if i % 2 else WORD_RE.sub(lambda m: self.word(m.group()), p)
                       for i, p in enumerate(parts))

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
        if not body.startswith('#') or self.terms_re is not None:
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
        self.external_images = 0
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
        if not (an in opts.attrs or (meta_text and an == 'content') or (input_value and an == 'value')):
            return am.group(0)
        q = val[0] if val[0] in '"\'' else ''
        inner = val[1:-1] if q else val
        new = sc.text(inner)
        if new != inner:
            stats.attrs += 1
        return am.group('pre') + am.group('name') + am.group('eq') + q + new + q

    return '<' + m.group(2) + ATTR_RE.sub(fix, attrs) + '>'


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

        if name == 'img' and not (_attr_value(attrs, 'src') or 'data:').startswith('data:'):
            stats.external_images += 1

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

    sc = Scrambler(args.mode, random.Random(seed), args.keep_classes, args.consistent,
                   args.keep_words, args.only_terms)
    transform(html, sc, args, Stats())          # 1차: 치환할 글자 수집
    warnings = sc.finalize()
    result = transform(html, sc, args, stats)   # 2차: 치환

    if args.images == 'keep':
        n_img = len(re.findall(r'data:image/(?!svg)', html, re.I))
        if n_img:
            warnings.append(f'내장 이미지 {n_img}개를 바꾸지 않았다. 그림 안에 글자가 있으면 --images placeholder 를 쓴다.')
    if stats.images_unknown:
        warnings.append(f'크기를 읽지 못한 이미지 {stats.images_unknown}개는 300x150 그림으로 바꿨다.')
    if stats.external_images:
        warnings.append(f'외부 파일을 가리키는 <img> {stats.external_images}개는 바꾸지 않았다.')
    if stats.raw_letters:
        warnings.append(f'<script>/<style> 안의 비ASCII 글자 {stats.raw_letters}자는 바꾸지 않았다(UI 문구, CSS content 등).')

    checks = []
    for term in args.check + args.only_terms:
        if term not in [c[0] for c in checks]:
            checks.append((term, visible_count(result, term)))

    if not args.dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(result.encode(enc, errors='xmlcharrefreplace'))

    print(f'\n[{src.name}] -> {dst if not args.dry_run else "(dry-run, 저장 안 함)"}')
    print(f'  인코딩 {enc}, 시드 {seed}, 치환한 글자 {sc.changed:,}자, 속성 {stats.attrs}개, '
          f'주석 {stats.comments}개, 이미지 {stats.images}개, 유지 영역 {stats.kept_regions}개')
    if len(result) != len(html):
        print(f'  문서 길이 {len(html):,} -> {len(result):,}자(이미지·주석 처리로 달라짐)')
    for w in warnings:
        print('  경고:', w)
    for term, cnt in checks:
        print(f'  확인: "{term}" {cnt}회 남음' + ('' if cnt == 0 else '  <-- 확인 필요'))
    return all(cnt == 0 for _, cnt in checks)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(
        description='HTML 문서 비식별화: 레이아웃은 유지하고 글자를 무의미한 글자로 바꾼다.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='자세한 설명은 이 파일 맨 위의 설명을 본다. 목록 인자는 쉼표로 구분하고 "@파일"로 읽을 수 있다.')
    ap.add_argument('inputs', nargs='+', help='HTML 파일 또는 폴더')
    ap.add_argument('-o', '--output', help='결과 파일(입력이 파일 하나일 때) 또는 결과 폴더')
    ap.add_argument('-r', '--recursive', action='store_true', help='폴더의 하위 폴더까지 처리')
    ap.add_argument('--suffix', default='_deid', help='결과 파일 이름 뒤에 붙일 말(기본: _deid)')
    ap.add_argument('--anon-names', action='store_true', help='결과 파일 이름을 deid_001.html 형식으로 바꿈')
    ap.add_argument('--mode', choices=('scramble', 'mask'), default='scramble',
                    help='scramble: 무작위 글자(기본), mask: 같은 글자 반복(가가가, xxx, 000)')
    ap.add_argument('--seed', type=int, help='난수 시드. 같은 시드면 같은 결과(기본: 매번 무작위)')
    ap.add_argument('--consistent', action='store_true', help='같은 단어는 문서 안에서 같은 가짜 단어로 바꿈')
    ap.add_argument('--keep', action='append', default=[], metavar='SELECTORS',
                    help='글자를 유지할 요소. 예: "button,nav,.toc,#menu,pre.code"')
    ap.add_argument('--keep-words', action='append', default=[], metavar='WORDS',
                    help='그대로 둘 단어. 예: "요약,근거,@ui_words.txt"')
    ap.add_argument('--only-terms', action='append', default=[], metavar='TERMS',
                    help='이 단어들만 치환하고 나머지는 유지(이름 목록 등). 같은 단어는 같은 가짜 단어가 됨')
    ap.add_argument('--keep-classes', default='', metavar='CLASSES',
                    help='치환하지 않을 문자 분류: hangul, latin, digit, cjk, kana, other. 예: "digit,latin"')
    ap.add_argument('--attrs', default=DEFAULT_ATTRS, help='치환할 속성 이름 목록')
    ap.add_argument('--comments', choices=('scramble', 'remove', 'keep'), default='scramble',
                    help='HTML 주석 처리(기본: scramble)')
    ap.add_argument('--images', choices=('keep', 'placeholder'), default='keep',
                    help='placeholder: base64 내장 이미지를 같은 크기의 회색 그림으로 교체')
    ap.add_argument('--check', action='append', default=[], metavar='TERMS',
                    help='결과에 남으면 안 되는 단어. 남은 횟수를 보고하고, 남으면 종료 코드 1')
    ap.add_argument('--encoding', help='입력 인코딩 강제 지정(기본: 자동 감지, 같은 인코딩으로 저장)')
    ap.add_argument('--dry-run', action='store_true', help='저장하지 않고 보고서만 출력')
    args = ap.parse_args(argv)

    args.keep = parse_selectors(split_list(args.keep))
    args.keep_words = split_list(args.keep_words)
    args.only_terms = split_list(args.only_terms)
    args.check = split_list(args.check)
    args.attrs = {a.lower() for a in split_list([args.attrs])}
    args.keep_classes = set(split_list([args.keep_classes]))
    bad = args.keep_classes - {'hangul', 'latin', 'digit', 'cjk', 'kana', 'other'}
    if bad:
        ap.error(f'알 수 없는 문자 분류: {", ".join(sorted(bad))}')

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
