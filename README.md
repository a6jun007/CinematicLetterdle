# Cinematic Letterdle 🎬

A real-time multiplayer movie guessing game built with **Django**, **Django Channels**, and **MongoDB**. Players can compete in versus rooms, team up in co-op mode, or play solo with live game-state synchronization, progressive hints, and a persistent leaderboard.

---

## 🚀 Key Features

- **Real-Time Multiplayer Rooms:** Powered by an ASGI WebSocket backend supporting **Single-Player**, **Versus**, and **Co-op** (shared board or teams) game modes with instant game-state broadcasting to all connected players in a room.
- **Beginner-Friendly Hint System:** Players don't have to guess blindly at the start.
  - *Easy:* the first letter of every word plus one common letter are revealed, the poster starts less blurred, and the lead actor and tagline are shown up front.
  - *Medium:* two common letters (R, S, T, L, N, E...) are revealed.
  - *Hard:* nothing is revealed.
  - On Easy and Medium the first wrong guess is free.
  - A **Reveal a letter** button (up to 2 uses, -100 points each) lets players trade score for help.
  - Hint 2 (cast/director) unlocks after 1 mistake *or* 3 correct letters, and Hint 3 (plot) after 2 mistakes *or* 5 correct letters.
  - Word, letter and vowel counts are shown above the board.
  - Free letters never include the last two unknown letters, so a title can't be solved without guessing.
- **Security Hardening:** server-side answer protection (including a server-blurred poster), WebSocket origin and message validation, NoSQL/XSS input handling, and layered rate limiting. See **[SECURITY.md](SECURITY.md)** for the threat model and a Burp Suite test plan; run `python -m unittest game.test_security -v` for the automated checks.
- **Resilient TMDB API Integration:** Fetches dynamic movie metadata with custom filters, response caching, strict request timeouts, and an automatic era-aware local fallback list to ensure uninterrupted gameplay during external API outages.
- **Interactive Gameplay & Persistence:** Features letter-by-letter input handling, progressive clue unlocks as mistakes accumulate, and per-tab player identity kept in `sessionStorage` so a page reload rejoins the same seat.
- **Accounts & MongoDB Leaderboard:** JSON-based signup/login using Django's auth system (SQLite), plus a MongoDB-backed global leaderboard. If MongoDB is unreachable the game keeps working and the leaderboard is simply empty.

---

## 🛡️ Security & Backend Architecture Highlights

- **Server-Side Input & State Validation:** WebSocket parameters (mode, language, genre, years, player counts, names) and every letter guess are validated on the server, the 3-mistake limit is enforced server-side, rooms reject extra players once full, and the movie title is only sent to clients after the game ends. WebSocket connections are origin-checked against `ALLOWED_HOSTS`.
- **External API Hardening:** Enforces request timeouts and graceful degradation via a fallback dataset to mitigate cascading failures or Denial-of-Service (DoS) risks caused by slow/unresponsive upstream APIs.
- **Secrets Management:** Credentials (TMDB API key, Django `SECRET_KEY`, MongoDB URI) are read from environment variables / a git-ignored `.env` file; `.env.example` shows the expected keys.

---

## 🛠️ Tech Stack

- **Backend:** Python, Django, Django Channels (ASGI / WebSockets)
- **Database:** MongoDB
- **External APIs:** The Movie Database (TMDB) API
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (WebSocket Client & LocalStorage)

---

## ⚙️ Local Setup & Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/a6jun007/CinematicLetterdle.git
   cd CinematicLetterdle
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   Copy `.env.example` to `.env` and fill in your values:
   ```env
   SECRET_KEY=your-django-secret-key
   DEBUG=True
   ALLOWED_HOSTS=localhost,127.0.0.1,[::1]
   TMDB_API_KEY=your-tmdb-api-key
   MONGO_URI=mongodb://localhost:27017/
   ```
   `TMDB_API_KEY` and `MONGO_URI` are optional: without them the game uses the built-in movie list and an empty leaderboard.

5. **Run database migrations & start the ASGI server**
   ```bash
   python manage.py migrate
   python manage.py runserver
   ```
   *(The default in-memory Channels layer works for a single process. Use `channels_redis` if you run several workers.)*

### Deployment
See **[DEPLOY.md](DEPLOY.md)** for a step-by-step guide to hosting this for free on Render (a `render.yaml` Blueprint is included).
In short: set `DEBUG=False` and a strong `SECRET_KEY`, add your domain to `ALLOWED_HOSTS`, and run on an ASGI server with WebSocket support (Daphne is used). WSGI-only hosts such as PythonAnywhere don't support WebSockets, so rooms will not work there.

---

## 📁 Project Structure

```text
CinematicLetterdle/
├── manage.py
├── requirements.txt
├── .env.example        # Template for your .env (never commit .env)
├── render.yaml         # Render deployment Blueprint
├── DEPLOY.md           # Free hosting guide
├── SECURITY.md         # Threat model and test plan
├── cinematic_letterdle/  # Project settings, URL config, ASGI/WSGI entry points
├── game/
│   ├── consumers.py    # WebSocket consumer: room state, guesses, win logic
│   ├── routing.py      # WebSocket URL routing
│   ├── tmdb.py         # TMDB integration, caching, and era-aware fallback movies
│   ├── mongo.py        # MongoDB leaderboard access (strictly typed inputs)
│   ├── security.py     # Input validation and rate limiting
│   ├── posters.py      # Server-side poster blurring
│   ├── test_security.py # Security regression tests
│   ├── views.py        # Pages and JSON signup/login/logout endpoints
│   └── urls.py
├── templates/game/     # Game UI templates (+ partials/game_state.html)
└── static/             # CSS, game.js WebSocket client, and images
```

---

## 🔮 Future Enhancements

- Implement WebSocket message rate-limiting to prevent socket flooding and spam guesses.
- Add token-based WebSocket authentication (JWT) and room-level access tokens for private lobbies.
- Containerize the application with Docker and Docker Compose (Django + Redis + MongoDB) for one-command deployment.

---

## 👤 Author

**A Arjun**  
- GitHub: [@a6jun007](https://github.com/a6jun007)
- Email: rajeevarjun52@gmail.com