"""deidentify_html.py 자동 테스트(표준 라이브러리 unittest).

실행: python -m unittest discover -s tests -v
"""
import base64
import contextlib
import importlib.util
import io
import random
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('deidentify_html', ROOT / 'deidentify_html.py')
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)

TEXT_ATTR_RE = re.compile(r'\s(title|alt|aria-label|content|value|placeholder|href|action)="[^"]*"')
HANGUL_RE = re.compile(r'[가-힣]+')


def tags(s):
    """치환 대상 속성 값과 주석을 뺀 태그 목록(구조 비교용)."""
    s = re.sub(r'<!--.*?-->', '', s, flags=re.S)
    return [TEXT_ATTR_RE.sub('', t) for t in re.findall(r'<[^>]*>', s)]


def shape(s):
    """글자 수와 공백·문장 부호 위치(레이아웃 모양)."""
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
        self.assertNotIn('<!--', self.run_tool(html)[0])                       # 기본: 삭제
        self.assertIn('<!-- 작성자 홍길동 -->', self.run_tool(html, '--comments', 'keep')[0])
        self.assertNotIn('홍길동', self.run_tool(html, '--comments', 'scramble')[0])


class TestLorem(Base):
    def test_sentence_end_and_style(self):
        html = '<p>가나다 라마바사 아자차카타.</p>'
        for style, ends in (('formal', ('합니다', '됩니다', '입니다')), ('plain', ('한다', '된다', '이다')),
                            ('polite', ('해요', '돼요'))):
            for seed in range(5):
                out, _, _ = self.run_tool(html, '--seed', str(seed), '--style', style)
                last = re.search(r'([가-힣]+)\.</p>', out).group(1)
                self.assertTrue(last.endswith(ends), (style, last))

    def test_particles_follow_final_consonant(self):
        rng = random.Random(0)
        for noun in ['사과', '책', '서율', '값']:
            for _ in range(20):
                p = D._pick_particle(noun, D.KO_PARTICLE_1, rng)
                if D.final_class(noun) == 'none':
                    self.assertNotIn(p, ('은', '이', '을', '과'))
                else:                                           # ㄹ받침 포함, 받침 있음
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
        out, _, _ = self.run_tool('<p>홍길동 abc ABC 123</p>', '--mode', 'mask')
        self.assertEqual(out, '<p>가가가 xxx XXX 000</p>')

    def test_scramble_latin_width_groups(self):
        src = '<p>Lorem ipsum milling willow ITEM</p>'
        out, _, _ = self.run_tool(src, '--seed', '3', '--mode', 'scramble')
        for a, b in zip(src, out):
            if a.isascii() and a.isalpha() and a not in '<>p/':
                self.assertEqual(D.LATIN_GROUP[a], D.LATIN_GROUP[b], (a, b))


class TestIO(Base):
    def test_check_exit_code(self):
        _, report, code = self.run_tool('<p>김철수</p>', '--keep-words', '김철수', '--check', '김철수')
        self.assertEqual(code, 1)
        self.assertIn('"김철수" 1회 남음', report)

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
        self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ['deid_001.html', 'deid_002.html'])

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
        self.assertNotIn('시드', report)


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
        self.assertIn('외부 자원 주소', report)

    def test_urls_keep(self):
        out, _, _ = self.run_tool(self.HTML, '--urls', 'keep')
        self.assertIn('https://intranet.example.com/user/hong?id=42', out)


if __name__ == '__main__':
    unittest.main()
