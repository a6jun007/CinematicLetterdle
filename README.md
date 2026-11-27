# Cinematic Letterdle 🎬

A real-time multiplayer movie guessing game built with **Django**, **Django Channels**, and **MongoDB**. Players can compete head-to-head in 1v1 versus rooms, team up in co-op mode, or play solo with live game-state synchronization, progressive hints, and persistent leaderboards.

---

## 🚀 Key Features

- **Real-Time Multiplayer Rooms:** Powered by an ASGI WebSocket backend supporting **Single-Player**, **1v1 Versus**, and **Co-op** game modes with instant game-state broadcasting to all connected players in a room.
- **Resilient TMDB API Integration:** Fetches dynamic movie metadata with custom filters, response caching, strict request timeouts, and an automatic local fallback dataset to ensure uninterrupted gameplay during external API outages.
- **Interactive Gameplay & Persistence:** Features letter-by-letter input handling, progressive clue unlocks, match history tracking, and client-side state persistence.
- **MongoDB Leaderboard & Accounts:** Implements JSON-based user registration and authentication alongside a MongoDB-backed global leaderboard.

---

## 🛡️ Security & Backend Architecture Highlights

- **Server-Side Input & State Validation:** All authentication payloads, room joins, and letter guesses are validated strictly on the server to prevent payload tampering, unauthorized room access, or client-side cheating.
- **External API Hardening:** Enforces request timeouts and graceful degradation via a fallback dataset to mitigate cascading failures or Denial-of-Service (DoS) risks caused by slow/unresponsive upstream APIs.
- **Secrets Management:** Isolates sensitive credentials (TMDB API keys, Django `SECRET_KEY`, and MongoDB connection URIs) using environment variables rather than hardcoding them in source control.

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
   Create a `.env` file in the project root and add your configuration:
   ```env
   SECRET_KEY=your-django-secret-key
   DEBUG=True
   TMDB_API_KEY=your-tmdb-api-key
   MONGO_URI=mongodb://localhost:27017/cinematic_letterdle
   ```

5. **Run database migrations & start the ASGI server**
   ```bash
   python manage.py migrate
   python manage.py runserver
   ```
   *(Note: Ensure MongoDB and your Channels channel layer—e.g., Redis or In-Memory—are running before starting the server.)*

---

## 📁 Project Structure

```text
CinematicLetterdle/
├── manage.py
├── letterdle/          # ASGI/WSGI config, routing, and project settings
├── game/               # WebSocket consumers, room state logic, and TMDB integration
├── accounts/           # JSON signup/login endpoints and server-side validation
├── data/               # Fallback movie dataset for offline/API-outage resilience
├── templates/          # Game UI templates
└── static/             # CSS, JavaScript WebSocket handlers, and assets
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