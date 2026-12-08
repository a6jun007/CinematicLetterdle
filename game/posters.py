"""Server-side poster blurring.

Blurring with CSS only hides the poster visually: the sharp image is still
downloaded, so anyone can open it from DevTools or Burp and read the title off it.
Here the blur is applied on the server and only the blurred pixels are ever sent.
"""
import io
import urllib.request
from collections import OrderedDict

from PIL import Image, ImageFilter

ALLOWED_PREFIX = 'https://image.tmdb.org/'   # only ever fetch from TMDB's image CDN
MAX_DOWNLOAD_BYTES = 3 * 1024 * 1024
OUTPUT_WIDTH = 300                            # blurred output size (small = cheap)
SHARP_WIDTH = 500                             # used once the game is over
CSS_TO_PIXELS = 1.4                           # the old CSS blur(px) -> Gaussian radius at 300px width
_CACHE_SIZE = 64
_cache = OrderedDict()


def _fetch(url):
    if not url.startswith(ALLOWED_PREFIX):
        raise ValueError('poster host not allowed')
    request = urllib.request.Request(url, headers={'User-Agent': 'CinematicLetterdle/1.0'})
    with urllib.request.urlopen(request, timeout=5) as response:
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError('poster too large')
    return data


def render_poster(url, blur_amount, fetch=_fetch):
    """JPEG bytes of the poster, blurred by `blur_amount` (the old CSS px value; 0 = sharp)."""
    blur_amount = max(0, min(60, int(blur_amount)))
    key = (url, blur_amount)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]

    image = Image.open(io.BytesIO(fetch(url)))
    image.load()
    image = image.convert('RGB')
    width = SHARP_WIDTH if blur_amount == 0 else OUTPUT_WIDTH
    if image.width > width:
        image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
    if blur_amount > 0:
        image = image.filter(ImageFilter.GaussianBlur(radius=blur_amount * CSS_TO_PIXELS))

    out = io.BytesIO()
    image.save(out, format='JPEG', quality=80)
    data = out.getvalue()

    _cache[key] = data
    if len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return data
