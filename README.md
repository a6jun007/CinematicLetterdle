# Cinematic Letterdle 🎬

A real-time multiplayer movie guessing game built with **Django**, **Django Channels**, and **MongoDB**. Players can compete head-to-head in 1v1 versus rooms, team up in co-op mode, or play solo with live game-state synchronization, progressive hints, and persistent leaderboards.

---

## 🚀 Key Features

- **Real-Time Multiplayer Rooms:** Powered by an ASGI WebSocket backend supporting **Single-Player**, **1v1 Versus**, and **Co-op** game modes with instant game-state broadcasting to all connected players in a room[cite: 1].
- **Resilient TMDB API Integration:** Fetches dynamic movie metadata with custom filters, response caching, strict request timeouts, and an automatic local fallback dataset to ensure uninterrupted gameplay during external API outages[cite: 1].
- **Interactive Gameplay & Persistence:** Features letter-by-letter input handling, progressive clue unlocks, match history tracking, and client-side state persistence.
- **MongoDB Leaderboard & Accounts:** Implements JSON-based user registration and authentication alongside a MongoDB-backed global leaderboard[cite: 1].

---

## 🛡️ Security & Backend Architecture Highlights

- **Server-Side Input & State Validation:** All authentication payloads, room joins, and letter guesses are validated strictly on the server to prevent payload tampering, unauthorized room access, or client-side cheating[cite: 1].
- **External API Hardening:** Enforces request timeouts and graceful degradation via a fallback dataset to mitigate cascading failures or Denial-of-Service (DoS) risks caused by slow/unresponsive upstream APIs[cite: 1].
- **Secrets Management:** Isolates sensitive credentials (TMDB API keys, Django `SECRET_KEY`, and MongoDB connection URIs) using environment variables rather than hardcoding them in source control.

---

## 🛠️ Tech Stack

- **Backend:** Python, Django, Django Channels (ASGI / WebSockets)[cite: 1]
- **Database:** MongoDB[cite: 1]
- **External APIs:** The Movie Database (TMDB) API[cite: 1]
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (WebSocket Client & LocalStorage)

---

## ⚙️ Local Setup & Installation

1. **Clone the repository**
   ```bash
   git clone [https://github.com/a6jun007/CinematicLetterdle.git](https://github.com/a6jun007/CinematicLetterdle.git)
   cd CinematicLetterdle
