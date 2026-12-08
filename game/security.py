"""Shared security helpers: input validation, client IP detection and rate limiting.

Everything here is pure Python (no Django imports) so it is easy to unit test.
Limits are kept in process memory, which is fine for a single server instance
(the default deployment). For several instances, move them to Redis.
"""
import os
import re
import time
import threading
import unicodedata
from collections import deque

# ---------------------------------------------------------------------------
# Input validation (allow-lists, never deny-lists)
# ---------------------------------------------------------------------------
ROOM_CODE_RE = re.compile(r'^[A-Za-z0-9]{4,12}$')
PID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
USERNAME_RE = re.compile(r'^[A-Za-z0-9_.-]{3,30}$')

# Player names: letters/digits (any language), space, _ . ' -  -- so no < > & " $ { } etc.
_NAME_DISALLOWED = re.compile(r"[^\w .'\-]", re.UNICODE)


def clean_player_name(value, max_len=30):
    """Return a safe display name, or '' if the value isn't a usable string."""
    if not isinstance(value, str):
        return ''
    value = unicodedata.normalize('NFKC', value[:200])
    value = _NAME_DISALLOWED.sub('', value)
    return ' '.join(value.split())[:max_len]


# ---------------------------------------------------------------------------
# Client IP (only trust X-Forwarded-For hops added by *your own* proxies)
# ---------------------------------------------------------------------------
TRUSTED_PROXY_COUNT = int(os.getenv('TRUSTED_PROXY_COUNT', '0') or 0)


def client_ip(peer, forwarded_for, trusted_proxies=None):
    """With N trusted proxies in front of the app, the real client is the Nth entry
    from the right of X-Forwarded-For (anything further left can be forged by the
    client). With 0 trusted proxies the socket's peer address is used."""
    n = TRUSTED_PROXY_COUNT if trusted_proxies is None else trusted_proxies
    if n > 0 and forwarded_for:
        hops = [h.strip() for h in forwarded_for.split(',') if h.strip()]
        if len(hops) >= n:
            return hops[-n][:64]
    return (peer or 'unknown')[:64]


def ws_client_ip(scope):
    peer = (scope.get('client') or ['unknown'])[0]
    xff = ''
    for key, value in scope.get('headers', []):
        if key == b'x-forwarded-for':
            xff = value.decode('latin-1')
            break
    return client_ip(peer, xff)


def http_client_ip(request):
    return client_ip(request.META.get('REMOTE_ADDR'), request.META.get('HTTP_X_FORWARDED_FOR'))


# ---------------------------------------------------------------------------
# Rate limiting primitives
# ---------------------------------------------------------------------------
class SlidingWindowLimiter:
    """At most `limit` events per `window` seconds for each key."""

    def __init__(self, limit, window, max_keys=10000):
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self._events = {}
        self._lock = threading.Lock()

    def _trim(self, queue, now):
        cutoff = now - self.window
        while queue and queue[0] <= cutoff:
            queue.popleft()

    def _prune(self, now):
        for key in list(self._events):
            queue = self._events[key]
            self._trim(queue, now)
            if not queue:
                del self._events[key]

    def allow(self, key, now=None):
        """Record an event; returns False when the key is over its limit."""
        now = time.monotonic() if now is None else now
        with self._lock:
            queue = self._events.get(key)
            if queue is None:
                if len(self._events) >= self.max_keys:
                    self._prune(now)
                    if len(self._events) >= self.max_keys:
                        return False  # table full: fail closed
                queue = self._events[key] = deque()
            self._trim(queue, now)
            if len(queue) >= self.limit:
                return False
            queue.append(now)
            return True

    def blocked(self, key, now=None):
        """True if the key is already at its limit (does not record an event)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            queue = self._events.get(key)
            if not queue:
                return False
            self._trim(queue, now)
            return len(queue) >= self.limit

    def record(self, key, now=None):
        """Record an event without checking (e.g. a failed login)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            queue = self._events.setdefault(key, deque())
            self._trim(queue, now)
            queue.append(now)

    def reset(self):
        with self._lock:
            self._events.clear()


class TokenBucket:
    """Per-socket limiter: bursts up to `capacity`, refilling `refill_per_sec`."""

    def __init__(self, capacity, refill_per_sec):
        self.capacity = capacity
        self.refill = refill_per_sec
        self.tokens = float(capacity)
        self.updated = time.monotonic()

    def allow(self, now=None):
        now = time.monotonic() if now is None else now
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.refill)
        self.updated = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class ConnectionCounter:
    """Caps simultaneous open connections per key (e.g. per IP)."""

    def __init__(self):
        self._counts = {}
        self._lock = threading.Lock()

    def acquire(self, key, maximum):
        with self._lock:
            if self._counts.get(key, 0) >= maximum:
                return False
            self._counts[key] = self._counts.get(key, 0) + 1
            return True

    def release(self, key):
        with self._lock:
            remaining = self._counts.get(key, 0) - 1
            if remaining > 0:
                self._counts[key] = remaining
            else:
                self._counts.pop(key, None)


# ---------------------------------------------------------------------------
# Limits (tune here)
# ---------------------------------------------------------------------------
WS_MAX_FRAME_CHARS = 1024          # larger frames close the socket (1009)
WS_BUCKET_CAPACITY = 10            # per-socket burst of messages...
WS_REFILL_PER_SEC = 5              # ...refilling at 5 messages/second
WS_MAX_VIOLATIONS = 8              # bad/over-limit messages tolerated...
WS_VIOLATION_WINDOW = 10           # ...within this many seconds, then disconnect (1008)

MAX_CONNECTIONS_PER_IP = 25        # simultaneous sockets from one IP
MAX_ROOMS = 300                    # rooms alive at once (memory + TMDB quota)

IP_CONNECT = SlidingWindowLimiter(40, 60)          # socket connects / minute / IP
IP_ROOM_CREATE = SlidingWindowLimiter(6, 60)       # new rooms / minute / IP
IP_MESSAGES = SlidingWindowLimiter(300, 10)        # game messages / 10 s / IP (all sockets)
WS_CONNECTIONS = ConnectionCounter()

LOGIN_BY_IP = SlidingWindowLimiter(10, 300)        # login attempts / 5 min / IP
LOGIN_FAILS_BY_ID = SlidingWindowLimiter(8, 600)   # failed logins / 10 min / account
SIGNUP_BY_IP = SlidingWindowLimiter(5, 600)        # signups / 10 min / IP
POSTER_BY_IP = SlidingWindowLimiter(240, 60)       # poster images / minute / IP


def reset_all_limits():
    """Used by tests."""
    for limiter in (IP_CONNECT, IP_ROOM_CREATE, IP_MESSAGES, LOGIN_BY_IP,
                    LOGIN_FAILS_BY_ID, SIGNUP_BY_IP, POSTER_BY_IP):
        limiter.reset()
