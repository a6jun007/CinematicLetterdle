import urllib.request
import urllib.parse
import json
import random
import re
import unicodedata
from django.conf import settings

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def _fetch_json(url, timeout=5.0):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))

GENRES = {
    '28': 'Action',
    '12': 'Adventure',
    '16': 'Animation',
    '35': 'Comedy',
    '80': 'Crime',
    '18': 'Drama',
    '14': 'Fantasy',
    '27': 'Horror',
    '9648': 'Mystery',
    '10749': 'Romance',
    '878': 'Sci-Fi',
    '53': 'Thriller',
}

LANGUAGES = {
    'en': 'English',
    'hi': 'Hindi',
    'ml': 'Malayalam',
    'ta': 'Tamil',
    'te': 'Telugu',
    'es': 'Spanish',
    'ko': 'Korean',
    'ja': 'Japanese',
    'all': 'All Languages',
}

# Era-aware fallbacks in case TMDB is offline or completely unavailable
ERA_FALLBACKS = [
    # 2020s
    {'title': 'DUNE', 'year': '2021', 'genre': 'Sci-Fi, Adventure', 'director': 'Denis Villeneuve', 'cast': 'Timothée Chalamet, Rebecca Ferguson', 'plot': 'Paul Atreides arrives on Arrakis after his father accepts the stewardship of the dangerous planet.', 'poster': 'https://image.tmdb.org/t/p/w500/d5NXSklXo0qyIYkgV94XAgMIckC.jpg', 'lang': 'en', 'min_y': 2020, 'max_y': 2026},
    {'title': 'OPPENHEIMER', 'year': '2023', 'genre': 'Biography, Drama, History', 'director': 'Christopher Nolan', 'cast': 'Cillian Murphy, Emily Blunt', 'plot': 'The story of American scientist J. Robert Oppenheimer and his role in the development of the atomic bomb.', 'poster': 'https://image.tmdb.org/t/p/w500/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg', 'lang': 'en', 'min_y': 2020, 'max_y': 2026},
    {'title': 'RRR', 'year': '2022', 'genre': 'Action, Drama', 'director': 'S. S. Rajamouli', 'cast': 'N. T. Rama Rao Jr., Ram Charan', 'plot': 'A tale of two legendary revolutionaries and their journey in the 1920s.', 'poster': 'https://image.tmdb.org/t/p/w500/kdO4i47D5p5iUa6k7Z2g1XwGgVq.jpg', 'lang': 'te', 'min_y': 2020, 'max_y': 2026},
    {'title': 'VIKRAM', 'year': '2022', 'genre': 'Action, Thriller', 'director': 'Lokesh Kanagaraj', 'cast': 'Kamal Haasan, Vijay Sethupathi', 'plot': 'A special investigator discovers a case of serial killings is not what it seems to be.', 'poster': 'https://image.tmdb.org/t/p/w500/yb55L7wB1UeB1x8H98rUoM7iU.jpg', 'lang': 'ta', 'min_y': 2020, 'max_y': 2026},

    # 2010s
    {'title': 'INTERSTELLAR', 'year': '2014', 'genre': 'Adventure, Drama, Sci-Fi', 'director': 'Christopher Nolan', 'cast': 'Matthew McConaughey, Anne Hathaway', 'plot': 'When Earth becomes uninhabitable, a farmer and ex-NASA pilot is tasked with piloting a spacecraft.', 'poster': 'https://image.tmdb.org/t/p/w500/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg', 'lang': 'en', 'min_y': 2010, 'max_y': 2019},
    {'title': 'INCEPTION', 'year': '2010', 'genre': 'Action, Sci-Fi, Adventure', 'director': 'Christopher Nolan', 'cast': 'Leonardo DiCaprio, Joseph Gordon-Levitt', 'plot': 'A thief who steals corporate secrets through dream-sharing technology is given the inverse task of planting an idea.', 'poster': 'https://image.tmdb.org/t/p/w500/edv5CZvWj09upOsy2Y6IwDhK8bt.jpg', 'lang': 'en', 'min_y': 2010, 'max_y': 2019},
    {'title': 'DANGAL', 'year': '2016', 'genre': 'Action, Biography, Drama', 'director': 'Nitesh Tiwari', 'cast': 'Aamir Khan, Sakshi Tanwar', 'plot': 'Former wrestler Mahavir Singh Phogat trains his daughters for the Commonwealth Games.', 'poster': 'https://image.tmdb.org/t/p/w500/5kqq4L9Lp5h3tAcmYJ0aZ71R47M.jpg', 'lang': 'hi', 'min_y': 2010, 'max_y': 2019},
    {'title': 'PREMAM', 'year': '2015', 'genre': 'Comedy, Drama, Romance', 'director': 'Alphonse Puthren', 'cast': 'Nivin Pauly, Sai Pallavi', 'plot': 'A young man navigates love and purpose across three distinct stages of his life.', 'poster': 'https://image.tmdb.org/t/p/w500/hY41fVv5d3pQn8sU2D7s71iO.jpg', 'lang': 'ml', 'min_y': 2010, 'max_y': 2019},
    {'title': 'PARASITE', 'year': '2019', 'genre': 'Drama, Thriller', 'director': 'Bong Joon Ho', 'cast': 'Song Kang-ho, Lee Sun-kyun', 'plot': 'Greed and class discrimination threaten the relationship between the wealthy Park family and the Kim clan.', 'poster': 'https://image.tmdb.org/t/p/w500/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg', 'lang': 'ko', 'min_y': 2010, 'max_y': 2019},
    {'title': 'COCO', 'year': '2017', 'genre': 'Animation, Adventure, Family', 'director': 'Lee Unkrich', 'cast': 'Anthony Gonzalez, Gael García Bernal', 'plot': 'Aspiring musician Miguel enters the Land of the Dead to find his great-great-grandfather.', 'poster': 'https://image.tmdb.org/t/p/w500/gGEsBPAijhVUFoiNpgZXqRVWJt2.jpg', 'lang': 'es', 'min_y': 2010, 'max_y': 2019},

    # 2000s
    {'title': 'THE DARK KNIGHT', 'year': '2008', 'genre': 'Action, Crime, Drama', 'director': 'Christopher Nolan', 'cast': 'Christian Bale, Heath Ledger', 'plot': 'When the menace known as the Joker wreaks havoc on Gotham, Batman must accept one of the greatest psychological tests.', 'poster': 'https://image.tmdb.org/t/p/w500/qJ2tW6WMUDux911r6m7haRef0WH.jpg', 'lang': 'en', 'min_y': 2000, 'max_y': 2009},
    {'title': 'GLADIATOR', 'year': '2000', 'genre': 'Action, Adventure, Drama', 'director': 'Ridley Scott', 'cast': 'Russell Crowe, Joaquin Phoenix', 'plot': 'A former Roman General sets out to exact vengeance against the corrupt emperor who murdered his family.', 'poster': 'https://image.tmdb.org/t/p/w500/ty8TGRuvJLPUmAR1H1nRIsgwvim.jpg', 'lang': 'en', 'min_y': 2000, 'max_y': 2009},
    {'title': 'SPIRITED AWAY', 'year': '2001', 'genre': 'Animation, Adventure, Family', 'director': 'Hayao Miyazaki', 'cast': 'Rumi Hiiragi, Miyu Irino', 'plot': 'A sullen girl wanders into a world ruled by gods, witches, and spirits.', 'poster': 'https://image.tmdb.org/t/p/w500/39wmItIWsg5sZMyRUHLkWBcuVCM.jpg', 'lang': 'ja', 'min_y': 2000, 'max_y': 2009},

    # 1990s
    {'title': 'THE MATRIX', 'year': '1999', 'genre': 'Action, Science Fiction', 'director': 'Lana Wachowski, Lilly Wachowski', 'cast': 'Keanu Reeves, Laurence Fishburne', 'plot': 'A computer hacker learns the true nature of his reality.', 'poster': 'https://image.tmdb.org/t/p/w500/f89U3ADr1oiB1s9GkdPOEpXUk5H.jpg', 'lang': 'en', 'min_y': 1990, 'max_y': 1999},
    {'title': 'JURASSIC PARK', 'year': '1993', 'genre': 'Adventure, Sci-Fi', 'director': 'Steven Spielberg', 'cast': 'Sam Neill, Laura Dern', 'plot': 'A pragmatic paleontologist touring an almost complete theme park is tasked with protecting kids after a power failure.', 'poster': 'https://image.tmdb.org/t/p/w500/oU7Oq2kFAAlGqbU4VoAE36g4hoI.jpg', 'lang': 'en', 'min_y': 1990, 'max_y': 1999},
    {'title': 'PULP FICTION', 'year': '1994', 'genre': 'Crime, Drama', 'director': 'Quentin Tarantino', 'cast': 'John Travolta, Uma Thurman', 'plot': 'The lives of two mob hitmen, a boxer, and a gangster and his wife intertwine.', 'poster': 'https://image.tmdb.org/t/p/w500/d5iIlFn5s0ImszYzBPb8JPIfbXD.jpg', 'lang': 'en', 'min_y': 1990, 'max_y': 1999},

    # 1980s
    {'title': 'THE SHINING', 'year': '1980', 'genre': 'Drama, Horror', 'director': 'Stanley Kubrick', 'cast': 'Jack Nicholson, Shelley Duvall', 'plot': 'A family heads to an isolated hotel for the winter where a sinister presence influences the father into violence.', 'poster': 'https://image.tmdb.org/t/p/w500/b33nnKl1vvg6kdy7yW2Z6389tyO.jpg', 'lang': 'en', 'min_y': 1980, 'max_y': 1989},
    {'title': 'BACK TO THE FUTURE', 'year': '1985', 'genre': 'Adventure, Comedy, Sci-Fi', 'director': 'Robert Zemeckis', 'cast': 'Michael J. Fox, Christopher Lloyd', 'plot': 'A high school student is accidentally sent thirty years into the past in a time-traveling DeLorean.', 'poster': 'https://image.tmdb.org/t/p/w500/fNOH9f1aA7XRTzl1sAOx9iF553Q.jpg', 'lang': 'en', 'min_y': 1980, 'max_y': 1989},

    # 1970s
    {'title': 'THE GODFATHER', 'year': '1972', 'genre': 'Crime, Drama', 'director': 'Francis Ford Coppola', 'cast': 'Marlon Brando, Al Pacino', 'plot': 'The aging patriarch of an organized crime dynasty transfers control of his clandestine empire to his reluctant son.', 'poster': 'https://image.tmdb.org/t/p/w500/3bhkrj58Vtu7enYsRolD1fZdja1.jpg', 'lang': 'en', 'min_y': 1970, 'max_y': 1979},
    {'title': 'STAR WARS', 'year': '1977', 'genre': 'Action, Adventure, Fantasy', 'director': 'George Lucas', 'cast': 'Mark Hamill, Harrison Ford', 'plot': 'A farm boy joins forces with a Jedi Knight and a cocky pilot to save the galaxy from the Empire.', 'poster': 'https://image.tmdb.org/t/p/w500/6FfCtAuVAW8XJjZ7eWeLibRLWTw.jpg', 'lang': 'en', 'min_y': 1970, 'max_y': 1979},

    # Classics (<1970)
    {'title': 'CASABLANCA', 'year': '1942', 'genre': 'Drama, Romance, War', 'director': 'Michael Curtiz', 'cast': 'Humphrey Bogart, Ingrid Bergman', 'plot': 'A cynical expatriate American cafe owner struggles to decide whether or not to help his former lover escape.', 'poster': 'https://image.tmdb.org/t/p/w500/5K7cOHoay2mZusSLezknY0YxhgU.jpg', 'lang': 'en', 'min_y': 1920, 'max_y': 1969},
    {'title': 'PSYCHO', 'year': '1960', 'genre': 'Horror, Mystery, Thriller', 'director': 'Alfred Hitchcock', 'cast': 'Anthony Perkins, Janet Leigh', 'plot': 'A secretary on the run checks into a remote motel run by a young man under the domination of his mother.', 'poster': 'https://image.tmdb.org/t/p/w500/yz4555WzbvtN0fi1daX8MiP7i11.jpg', 'lang': 'en', 'min_y': 1920, 'max_y': 1969},
]

def get_era_fallback(lang='en', year_from='', year_to=''):
    y_target = None
    if year_from and year_to:
        try:
            y_target = (int(year_from) + int(year_to)) // 2
        except ValueError:
            pass
    elif year_from:
        try:
            y_target = int(year_from)
        except ValueError:
            pass

    # Try matching both language and year range
    for fb in ERA_FALLBACKS:
        if fb['lang'] == lang:
            if y_target is None or (fb['min_y'] <= y_target <= fb['max_y']):
                return fb

    # Try matching year range in English
    if y_target is not None:
        for fb in ERA_FALLBACKS:
            if fb['min_y'] <= y_target <= fb['max_y']:
                return fb

    # Language fallback
    for fb in ERA_FALLBACKS:
        if fb['lang'] == lang:
            return fb

    return ERA_FALLBACKS[0]

def clean_movie_title(text):
    if not text:
        return ""
    norm = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('utf-8')
    cleaned = re.sub(r'[^A-Z ]', '', norm.upper())
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned

_MOVIE_CACHE = {}

def fetch_random_movie(lang='en', difficulty='medium', year_from='', year_to='', genre=''):
    api_key = getattr(settings, 'TMDB_API_KEY', '')

    # Normalize year inputs
    y_from_str = str(year_from).strip() if year_from else ''
    y_to_str = str(year_to).strip() if year_to else ''

    if y_from_str and not y_to_str:
        y_to_str = y_from_str
    elif not y_from_str and y_to_str:
        y_from_str = y_to_str

    if y_from_str and y_to_str:
        try:
            if int(y_from_str) > int(y_to_str):
                y_from_str, y_to_str = y_to_str, y_from_str
        except ValueError:
            y_from_str, y_to_str = '', ''

    if not api_key or api_key == 'YOUR_TMDB_API_KEY':
        return get_era_fallback(lang=lang, year_from=y_from_str, year_to=y_to_str)

    cache_key = f"{lang}_{difficulty}_{y_from_str}_{y_to_str}_{genre}"
    if cache_key in _MOVIE_CACHE and _MOVIE_CACHE[cache_key]:
        return _MOVIE_CACHE[cache_key].pop()

    try:
        query = {
            'api_key': api_key,
            'sort_by': 'popularity.desc',
        }

        if lang and lang != 'all':
            query['with_original_language'] = lang

        if y_from_str and y_to_str:
            if y_from_str == y_to_str:
                query['primary_release_year'] = y_from_str
            else:
                query['primary_release_date.gte'] = f"{y_from_str}-01-01"
                query['primary_release_date.lte'] = f"{y_to_str}-12-31"

        if genre and str(genre).strip():
            query['with_genres'] = str(genre).strip()

        base_url = "https://api.tmdb.org/3/discover/movie?" + urllib.parse.urlencode(query)

        # Choose page directly in 1 request to avoid redundant roundtrips
        chosen_page = random.randint(1, 2) if (not y_from_str and difficulty != 'hard') else 1

        data = _fetch_json(f"{base_url}&page={chosen_page}", timeout=5.0)

        results = data.get('results', [])
        if not results:
            raise Exception("No results in page data")

        random.shuffle(results)

        parsed_movies = []
        for candidate in results:
            cand_year_str = (candidate.get('release_date') or '')[:4]
            if cand_year_str.isdigit() and y_from_str and y_to_str:
                cy = int(cand_year_str)
                if cy < int(y_from_str) or cy > int(y_to_str):
                    continue

            raw_title = candidate.get('title') or candidate.get('original_title') or ''
            # The keyboard only has A-Z, so titles with digits (e.g. "Se7en")
            # can't be guessed fairly; skip them.
            if re.search(r'\d', raw_title):
                continue
            clean_title = clean_movie_title(raw_title)

            if len(re.sub(r'[^A-Z]', '', clean_title)) < 2:
                continue

            movie_id = candidate['id']
            year = cand_year_str or 'Unknown'
            plot = candidate.get('overview') or 'No synopsis available.'
            poster_path = candidate.get('poster_path')
            poster_url = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else "https://images.unsplash.com/photo-1489599849927-2ee91cede3ba?w=500&q=80"
            
            # Map genre IDs to names
            genre_names = [GENRES.get(str(gid), '') for gid in candidate.get('genre_ids', []) if str(gid) in GENRES]
            genres = ", ".join(filter(None, genre_names)) or 'Drama'

            # Redact title from synopsis
            if raw_title:
                plot = re.sub(re.escape(raw_title), '[MOVIE]', plot, flags=re.IGNORECASE)

            movie_obj = {
                'id': movie_id,
                'raw_title': raw_title,
                'title': clean_title,
                'year': year,
                'genre': genres,
                'director': 'Unknown',
                'cast': 'Cast details unavailable',
                'plot': plot,
                'tagline': '',
                'poster': poster_url
            }
            parsed_movies.append(movie_obj)

        if not parsed_movies:
            raise Exception("No valid title matching criteria")

        # Pick primary movie and fetch its credits
        primary_movie = parsed_movies.pop(0)
        try:
            details_url = (
                f"https://api.tmdb.org/3/movie/{int(primary_movie['id'])}?"
                + urllib.parse.urlencode({'api_key': api_key, 'language': 'en-US', 'append_to_response': 'credits'})
            )
            details = _fetch_json(details_url, timeout=2.5)
            credits = details.get('credits', {})
            cast_list = credits.get('cast', [])[:3]
            if cast_list:
                primary_movie['cast'] = ", ".join([c['name'] for c in cast_list])
            crew_list = credits.get('crew', [])
            directors = [c['name'] for c in crew_list if c['job'] == 'Director']
            if directors:
                primary_movie['director'] = ", ".join(directors)
            tagline = (details.get('tagline') or '').strip()
            if tagline:
                # Blank out the title if the tagline gives it away.
                if primary_movie['raw_title']:
                    tagline = re.sub(re.escape(primary_movie['raw_title']), '[MOVIE]', tagline, flags=re.IGNORECASE)
                primary_movie['tagline'] = tagline
            if details.get('overview'):
                plot_text = details.get('overview')
                if primary_movie['raw_title']:
                    plot_text = re.sub(re.escape(primary_movie['raw_title']), '[MOVIE]', plot_text, flags=re.IGNORECASE)
                primary_movie['plot'] = plot_text
        except Exception:
            pass  # Fall back to discover data without failing

        # Store remaining candidate movies into cache for instant access on subsequent games
        if parsed_movies:
            _MOVIE_CACHE.setdefault(cache_key, []).extend(parsed_movies[:8])

        return primary_movie

    except Exception as e:
        print(f"Error fetching TMDB: {type(e).__name__}")
        return get_era_fallback(lang=lang, year_from=y_from_str, year_to=y_to_str)


