# Security design & test plan

What the app defends against, where the control lives, and how to try to break it (for example with Burp Suite).

## Threat model summary
| Threat | Control | Code |
|---|---|---|
| **Answer leakage** (title, hints, poster) | The room state lives only in server memory. The browser receives rendered HTML, never the movie object. The title, cast/director and plot are only rendered once unlocked. Hidden letters carry no character. The poster is **blurred on the server** (signed URL, so the blur level can't be edited); the sharp image is sent only after the game ends. | `consumers.py` (`game_update`), `posters.py`, `views.poster`, `game_state.html` |
| **Cross-Site WebSocket Hijacking** | `AllowedHostsOriginValidator` rejects sockets whose `Origin` isn't in `ALLOWED_HOSTS`. | `asgi.py` |
| **Malformed / hostile WebSocket messages** | Text frames only, max 1024 chars; JSON object required; `action` allow-list; letter must be exactly one ASCII letter; names pass a character allow-list; team must be `team_A`/`team_B`; query params are allow-listed (mode, language, genre, years, player count); room codes `[A-Za-z0-9]{4,12}`; player ids `[A-Za-z0-9_-]{1,64}`. Repeated bad messages close the socket (1008). | `consumers.py`, `security.py`, `routing.py` |
| **Client-side tampering of game rules** | Mistake limit, free-miss rule, hint costs, hint limits, winner and score are all decided on the server. Starter letters can't be guessed twice. | `consumers.py` |
| **NoSQL injection** | Only plain `str`/`int` values are written to or returned from MongoDB (`{"$ne": ""}` is rejected); no user input is used in a query filter; login identifiers must be strings. | `mongo.py`, `views.py` |
| **XSS** | Django auto-escaping everywhere (a test fails if `|safe`, `mark_safe` or `autoescape off` appear); names are reduced to a safe alphabet; the room code is `escapejs`-ed and restricted by the URL pattern. | `security.clean_player_name`, templates, `test_security.py` |
| **Brute force / flooding** | Per-socket token bucket (5 msgs/s, burst 10); per-IP message, connect (40/min), simultaneous-connection (25) and room-creation (6/min) limits; global room cap (300); login 10/5 min per IP and 8 failures/10 min per account; signup 5/10 min per IP; poster endpoint 240/min per IP. | `security.py`, `consumers.py`, `views.py` |
| **Spoofed client IP** | `X-Forwarded-For` is only trusted for the number of proxies you configure (`TRUSTED_PROXY_COUNT`), counting from the right. | `security.client_ip` |
| **SSRF through the poster proxy** | The server only fetches `https://image.tmdb.org/` URLs taken from its own room data, never from user input; 3 MB cap, 5 s timeout. | `posters.py` |
| **Guessable room codes / player ids** | 6 characters from `crypto.getRandomValues` (about 10^9 codes); player ids are crypto-random. | `index.html`, `game.js` |
| **Info leaks / CSRF** | Generic error messages (no exception text); logout is POST-only; CSRF protection on forms; secure, HTTP-only, SameSite cookies; `X-Frame-Options: DENY`; `nosniff`. | `views.py`, `settings.py` |

## Run the automated checks
```bash
python -m unittest game.test_security -v
```
These cover validation, rate limiting, client-IP handling, server-side poster blur (edge energy drops by more than 90%), and a scan of the template that fails if the title, director/cast, plot, sharp poster or a hidden letter can be rendered before it is unlocked.

## Try to break it (Burp Suite checklist)
1. **WebSocket history:** Proxy → *WebSockets history*. Confirm every server frame is `{"type": "update", "html": "..."}` and that the HTML for a fresh round contains no title text, director, cast or plot.
2. **Tamper with a guess:** Intercept a `guess` frame and try `{"action":"guess","letter":{"$ne":""}}`, `"AB"`, `"ß"`, `"ı"`, an empty string, a 2 MB string, and a binary frame. Expect: ignored, then the socket closes after repeated violations.
3. **Replay / flood:** Send 100 `guess` frames in a second. Expect most to be dropped and the socket to close with code 1008.
4. **Beyond the mistake limit:** After 3 mistakes, send more guesses. Expect no effect.
5. **Cross-site hijack:** Replay the WebSocket handshake with `Origin: https://evil.example`. Expect rejection.
6. **Poster token:** Edit the token in `/poster/<token>/` (change a character, or try to substitute a smaller blur). Expect `404`. Request the poster directly from TMDB's URL: it never appears in the page.
7. **Room abuse:** Create more than 6 rooms in a minute from one IP; open more than 25 sockets. Expect close codes 4008 and an error message.
8. **Login:** Send JSON objects/arrays as `identifier`/`password` (expect 400); 11 attempts in 5 minutes (expect 429).
9. **XSS:** Set your player name to `<img src=x onerror=alert(1)>` and `{"$ne":1}`. Expect only harmless text in the lobby for every player.

## Known limits (be honest about them)
- Game state and rate limits are in process memory. That is correct for one server instance (the free-tier setup); several instances need Redis for both Channels and the limiters.
- The `pid` in the WebSocket URL is a bearer token for a seat in that room. It is never shown to other players, but anyone who learns it can take that seat. Use HTTPS (`wss://`) in production.
- Per-IP limits treat everyone behind one shared address (a school or office) as one client; limits are generous for that reason. Set `TRUSTED_PROXY_COUNT` correctly or all players behind your host's proxy will share one address.
- There is no Content-Security-Policy yet (the templates use inline scripts and styles). Adding one is the next hardening step.
- Players in the same room can still tell each other the answer; that can't be prevented.
