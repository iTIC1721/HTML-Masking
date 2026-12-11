"""Tests for mask_html.py (standard library unittest).

Run: python -m unittest discover -s tests -v
"""
import base64
import contextlib
import datetime
import importlib.util
import io
import json
import random
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('mask_html', ROOT / 'mask_html.py')
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)

TEXT_ATTR_RE = re.compile(r'\s(title|alt|aria-label|content|value|placeholder|href|action)="[^"]*"')
HANGUL_RE = re.compile(r'[가-힣]+')

try:
    import faker  # noqa: F401
    HAS_FAKER = True
except ImportError:
    HAS_FAKER = False


def tags(s):
    """Tags without the replaced attribute values and comments (for comparing structure)."""
    s = re.sub(r'<!--.*?-->', '', s, flags=re.S)
    return [TEXT_ATTR_RE.sub('', t) for t in re.findall(r'<[^>]*>', s)]


def shape(s):
    """Character count and positions of spaces and punctuation (the layout shape)."""
    return re.sub(r'\w', 'w', s)


def png(w, h):
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    raw = b''.join(b'\x00' + b'\xff\x00\x00' * w for _ in range(h))
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    return base64.b64encode(data).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_tool(self, html, *args, name='in.html', encoding='utf-8', out='out.html'):
        src = self.tmp / name
        src.write_bytes(html.encode(encoding))
        dst = self.tmp / out
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = D.main([str(src), '-o', str(dst), *args])
        text = dst.read_bytes().decode(encoding) if dst.exists() else None
        return text, buf.getvalue(), code


DOC = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>홍길동 보고서</title>'
       '<meta name="author" content="홍길동"><meta name="viewport" content="width=device-width">'
       '<style>.a::after{content:"옆으로"}</style></head><body>'
       '<h1 class="x" title="담당 홍길동" data-x="a>b">홍길동 님의 결과 &amp; 요약</h1>'
       '<p>인턴은 12/11 기한 요청 4건을 모두 조치했고, 개발팀이 지시한 일을 진행 중입니다.</p>'
       '<p>숫자 참조 &#54861;&#44600;&#46041; 와 &nbsp; 엔티티'
       '<p>닫는 태그 없는 문단 <b>굵게</b>'
       '<nav class="menu"><a href="#a">메뉴 하나</a></nav>'
       '<button>인쇄</button><input type="text" value="홍길동"><input type="hidden" value="secret">'
       '<svg><text x="0" y="10">그림 글자 홍길동</text></svg>'
       '<textarea>메모 홍길동</textarea><script>var t="스크립트 문구";</script>'
       '<!-- 작성자 홍길동 --></body></html>')


class TestLayout(Base):
    def test_structure_and_shape_preserved(self):
        out, _, code = self.run_tool(DOC, '--seed', '1', '--comments', 'scramble')
        self.assertEqual(code, 0)
        self.assertEqual(len(out), len(DOC))
        self.assertEqual(tags(out), tags(DOC))
        self.assertEqual(shape(out), shape(DOC))

    def test_no_original_words_remain(self):
        out, _, _ = self.run_tool(DOC, '--seed', '2')
        body = lambda s: re.sub(r'<script>.*?</script>|<style>.*?</style>', '', s, flags=re.S)
        original = set(HANGUL_RE.findall(body(DOC)))
        produced = set(HANGUL_RE.findall(body(out)))
        self.assertEqual(original & produced, set())
        self.assertNotIn('홍길동', out.replace('var t="스크립트 문구"', ''))

    def test_entities_and_attributes(self):
        out, _, _ = self.run_tool(DOC, '--seed', '1')
        self.assertIn('&amp;', out)
        self.assertIn('&nbsp;', out)
        self.assertNotIn('&#54861;', out)
        self.assertRegex(out, r'(&#\d+;){3}')
        self.assertIn('data-x="a>b"', out)
        self.assertIn('content="width=device-width"', out)
        self.assertIn('type="hidden" value="secret"', out)
        self.assertNotIn('content="홍길동"', out)

    def test_script_and_style_untouched(self):
        out, report, _ = self.run_tool(DOC, '--seed', '1')
        self.assertIn('<script>var t="스크립트 문구";</script>', out)
        self.assertIn('content:"옆으로"', out)
        self.assertIn('<script>/<style>', report)

    def test_keep_selector_and_words(self):
        out, _, _ = self.run_tool(DOC, '--seed', '1', '--keep', 'button,nav.menu')
        self.assertIn('<button>인쇄</button>', out)
        self.assertIn('메뉴 하나', out)
        self.assertNotIn('닫는 태그 없는 문단', out)
        out, _, _ = self.run_tool('<p>요약 홍길동 근거</p>', '--keep-words', '요약,근거')
        self.assertRegex(out, r'^<p>요약 [가-힣]{3} 근거</p>$')

    def test_comments_modes(self):
        html = '<p>본문</p><!-- 작성자 홍길동 -->'
        self.assertNotIn('<!--', self.run_tool(html)[0])                       # default: remove
        self.assertIn('<!-- 작성자 홍길동 -->', self.run_tool(html, '--comments', 'keep')[0])
        self.assertNotIn('홍길동', self.run_tool(html, '--comments', 'scramble')[0])


class TestLorem(Base):
    def test_sentence_end_and_style(self):
        html = '<p>가나다 라마바사 아자차카타 파하거너.</p>'
        for style, end in (('formal', '니다'), ('plain', '다'), ('polite', '요')):
            for seed in range(8):
                out, _, _ = self.run_tool(html, '--seed', str(seed), '--style', style)
                last = re.search(r'([가-힣]+)\.</p>', out).group(1)
                self.assertTrue(last.endswith(end), (style, last))

    def test_labels_are_bare_nouns(self):
        nouns = set(D.KO_NOUNS)
        compound = re.compile('^(%s)+$' % '|'.join(sorted(nouns | set(D.KO_NOUN_SUFFIX), key=len, reverse=True)))
        for seed in range(6):
            out, _, _ = self.run_tool('<td>결제 연동</td><th>회원 가입 화면</th>', '--seed', str(seed))
            for word in HANGUL_RE.findall(out):
                self.assertRegex(word, compound)          # nouns only, no particles or predicates

    def test_connective_before_comma(self):
        ends = tuple(D.KO_CONNECT + D.KO_CONNECT_BE + ['과', '와'])
        for seed in range(6):
            out, _, _ = self.run_tool('<p>가나다라 마바사아, 자차카 타파하.</p>', '--seed', str(seed))
            word = re.search(r'([가-힣]+),', out).group(1)
            self.assertTrue(word.endswith(ends), word)

    def test_particles_follow_final_consonant(self):
        rng = random.Random(0)
        for noun in ['사과', '책', '서율', '값']:
            for _ in range(20):
                p = D._pick_particle(noun, D.KO_PARTICLE_1, rng)
                if D.final_class(noun) == 'none':
                    self.assertNotIn(p, ('은', '이', '을', '과'))
                else:                                           # with a final, including rieul
                    self.assertNotIn(p, ('는', '가', '를', '와'))
            p2 = {D._pick_particle(noun, [('으로', '로', '로')], rng)}
            self.assertEqual(p2, {'으로'} if D.final_class(noun) == 'other' else {'로'})

    def test_counter_after_digits(self):
        out, _, _ = self.run_tool('<p>요청 4건을 처리</p>', '--seed', '3')
        m = re.search(r'(\d)([가-힣])([가-힣]) ', out)
        self.assertIn(m.group(2), D.KO_COUNTERS)

    def test_latin_lorem_words(self):
        out, _, _ = self.run_tool('<p>Hello world API report</p>', '--seed', '4')
        words = re.findall(r'[A-Za-z]+', out[3:-4])
        self.assertEqual([len(w) for w in words], [5, 5, 3, 6])
        self.assertTrue(words[0][0].isupper() and words[0][1:].islower())
        self.assertTrue(words[2].isupper())
        for w in words:
            self.assertIn(w.lower(), D.LOREM_WORDS)

    def test_dates_times_units_valid_and_unrelated(self):
        html = '<p>2026-12-10 14:30, 12월 31일 09시, 2026년, 85.71%, 100%</p>'
        out, _, _ = self.run_tool(html, '--seed', '5')
        m = re.match(r'<p>(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d), (\d\d)월 (\d\d)일 (\d\d)시, (\d{4})년, '
                     r'(\d\d)\.(\d\d)%, (\d{3})%</p>', out)
        self.assertIsNotNone(m, out)
        y, mo, d, h, mi, mo2, d2, hh, y2 = (int(m.group(i)) for i in range(1, 10))
        self.assertTrue(1 <= mo <= 12 and 1 <= d <= 28 and 0 <= h <= 23 and 0 <= mi <= 59)
        self.assertTrue(10 <= mo2 <= 12 and 10 <= d2 <= 28 and 0 <= hh <= 23)
        self.assertNotIn(2026, (y, y2))
        self.assertEqual(m.group(12), '100')

    def test_units_with_particles(self):
        html = '<p>3월 20일까지, 4월에는, 7시쯤, 2026년부터 3시간 동안 5분기 회의</p>'
        for seed in range(6):
            out, _, _ = self.run_tool(html, '--seed', str(seed))
            m = re.match(r'<p>(\d)월 (\d\d)일까지, (\d)월에는, (\d)시쯤, (\d{4})년부터 ', out)
            self.assertIsNotNone(m, out)                # the unit and its particle stay together
            mo, d, mo2, h, y = (int(m.group(i)) for i in range(1, 6))
            self.assertTrue(1 <= mo <= 9 and 10 <= d <= 28 and 1 <= mo2 <= 9 and 0 <= h <= 9 and y != 2026)
            self.assertNotIn('시간', out)              # 3시간 and 5분기 are words, not units
            self.assertNotIn('분기', out)

    def test_font_subset_respected(self):
        syllables = ''.join(chr(0xAC00 + i * 37) for i in range(300))
        words = ' '.join(syllables[i:i + 3] for i in range(0, 300, 3))
        out, _, _ = self.run_tool(f'<p>{words}.</p><p>가나 다라마 바사아자.</p>', '--seed', '6')
        allowed = set(syllables) | set('가나다라마바사아자')
        self.assertLessEqual(set(''.join(HANGUL_RE.findall(out))), allowed)

    def test_check_terms_never_generated(self):
        html = '<p>' + ' '.join(['가나다라'] * 300) + '</p>'
        out, _, code = self.run_tool(html, '--seed', '7', '--check', '정보,사업')
        self.assertEqual(code, 0)
        self.assertNotIn('정보', out)
        self.assertNotIn('사업', out)


class TestModes(Base):
    def test_mask_mode(self):
        out, _, _ = self.run_tool('<p>홍길동 abc ABC 123</p>', '--level', '3', '--repeat')
        self.assertEqual(out, '<p>가가가 xxx XXX 000</p>')

    def test_scramble_latin_width_groups(self):
        src = '<p>Lorem ipsum milling willow ITEM</p>'
        out, _, _ = self.run_tool(src, '--seed', '3', '--level', '3')
        for a, b in zip(src, out):
            if a.isascii() and a.isalpha() and a not in '<>p/':
                self.assertEqual(D.LATIN_GROUP[a], D.LATIN_GROUP[b], (a, b))


class TestIO(Base):
    def test_check_exit_code(self):
        _, report, code = self.run_tool('<p>김철수</p>', '--keep-words', '김철수', '--check', '김철수')
        self.assertEqual(code, 1)
        self.assertIn('"김철수" found 1 time(s)', report)

    def test_same_path_guard(self):
        src = self.tmp / 'a.html'
        src.write_text('<p>홍길동</p>', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            code = D.main([str(src), '-o', str(src)])
        self.assertEqual(code, 1)
        self.assertEqual(src.read_text(encoding='utf-8'), '<p>홍길동</p>')

    def test_cp949_roundtrip(self):
        html = '<html><head><meta charset="euc-kr"></head><body><p>한글 문서 홍길동</p></body></html>'
        out, report, _ = self.run_tool(html, encoding='cp949')
        self.assertIn('euc-kr', report)
        self.assertIn('<meta charset="euc-kr">', out)
        self.assertNotIn('홍길동', out)

    def test_batch_folder_anon_names(self):
        folder = self.tmp / 'docs' / 'sub'
        folder.mkdir(parents=True)
        (folder / '홍길동_보고서.html').write_text('<p>가나다</p>', encoding='utf-8')
        (self.tmp / 'docs' / 'b.html').write_text('<p>라마바</p>', encoding='utf-8')
        out_dir = self.tmp / 'out'
        with contextlib.redirect_stdout(io.StringIO()):
            code = D.main([str(self.tmp / 'docs'), '-r', '-o', str(out_dir), '--anon-names'])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ['masked_001.html', 'masked_002.html'])

    def test_images_placeholder_by_default(self):
        html = f'<img alt="사진" src="data:image/png;base64,{png(37, 23)}">'
        out, _, _ = self.run_tool(html)
        data = re.search(r'svg\+xml;base64,([^"]+)', out).group(1)
        self.assertIn('width="37" height="23"', base64.b64decode(data).decode())
        out, _, _ = self.run_tool(html, '--images', 'keep')
        self.assertIn('data:image/png;base64,', out)

    def test_seed_not_printed(self):
        _, report, _ = self.run_tool('<p>홍길동</p>', '--seed', '123456')
        self.assertNotIn('123456', report)
        self.assertNotIn('seed', report.lower())


class TestUrls(Base):
    HTML = ('<link href="css/site.css"><img src="photo.jpg"><a href="#sec">안</a>'
            '<a href="https://intranet.example.com/user/hong?id=42">밖</a>'
            '<a href="mailto:gdhong@example.com">메일</a><a href="javascript:void(0)">버튼</a>')

    def test_nav_urls_replaced_resources_kept(self):
        out, report, _ = self.run_tool(self.HTML, '--seed', '2')
        self.assertIn('href="css/site.css"', out)
        self.assertIn('src="photo.jpg"', out)
        self.assertIn('href="#sec"', out)
        self.assertIn('href="javascript:void(0)"', out)
        self.assertNotIn('hong', out)
        self.assertNotIn('intranet', out)
        self.assertRegex(out, r'href="https://[a-z]+\.[a-z]+\.[a-z]+/[a-z]+/[a-z]+\?[a-z]+=\d\d"')
        self.assertRegex(out, r'href="mailto:[a-z]+@[a-z]+\.[a-z]+"')
        self.assertIn('external resource URLs', report)

    def test_urls_keep(self):
        out, _, _ = self.run_tool(self.HTML, '--urls', 'keep')
        self.assertIn('https://intranet.example.com/user/hong?id=42', out)


class TestDatesNumbers(Base):
    def test_date_formats_and_weekday(self):
        html = ('<p>2026-12-10, 2026년 12월 18일 금요일, Dec 10, 2026 (Thu), 12월 31일, '
                '2026.09.08, 회의 14:30, 88.5%, 2026년</p>')
        out, _, _ = self.run_tool(html, '--shift-dates', '--date-shift-range', '10:10', '--no-keep-weekday',
                                  '--level', '1')
        self.assertEqual(out, '<p>2026-12-20, 2026년 12월 28일 월요일, Dec 20, 2026 (Sun), 1월 10일, '
                              '2026.09.18, 회의 14:30, 88.5%, 2026년</p>')

    def test_keep_weekday(self):
        html = '<p>2026-12-10 (목)</p>'
        out, _, _ = self.run_tool(html, '--shift-dates', '--keep-weekday', '--level', '1')
        m = re.search(r'(\d{4})-(\d\d)-(\d\d) \((.)\)', out)
        d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        self.assertEqual(d.weekday(), 3)
        self.assertEqual(m.group(4), '목')
        self.assertNotEqual(d, datetime.date(2026, 12, 10))

    def test_md_dates_vs_fractions(self):
        html = '<p>보고 2026-12-03, 일정 12/10, 진행 42/49, 완료 42개, 만점 4/4</p>'
        out, _, _ = self.run_tool(html, '--shift-dates', '--date-shift-range', '7:7', '--md-dates',
                                  '--numbers', 'consistent', '--level', '1', '--key', 'k')
        self.assertIn('일정 12/17', out)
        m = re.search(r'진행 (\d+)/(\d+), 완료 (\d+)개, 만점 (\d+)/(\d+)', out)
        self.assertEqual(m.group(1), m.group(3))          # same number -> same fake number
        self.assertEqual(m.group(4), m.group(5))
        self.assertEqual(len(m.group(1)), 2)

    def test_consistent_number_format(self):
        html = '<p>금액 1,234,500원, 번호 007호, 소수 3.18, 시각 09:30, 비율 85.71%, 코드 V12, R-41</p>'
        out, _, _ = self.run_tool(html, '--numbers', 'consistent', '--level', '1', '--key', 'k')
        self.assertRegex(out, r'금액 \d,\d{3},\d{3}원')
        self.assertRegex(out, r'번호 0\d\d호')
        self.assertRegex(out, r'소수 \d\.\d\d,')
        self.assertIn('시각 09:30', out)
        self.assertIn('비율 85.71%', out)
        self.assertIn('코드 V12, R-41', out)             # numbers attached to Latin letters are IDs: kept
        self.assertNotIn('1,234,500', out)

    def test_key_reproducible_and_seed_warning(self):
        html = '<p>2026-12-10 홍길동 42개</p>'
        common = ['--people', '홍길동', '--level', '1']
        a = self.run_tool(html, *common, '--key', 'k', '--seed', '1', out='a.html')[0]
        b = self.run_tool(html, *common, '--key', 'k', '--seed', '2', out='b.html')[0]
        c = self.run_tool(html, *common, '--key', 'other', out='c.html')[0]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        _, report, _ = self.run_tool(html, *common, '--seed', '5')
        self.assertIn('warning: fake values were fixed with --seed and no --key', report)

    def test_shift_range_validation(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            self.run_tool('<p>2026-12-10</p>', '--shift-dates', '--date-shift-range', '1:3')


class TestPseudonyms(Base):
    def test_names_orgs_and_variants(self):
        html = ('<p>홍길동님, 길동 씨, 주식회사 한빛전자, 한빛전자, (주)미래, 미래 사업, '
                'Jane Doe, Jane</p>')
        out, report, code = self.run_tool(
            html, '--people', '홍길동,Jane Doe', '--orgs', '주식회사 한빛전자,(주)미래', '--level', '1', '--key', 'k')
        self.assertEqual(code, 0)
        self.assertNotIn('홍길동', out)
        self.assertNotIn('한빛전자', out)
        self.assertNotIn('Jane Doe', out)
        self.assertIn('길동 씨', out)          # name parts are not replaced by default
        self.assertIn('미래 사업', out)        # two-character short forms are not replaced
        self.assertIn(', Jane</p>', out)
        self.assertRegex(out, r'<p>[가-힣]{3}님, ')
        self.assertRegex(out, r'주식회사 [가-힣]{2}전자, [가-힣]{2}전자, \(주\)[가-힣]{2}, ')
        out2, _, _ = self.run_tool(html, '--people', '홍길동,Jane Doe', '--name-variants', '--level', '1',
                                   '--key', 'k', out='v.html')
        self.assertNotIn('길동 씨', out2)
        self.assertNotIn(', Jane</p>', out2)

    def test_text_keep_changes_only_names(self):
        html = '<p title="홍길동">홍길동이 2026-12-10에 쓴 글. abc 123</p>'
        out, _, _ = self.run_tool(html, '--people', '홍길동', '--level', '1', '--key', 'k',
                                  '--numbers', 'keep', '--no-shift-dates')
        self.assertEqual(len(out), len(html))
        diff = [i for i, (x, y) in enumerate(zip(html, out)) if x != y]
        name_pos = [m.start() + k for m in re.finditer('홍길동', html) for k in range(3)]
        self.assertTrue(set(diff) <= set(name_pos))

    def test_mapping_and_restore_roundtrip(self):
        html = '<p>홍길동과 주식회사 한빛전자</p>'
        mapping = self.tmp / 'map.json'
        out, _, _ = self.run_tool(html, '--people', '홍길동', '--orgs', '주식회사 한빛전자', '--level', '1',
                                  '--mapping-out', str(mapping))
        data = json.loads(mapping.read_text(encoding='utf-8'))
        fake_person = data['people']['홍길동']
        fake_org = data['orgs']['주식회사 한빛전자']
        self.assertIn(fake_person, out)
        answer = self.tmp / 'answer.txt'
        answer.write_text(f'{fake_person} 님은 {fake_org}와 계약한다.', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            D.main([str(answer), '--restore', str(mapping)])
        restored = (self.tmp / 'answer_restored.txt').read_text(encoding='utf-8')
        self.assertEqual(restored, '홍길동 님은 주식회사 한빛전자와 계약한다.')

    @unittest.skipUnless(HAS_FAKER, 'Faker is not installed')
    def test_faker_path(self):
        p = D.Pseudonymizer(1, key='k', people=['홍길동', '남궁민수', 'Jane Doe'])
        self.assertTrue(p.faker)
        self.assertRegex(p.mapping['홍길동'], r'^[가-힣]{3}$')
        self.assertRegex(p.mapping['남궁민수'], r'^[가-힣]{4}$')
        self.assertRegex(p.mapping['Jane Doe'], r'^[A-Za-z\'.-]+ [A-Za-z\'.-]+$')
        self.assertEqual(D.final_class(p.mapping['홍길동']), 'other')
        self.assertEqual(D.final_class(p.mapping['남궁민수']), 'none')
        q = D.Pseudonymizer(2, key='k', people=['홍길동'])
        self.assertEqual(p.mapping['홍길동'], q.mapping['홍길동'])


class TestDetect(Base):
    HTML = ('<p>메일 gd.hong@example.co.kr, 휴대폰 010-1234-5678, 대표 02-345-6789, '
            '국제 +82-10-9876-5432, 고객센터 1588-1234, 주민 900101-1234567, 새 번호 211015-4123456, '
            '잘못된 날짜 991332-1234567, 카드 4111-1111-1111-1111, 무효 카드 1234-5678-9012-3456, '
            '사업자 220-81-62517, 무효 사업자 123-45-67890, 면허 11-23-456789-01, '
            '서버 192.168.0.10, 주문번호 20261210123456</p>')
    VALID = ['gd.hong@example.co.kr', '010-1234-5678', '02-345-6789', '+82-10-9876-5432', '1588-1234',
             '900101-1234567', '211015-4123456', '4111-1111-1111-1111', '220-81-62517', '11-23-456789-01']
    INVALID = ['991332-1234567', '1234-5678-9012-3456', '123-45-67890', '20261210123456']

    def test_detect_all_replaces_valid_only(self):
        out, report, code = self.run_tool(self.HTML, '--detect', 'all', '--level', '1', '--key', 'k',
                                          '--numbers', 'keep', '--no-shift-dates')
        self.assertEqual(code, 0)
        for v in self.VALID:
            self.assertNotIn(v, out)
        for v in self.INVALID:
            self.assertIn(v, out)
        self.assertIn('192.168.0.10', out)          # "all" does not include ip
        for v in self.VALID:                         # detected values are never printed in the report
            self.assertNotIn(v, report)

    def test_formats_preserved_and_fakes_invalid(self):
        out, _, _ = self.run_tool(self.HTML, '--detect', 'all,ip', '--level', '1', '--key', 'k')
        self.assertRegex(out, r'메일 [a-z]{2}\.[a-z]{4}@[a-z]{7}\.[a-z]{2}\.kr,')
        self.assertRegex(out, r'휴대폰 010-[1-9]\d{3}-\d{4},')
        self.assertRegex(out, r'국제 \+82-10-\d{4}-\d{4},')
        card = re.search(r'카드 (\d{4}-\d{4}-\d{4}-\d{4}),', out).group(1)
        self.assertFalse(D._luhn_ok(card.replace('-', '')))
        rrn = re.search(r'주민 (\d{6}-\d{7}),', out).group(1).replace('-', '')
        self.assertTrue(D._rrn_ok(rrn))
        self.assertFalse(D._rrn_old_checksum_ok(rrn))
        biz = re.search(r'사업자 (\d{3}-\d{2}-\d{5}),', out).group(1).replace('-', '')
        self.assertFalse(D._bizno_ok(biz))
        self.assertNotIn('192.168.0.10', out)
        self.assertRegex(out, r'서버 \d{3}\.\d{3}\.\d\.\d\d,')

    def test_detected_restore_and_script_leftover(self):
        html = self.HTML + '<script>var o="gd.hong@example.co.kr";</script>'
        mapping = self.tmp / 'm.json'
        out, report, code = self.run_tool(html, '--detect', 'email,phone', '--level', '1',
                                          '--numbers', 'keep', '--no-shift-dates', '--mapping-out', str(mapping))
        self.assertEqual(code, 1)                    # exit code 1 when a value remains inside <script>
        self.assertRegex(report, r'check: 1 of \d+ detected values remain')
        data = json.loads(mapping.read_text(encoding='utf-8'))
        self.assertIn('gd.hong@example.co.kr', data['email'])
        restored, count = D.restore_text(out, data)
        self.assertEqual(restored, html)

    def test_unknown_detect_type(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            self.run_tool('<p>x</p>', '--detect', 'passport')


class TestParticles(Base):
    """The final consonant class is kept so that the particle after a replaced word still fits."""

    def test_final_class(self):
        self.assertEqual(D.final_class('철수'), 'none')
        self.assertEqual(D.final_class('서율'), 'rieul')
        self.assertEqual(D.final_class('길동'), 'other')
        self.assertIsNone(D.final_class('Jane'))
        self.assertEqual(D.number_final_class('3'), 'other')      # read 삼
        self.assertEqual(D.number_final_class('7'), 'rieul')      # read 칠
        self.assertEqual(D.number_final_class('4'), 'none')       # read 사
        self.assertEqual(D.number_final_class('1,000'), 'other')  # read 천
        self.assertEqual(D.number_final_class('2', '5'), 'none')  # read 이 점 오

    def test_names_keep_final_class(self):
        names = ['홍길동', '김철수', '박서율', '최민', '남궁민수', '이하나']
        orgs = ['미래학교', '한빛', '주식회사 한빛']
        p = D.Pseudonymizer(1, key='k', people=names, orgs=orgs)
        for n in names + orgs:
            self.assertEqual(D.final_class(p.mapping[n]), D.final_class(n), (n, p.mapping[n]))

    def test_numbers_keep_final_class(self):
        dn = D.DateNumberTransformer(1, key='k', numbers='consistent')
        dn.end_collect()
        dn.fallback = lambda s: s
        for num in ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '100', '2.5', '1,234', '42']:
            out = dn.apply(num, dn.fallback, False)
            ip, _, dp = out.partition('.')
            oip, _, odp = num.partition('.')
            self.assertEqual(D.number_final_class(ip, dp), D.number_final_class(oip, odp), (num, out))
            self.assertNotEqual(out, num)

    def test_sentence_particles_unchanged(self):
        html = '<p>홍길동이 김철수를 만났고, 박서율과 3을 더했다.</p>'
        out, _, _ = self.run_tool(html, '--people', '홍길동,김철수,박서율', '--numbers', 'consistent',
                                  '--level', '1', '--key', 'k')
        m = re.fullmatch(r'<p>([가-힣]{3})이 ([가-힣]{3})를 만났고, ([가-힣]{3})과 (\d)을 더했다\.</p>', out)
        self.assertIsNotNone(m, out)
        self.assertEqual(D.final_class(m.group(1)), 'other')
        self.assertEqual(D.final_class(m.group(2)), 'none')
        self.assertEqual(D.final_class(m.group(3)), 'rieul')
        self.assertEqual(D.number_final_class(m.group(4)), 'other')


class TestLevels(Base):
    def test_level1_defaults_warn_when_little_changes(self):
        _, report, _ = self.run_tool('<p>내용만 있는 문서</p>', '--level', '1')
        self.assertIn('Nothing changed at level 1', report)
        out, report, _ = self.run_tool('<p>회의 2026-12-10, 참석 12명</p>', '--level', '1', out='b.html')
        self.assertIn('No names were changed', report)
        self.assertNotIn('2026-12-10', out)
        self.assertNotIn('12명', out)

    def test_level1_only_options_rejected_elsewhere(self):
        for lv in ('2', '3'):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                self.run_tool('<p>홍길동</p>', '--level', lv, '--people', '홍길동')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            self.run_tool('<p>홍길동</p>', '--repeat')

    def test_three_levels_on_same_text(self):
        html = '<p>담당 홍길동(gd.hong@example.co.kr)이 2026-12-10에 42건을 검토했다.</p>'
        l1, _, _ = self.run_tool(html, '--level', '1', '--people', '홍길동', '--key', 'k', out='1.html')
        l2, _, _ = self.run_tool(html, '--level', '2', '--seed', '1', out='2.html')
        l3, _, _ = self.run_tool(html, '--level', '3', '--seed', '1', out='3.html')
        m = re.fullmatch(r'<p>담당 [가-힣]{3}\([a-z]{2}\.[a-z]{4}@[a-z]{7}\.[a-z]{2}\.kr\)이 '
                         r'(\d{4}-\d\d-\d\d)에 (\d\d)건을 검토했다\.</p>', l1)
        self.assertIsNotNone(m, l1)                  # level 1 defaults: dates shifted, numbers changed
        self.assertNotEqual(m.group(1), '2026-12-10')
        self.assertNotEqual(m.group(2), '42')
        self.assertNotIn('홍길동', l1)
        for out in (l2, l3):
            self.assertEqual(shape(out), shape(html))
            self.assertNotIn('검토했다', out)
            self.assertNotIn('2026', out)
        self.assertTrue(set(HANGUL_RE.findall(l2)).isdisjoint(HANGUL_RE.findall(html)))


class TestEnglish(Base):
    """English text: contractions, ordinals, long words, calendar words, dates and names."""

    def test_level2_contractions_and_ordinals(self):
        html = "<p>The CEO's plan isn't done; we're on the 3rd step.</p>"
        for seed in range(6):
            out, _, _ = self.run_tool(html, '--seed', str(seed))
            self.assertEqual(shape(out), shape(html))
            m = re.fullmatch(r"<p>[A-Z][a-z]{2} [A-Z]{3}'s [a-z]{4} [a-z]{2}n't [a-z]{4}; [a-z]{2}'re [a-z]{2} "
                             r"[a-z]{3} (\d)(st|nd|rd|th) [a-z]{4}\.</p>", out)
            self.assertIsNotNone(m, out)
            self.assertEqual(m.group(2), D._ordinal(int(m.group(1))))

    def test_level2_long_word(self):
        for seed in range(6):
            out, _, _ = self.run_tool('<p>Internationalization</p>', '--seed', str(seed))
            word = re.fullmatch(r'<p>([A-Z][a-z]{19})</p>', out).group(1)
            self.assertTrue(word.endswith(tuple(D.LATIN_ENDINGS)), word)

    def test_level2_english_dates(self):
        html = '<p>Monday, March 3, 2027 and 3 March 2027, 12/10/2026, 25/12/2026, in 2019.</p>'
        for seed in range(6):
            out, _, _ = self.run_tool(html, '--seed', str(seed))
            self.assertEqual(shape(out), shape(html))
            m = re.fullmatch(r'<p>(\w+), (\w+) (\d), (\d{4}) [a-z]{3} (\d) (\w+) (\d{4}), (\d\d)/(\d\d)/(\d{4}), '
                             r'(\d\d)/(\d\d)/(\d{4}), [a-z]{2} (\d{4})\.</p>', out)
            self.assertIsNotNone(m, out)
            self.assertIn(m.group(1), ('Friday', 'Sunday'))           # another weekday of the same length
            self.assertEqual({m.group(2), m.group(6)}, {'April'})     # another month of the same length
            datetime.date(int(m.group(4)), 4, int(m.group(3)))
            datetime.date(int(m.group(10)), int(m.group(8)), int(m.group(9)))
            datetime.date(int(m.group(10)), int(m.group(9)), int(m.group(8)))   # both parts under 13
            datetime.date(int(m.group(13)), int(m.group(12)), int(m.group(11)))  # day first, like 25/12
            for y in (m.group(4), m.group(7), m.group(10), m.group(13), m.group(14)):
                self.assertTrue(1980 <= int(y) <= 2030 and y not in ('2026', '2027', '2019'), y)

    def test_level2_country_code_not_zero(self):
        for seed in range(10):
            out, _, _ = self.run_tool('<p>+1 (415) 555-0132</p>', '--seed', str(seed))
            self.assertRegex(out, r'^<p>\+[1-9] \(\d{3}\) \d{3}-\d{4}</p>$')

    def test_level1_us_dates_shift_with_others(self):
        html = '<p>2026-12-10, 12/10/2026, December 10th, 2026, 10 Dec 2026</p>'
        out, _, _ = self.run_tool(html, '--level', '1', '--key', 'k')
        m = re.fullmatch(r'<p>(\d{4})-(\d\d)-(\d\d), (\d\d)/(\d\d)/(\d{4}), (\w+) (\d+)(st|nd|rd|th), (\d{4}), '
                         r'(\d+) (\w{3}) (\d{4})</p>', out)
        self.assertIsNotNone(m, out)
        iso = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        self.assertNotEqual(iso, datetime.date(2026, 12, 10))
        self.assertEqual(datetime.date(int(m.group(6)), int(m.group(4)), int(m.group(5))), iso)  # month first
        self.assertEqual((m.group(7), int(m.group(8)), int(m.group(10))), (D.EN_MONTHS[iso.month - 1], iso.day, iso.year))
        self.assertEqual(m.group(9), D._ordinal(iso.day))
        self.assertEqual((int(m.group(11)), m.group(12)), (iso.day, D.EN_MONTHS[iso.month - 1][:3]))

    def test_level1_day_first_document(self):
        out, _, _ = self.run_tool('<p>2026-12-10, 10/12/2026, 25/12/2026</p>', '--level', '1', '--key', 'k')
        m = re.fullmatch(r'<p>(\d{4})-(\d\d)-(\d\d), (\d\d)/(\d\d)/(\d{4}), (\d\d)/(\d\d)/(\d{4})</p>', out)
        iso = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        self.assertEqual(datetime.date(int(m.group(6)), int(m.group(5)), int(m.group(4))), iso)   # day first
        shift = iso - datetime.date(2026, 12, 10)
        self.assertEqual(datetime.date(int(m.group(9)), int(m.group(8)), int(m.group(7))),
                         datetime.date(2026, 12, 25) + shift)

    def test_level1_country_code_kept(self):
        out, _, _ = self.run_tool('<p>Call +1 (415) 555-0132 or +44 20 7946 0958</p>', '--level', '1', '--key', 'k')
        self.assertRegex(out, r'^<p>Call \+1 \(\d{3}\) \d{3}-\d{4} or \+44 \d\d \d{4} \d{4}</p>$')
        self.assertNotIn('415', out)

    def test_level1_every_name_part_changes(self):
        for k in range(30):
            p = D.Pseudonymizer(1, key=str(k), people=['John Smith', 'Jane Doe', '홍길동'])
            for name in ('John Smith', 'Jane Doe'):
                for a, b in zip(name.split(), p.mapping[name].split()):
                    self.assertNotEqual(a, b, p.mapping[name])
            self.assertNotEqual(p.mapping['홍길동'][1:], '길동')


if __name__ == '__main__':
    unittest.main()
