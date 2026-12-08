"""Security regression tests (no Django needed): python -m unittest game.test_security -v

They cover input validation, rate limiting, IP handling, server-side poster
blurring, and a static scan of the game template to make sure the movie title
and the progressive hints can never be rendered before they are unlocked.
"""
import io
import re
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageStat

from . import security, posters

BASE = Path(__file__).resolve().parent.parent
TEMPLATES = BASE / 'templates'


class ValidationTests(unittest.TestCase):
    def test_room_codes(self):
        for good in ('ABCD', 'K7Q4ZD', 'abc123XYZ789'):
            self.assertTrue(security.ROOM_CODE_RE.fullmatch(good), good)
        for bad in ('', 'ABC', 'A' * 13, 'AB CD', 'AB/CD', 'AB\\CD', '../x', 'AB\nCD', 'ÅBCDE', 'AB"CD', "AB';--"):
            self.assertFalse(security.ROOM_CODE_RE.fullmatch(bad), repr(bad))

    def test_pids(self):
        self.assertTrue(security.PID_RE.fullmatch('player_k3j9x2m1q'))
        for bad in ('', 'a' * 65, 'a b', '<x>', '{"$ne": 1}'):
            self.assertFalse(security.PID_RE.fullmatch(bad), repr(bad))

    def test_player_names_are_reduced_to_a_safe_alphabet(self):
        c = security.clean_player_name
        self.assertEqual(c('José Zoë'), 'José Zoë')
        self.assertEqual(c('Mary-Ann O\'Neil_2'), "Mary-Ann O'Neil_2")
        self.assertEqual(c('<script>alert(1)</script>'), 'scriptalert1script')
        self.assertEqual(c('$ne'), 'ne')
        self.assertEqual(c('{"$gt": ""}'), 'gt')
        self.assertEqual(c('a\x00b\r\nc'), 'abc')   # control characters are dropped
        self.assertEqual(len(c('x' * 500)), 30)
        # non-strings (JSON objects / arrays / numbers) never become names
        for value in ({'$ne': ''}, ['a'], 5, None, True):
            self.assertEqual(c(value), '')

    def test_usernames(self):
        for good in ('abc', 'Arjun_007', 'a.b-c'):
            self.assertTrue(security.USERNAME_RE.fullmatch(good))
        for bad in ('ab', 'a' * 31, 'a b', 'a<b', '$ne', 'abc\n'):
            self.assertFalse(security.USERNAME_RE.fullmatch(bad), repr(bad))


class ClientIpTests(unittest.TestCase):
    def test_forged_forwarded_for_is_ignored(self):
        # One trusted proxy appended the last hop; everything to its left is attacker-controlled.
        self.assertEqual(security.client_ip('10.0.0.1', '6.6.6.6, 203.0.113.9', trusted_proxies=1), '203.0.113.9')
        self.assertEqual(security.client_ip('10.0.0.1', '203.0.113.9', trusted_proxies=1), '203.0.113.9')

    def test_no_trusted_proxy_uses_the_socket_address(self):
        self.assertEqual(security.client_ip('198.51.100.7', '6.6.6.6', trusted_proxies=0), '198.51.100.7')

    def test_missing_header_falls_back_to_peer(self):
        self.assertEqual(security.client_ip('198.51.100.7', '', trusted_proxies=1), '198.51.100.7')
        self.assertEqual(security.client_ip(None, None, trusted_proxies=0), 'unknown')

    def test_websocket_scope(self):
        scope = {'client': ['10.0.0.1', 5000], 'headers': [(b'x-forwarded-for', b'1.1.1.1, 2.2.2.2')]}
        self.assertEqual(security.client_ip(scope['client'][0], '1.1.1.1, 2.2.2.2', 1), '2.2.2.2')


class RateLimitTests(unittest.TestCase):
    def test_sliding_window(self):
        lim = security.SlidingWindowLimiter(3, 10)
        self.assertTrue(all(lim.allow('ip', now=t) for t in (0, 1, 2)))
        self.assertFalse(lim.allow('ip', now=3))
        self.assertTrue(lim.allow('other', now=3))            # keys are independent
        self.assertTrue(lim.allow('ip', now=10.5))            # oldest events expired
        self.assertFalse(lim.allow('ip', now=10.6) and lim.allow('ip', now=10.7) and lim.allow('ip', now=10.8))

    def test_blocked_and_record_for_failed_logins(self):
        lim = security.SlidingWindowLimiter(2, 60)
        self.assertFalse(lim.blocked('acct', now=0))
        lim.record('acct', now=1); lim.record('acct', now=2)
        self.assertTrue(lim.blocked('acct', now=3))
        self.assertFalse(lim.blocked('acct', now=70))

    def test_table_full_fails_closed(self):
        lim = security.SlidingWindowLimiter(5, 60, max_keys=2)
        self.assertTrue(lim.allow('a', now=0)); self.assertTrue(lim.allow('b', now=0))
        self.assertFalse(lim.allow('c', now=1))
        self.assertTrue(lim.allow('c', now=100))              # old keys pruned later

    def test_token_bucket(self):
        bucket = security.TokenBucket(capacity=3, refill_per_sec=1)
        t = 1000.0
        self.assertEqual([bucket.allow(t) for _ in range(5)], [True, True, True, False, False])
        self.assertTrue(bucket.allow(t + 1.0))
        self.assertFalse(bucket.allow(t + 1.1))

    def test_connection_counter(self):
        cc = security.ConnectionCounter()
        self.assertTrue(cc.acquire('ip', 2)); self.assertTrue(cc.acquire('ip', 2))
        self.assertFalse(cc.acquire('ip', 2))
        cc.release('ip')
        self.assertTrue(cc.acquire('ip', 2))


class PosterTests(unittest.TestCase):
    @staticmethod
    def _poster_png():
        img = Image.new('RGB', (600, 900), 'white')
        draw = ImageDraw.Draw(img)
        for i in range(0, 900, 60):
            draw.text((40, i), 'THE SECRET TITLE', fill='black')
            draw.rectangle((300, i, 560, i + 30), outline='black')
        out = io.BytesIO(); img.save(out, 'PNG')
        return out.getvalue()

    @staticmethod
    def _edge_energy(jpeg_bytes):
        img = Image.open(io.BytesIO(jpeg_bytes)).convert('L').filter(ImageFilter.FIND_EDGES)
        # PIL leaves the 1px border unfiltered, so measure the interior only
        img = img.crop((5, 5, img.width - 5, img.height - 5))
        return ImageStat.Stat(img).mean[0]

    def setUp(self):
        posters._cache.clear()
        self.fetch = lambda url: self._poster_png()

    def test_blur_is_applied_on_the_server(self):
        sharp = posters.render_poster('https://image.tmdb.org/t/p/w500/a.jpg', 0, fetch=self.fetch)
        blurred = posters.render_poster('https://image.tmdb.org/t/p/w500/a.jpg', 24, fetch=self.fetch)
        self.assertEqual(sharp[:3], b'\xff\xd8\xff')
        self.assertEqual(blurred[:3], b'\xff\xd8\xff')
        # blurred pixels carry almost no edge detail, so text on the poster is unreadable
        self.assertLess(self._edge_energy(blurred), self._edge_energy(sharp) / 10)
        self.assertLess(Image.open(io.BytesIO(blurred)).width, Image.open(io.BytesIO(sharp)).width + 1)

    def test_less_blur_means_more_detail(self):
        url = 'https://image.tmdb.org/t/p/w500/b.jpg'
        e12 = self._edge_energy(posters.render_poster(url, 12, fetch=self.fetch))
        e24 = self._edge_energy(posters.render_poster(url, 24, fetch=self.fetch))
        self.assertGreater(e12, e24)

    def test_only_tmdb_images_are_fetched(self):
        for url in ('http://image.tmdb.org/x.jpg', 'https://evil.example/x.jpg', 'file:///etc/passwd',
                    'https://image.tmdb.org.evil.example/x.jpg', 'http://169.254.169.254/latest/meta-data/'):
            with self.assertRaises(ValueError):
                posters._fetch(url)

    def test_results_are_cached(self):
        calls = []
        def fetch(url):
            calls.append(url); return self._poster_png()
        url = 'https://image.tmdb.org/t/p/w500/c.jpg'
        posters.render_poster(url, 24, fetch=fetch); posters.render_poster(url, 24, fetch=fetch)
        self.assertEqual(len(calls), 1)


class TemplateLeakTests(unittest.TestCase):
    """Walk the game template and check what each sensitive value is wrapped in."""
    TAG = re.compile(r'{%\s*(if|elif|else|endif)\b([^%]*)%}|{{\s*([^}]*?)\s*}}')

    def _scan(self):
        text = (TEMPLATES / 'game' / 'partials' / 'game_state.html').read_text(encoding='utf-8')
        stack, found = [], []
        for m in self.TAG.finditer(text):
            kind, cond, expr = m.groups()
            if kind == 'if':
                stack.append(('if', cond.strip()))
            elif kind in ('elif', 'else'):
                prev = stack.pop()
                stack.append(('else', prev[1]))
            elif kind == 'endif':
                stack.pop()
            else:
                found.append((expr, [c for t, c in stack if t == 'if']))
        self.assertEqual(stack, [])
        return found

    def assertGated(self, found, needle, condition):
        hits = [(e, conds) for e, conds in found if needle in e]
        for expr, conds in hits:
            self.assertTrue(any(condition in c for c in conds),
                            f'{{{{ {expr} }}}} is rendered without {{% if {condition} %}}')
        return hits

    def test_answer_is_only_rendered_when_unlocked(self):
        found = self._scan()
        self.assertTrue(self.assertGated(found, 'state.movie.title', 'is_game_over'))
        self.assertTrue(self.assertGated(found, 'state.movie.director', 'tier2_unlocked'))
        self.assertTrue(self.assertGated(found, 'state.movie.cast', 'tier2_unlocked'))
        self.assertTrue(self.assertGated(found, 'state.movie.plot', 'tier3_unlocked'))
        self.assertGated(found, 'state.movie.poster', 'is_game_over')   # sharp poster only after the game
        self.assertGated(found, 'lead_actor', 'lead_actor')
        self.assertGated(found, 'tagline', 'tagline')
        self.assertGated(found, '.char', 'guessed')                      # hidden letters carry no character

    def test_target_letters_never_rendered(self):
        for expr, _ in self._scan():
            self.assertNotIn('target_set', expr)
            self.assertNotIn('target', expr.replace('target_len', ''))

    def test_poster_img_uses_the_server_blurred_url(self):
        text = (TEMPLATES / 'game' / 'partials' / 'game_state.html').read_text(encoding='utf-8')
        self.assertIn('src="{{ poster_src }}"', text)

    def test_no_template_disables_escaping(self):
        for path in TEMPLATES.rglob('*.html'):
            text = path.read_text(encoding='utf-8')
            self.assertNotRegex(text, r'\|\s*safe\b', str(path))
            self.assertNotIn('autoescape off', text, str(path))
            self.assertNotIn('mark_safe', text, str(path))

    def test_python_never_marks_output_safe(self):
        for path in (BASE / 'game').glob('*.py'):
            if path.name == 'test_security.py':
                continue
            self.assertNotIn('mark_safe', path.read_text(encoding='utf-8'), str(path))


if __name__ == '__main__':
    unittest.main()
