import os
from pymongo import MongoClient
from dotenv import load_dotenv

# Load variables from .env file
load_dotenv()

# Use the MONGO_URI from environment variable or default to local mongodb
MONGO_URI = os.getenv('MONGO_URI', 'mongodb://localhost:27017/')

client = MongoClient(MONGO_URI)
db = client['cinematic_letterdle']
leaderboard_collection = db['leaderboard']

def get_top_scores(limit=10):
    """Retrieve top scores from the leaderboard."""
    return list(leaderboard_collection.find({}, {'_id': 0}).sort('score', -1).limit(limit))

def add_score(username, score, mode='single'):
    """Add a new score to the leaderboard."""
    leaderboard_collection.insert_one({
        'username': username,
        'score': score,
        'mode': mode
    })
