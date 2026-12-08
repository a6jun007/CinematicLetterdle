# Hosting Cinematic Letterdle for free (Render)

Render's free web service supports WebSockets (needed for multiplayer) and doesn't ask for a credit card.
This project already includes a `render.yaml` Blueprint, so most of the setup is automatic.

## 1. Protect your secrets first
- Your MongoDB password and TMDB key were in files you shared, so **create new ones** (Atlas: *Database Access*, edit the user's password; TMDB: generate a new API key) and use the new values below.
- `.env` and `db.sqlite3` are in `.gitignore` and must **not** go to GitHub. If you committed them before, run:
  ```bash
  git rm --cached .env db.sqlite3
  git commit -m "Stop tracking secrets and local database"
  ```

## 2. Push the project to GitHub
```bash
git add .
git commit -m "Prepare for deployment"
git push
```

## 3. Allow Render to reach MongoDB Atlas
Atlas → *Network Access* → *Add IP Address* → **Allow access from anywhere** (`0.0.0.0/0`).
Render's free plan has no fixed IP address, so a single allowed IP won't work. Keep a strong database password.

## 4. Create the service on Render
1. Sign up at https://render.com with your GitHub account.
2. **New → Blueprint** → choose your `CinematicLetterdle` repository.
3. Render reads `render.yaml`. When asked, enter:
   - `TMDB_API_KEY` = your (new) TMDB key
   - `MONGO_URI` = your Atlas connection string
   - `DATABASE_URL` = leave empty for now (see "User accounts" below)
   - `TRUSTED_PROXY_COUNT` is already set to `1` in `render.yaml`
4. Click **Apply**. The first build takes a few minutes.
5. Open `https://<your-service>.onrender.com`. Create a room, copy the invite link, and open it on your phone to test multiplayer.

## What to expect on the free plan
- **Sleeps when idle:** after 15 minutes with no web requests or WebSocket messages the service stops. The next visit takes about a minute to wake up. Active games keep it awake.
- **750 free hours a month,** which is enough for one service to run all month.
- **Rooms live in memory,** so running games disappear when the service restarts or redeploys.
- **The disk is temporary.** Anything saved to `db.sqlite3` (user accounts) is erased on every restart. See below.
- Free-tier rules change, so check https://render.com/docs/free before relying on them.

## User accounts that survive restarts
Pick one:
1. **Accept the reset:** guests can still play; only signed-up accounts vanish when the service restarts.
2. **Use a free external Postgres** (for example Neon or Supabase; check their current free limits). Create a database, copy its connection string, and set it as `DATABASE_URL` in Render → *Environment*. The project switches to it automatically and creates the tables on start.

## Optional: keep it awake
A free uptime monitor (such as UptimeRobot) that opens your home page every 5-10 minutes stops the service sleeping. One always-on service fits within the 750 free hours.

## Troubleshooting
| Problem | Likely cause |
|---|---|
| "Bad Request (400)" | Your domain isn't in `ALLOWED_HOSTS`. On Render this is added automatically; for a custom domain add it to the `ALLOWED_HOSTS` variable. |
| Login/signup returns 403 | For a custom domain add `https://yourdomain.com` to `CSRF_TRUSTED_ORIGINS`. |
| Stuck on "Connecting to game server" | Check Render *Logs*. The service may still be waking up (wait a minute and refresh). |
| Everyone gets "Too many requests" / limits hit too early | All players appear to share one IP. `render.yaml` sets `TRUSTED_PROXY_COUNT=1`; if your host adds a different number of proxy hops, change it (see SECURITY.md). |
| Leaderboard empty | Check `MONGO_URI` and Atlas Network Access. The game still works without it. |
| Static files (CSS/JS) missing | Make sure the build command ran `collectstatic` (it's in `render.yaml`). |
