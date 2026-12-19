import os
import time
import logging
from pymongo import MongoClient
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

VALID_MODES = ('single', 'versus', 'coop')
MAX_SCORE = 5000

# Load variables from .env file
load_dotenv()

# Use the MONGO_URI from environment variable or default to local mongodb
MONGO_URI = os.getenv('MONGO_URI', 'mongodb://localhost:27017/')

# After a failed connection, wait this long before trying again so a dead
# network doesn't slow down every request.
RETRY_AFTER_SECONDS = 60

_collection = None
_last_failure = 0.0


def _get_collection():
    """Connect lazily. Returns the leaderboard collection, or None if MongoDB
    can't be reached (offline, DNS blocked, bad URI, ...).

    Note: a mongodb+srv:// URI does a DNS lookup as soon as MongoClient is
    created, so creating the client must also be inside the try/except.
    """
    global _collection, _last_failure

    if _collection is not None:
        return _collection

    if _last_failure and (time.monotonic() - _last_failure) < RETRY_AFTER_SECONDS:
        return None

    try:
        client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=10000,
            connectTimeoutMS=10000,
            socketTimeoutMS=10000,
        )
        _collection = client['cinematic_letterdle']['leaderboard']
        return _collection
    except Exception as e:
        _last_failure = time.monotonic()
        logger.warning("MongoDB unavailable, leaderboard disabled for now: %s: %s", type(e).__name__, e)
        return None


def get_top_scores(limit=10):
    """Retrieve top scores from the leaderboard (empty list if MongoDB is down)."""
    collection = _get_collection()
    if collection is None:
        return []
    try:
        limit = max(1, min(100, int(limit)))
        rows = collection.find({}, {'_id': 0}).sort('score', -1).limit(limit)
        clean = []
        for row in rows:
            # Only plain strings/ints leave this function, whatever is stored.
            username = row.get('username') or row.get('name')
            score = row.get('score')
            if isinstance(username, str) and isinstance(score, int) and not isinstance(score, bool):
                clean.append({'username': username[:30], 'score': score,
                              'mode': row.get('mode') if row.get('mode') in VALID_MODES else 'single'})
        return clean
    except Exception as e:
        logger.warning("Could not load leaderboard: %s", type(e).__name__)
        return []


def add_score(username, score, mode='single'):
    """Add a new score to the leaderboard. Returns True on success."""
    # Reject anything that isn't a plain string/int: a dict such as {"$ne": ""}
    # must never be stored or used in a query.
    if not isinstance(username, str) or not (1 <= len(username) <= 30):
        return False
    if isinstance(score, bool) or not isinstance(score, int) or not (0 <= score <= MAX_SCORE):
        logger.warning("Rejected out-of-range score %r for %s", score, username)
        return False
    if mode not in VALID_MODES:
        return False

    collection = _get_collection()
    if collection is None:
        return False
    try:
        collection.insert_one({
            'username': username,
            'score': score,
            'mode': mode
        })
        return True
    except Exception as e:
        logger.warning("Could not save score for %s: %s", username, type(e).__name__)
        return False

def get_player_stats(username):
    """Return aggregate leaderboard stats for a logged-in player."""
    empty = {'best_score': 0, 'games_played': 0, 'avg_score': 0, 'recent_scores': []}
    if not isinstance(username, str) or not (1 <= len(username) <= 30):
        return empty

    collection = _get_collection()
    if collection is None:
        return empty
    try:
        docs = list(collection.find({'username': username}, {'_id': 0}))
        scores = [
            d['score'] for d in docs
            if isinstance(d.get('score'), int) and not isinstance(d.get('score'), bool)
        ]
        if not scores:
            return empty
        return {
            'best_score': max(scores),
            'games_played': len(scores),
            'avg_score': round(sum(scores) / len(scores)),
            'recent_scores': docs[-5:][::-1],
        }
    except Exception as e:
        logger.warning("Could not load stats for %s: %s", username, type(e).__name__)
        return empty