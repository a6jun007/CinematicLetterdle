import json
import random
import asyncio
from urllib.parse import parse_qs
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import sync_to_async
from django.core import signing
from collections import deque
import time
import uuid
from .tmdb import fetch_random_movie, get_era_fallback, GENRES, LANGUAGES
from . import security
from .security import ROOM_CODE_RE, PID_RE
from .scoring import calculate_dynamic_score

ROOMS = {}

MAX_MISTAKES = 3
VALID_MODES = ('single', 'versus', 'coop')
VALID_COOP_TYPES = ('together', 'teams')
VALID_DIFFICULTIES = ('easy', 'medium', 'hard')
MAX_NAME_LENGTH = 30

# --- Beginner-friendly hint system ---------------------------------------
# Letters ordered roughly by how common they are in movie titles.
LETTER_PRIORITY = 'RSTLNEAIOHDCMUPGBFYWKVXZJQ'
VOWELS = set('AEIOU')
MIN_HIDDEN_LETTERS = 2      # starter/hint reveals never leave fewer unknown letters than this
MAX_PAID_HINTS = 2          # "Reveal a letter" uses per board
HINT_COST = 100             # score points per paid hint
MISTAKE_COST = 200          # score points per mistake
FREE_MISS_DIFFICULTIES = ('easy', 'medium')   # first wrong guess is free
BLUR_BY_DIFFICULTY = {'easy': 12, 'medium': 24, 'hard': 24}
CLUE2_CORRECT_GUESSES = 3   # correct guesses that unlock Hint 2 (besides mistakes)
CLUE3_CORRECT_GUESSES = 5   # correct guesses that unlock Hint 3 (besides mistakes)


def pick_starter_letters(title, difficulty):
    """Letters shown for free at the start.

    easy:   the first letter of every word + 1 common letter
    medium: 2 common letters (R S T L N E ...)
    hard:   nothing
    Capped so a third of the letters at most are given away and at least
    MIN_HIDDEN_LETTERS stay hidden (so short titles can't be solved for free).
    """
    letters = {c for c in title if 'A' <= c <= 'Z'}
    if difficulty == 'easy':
        chosen = []
        for word in title.split():
            first = word[0]
            if first in letters and first not in chosen:
                chosen.append(first)
        extras_wanted = 1
    elif difficulty == 'medium':
        chosen = []
        extras_wanted = 2
    else:
        return []

    extras = 0
    for letter in LETTER_PRIORITY:
        if extras >= extras_wanted:
            break
        if letter in letters and letter not in chosen:
            chosen.append(letter)
            extras += 1

    cap = max(0, min(len(letters) - MIN_HIDDEN_LETTERS, max(1, len(letters) // 3)))
    return chosen[:cap]


def new_board(room_state):
    starters = list(room_state.get('starter_letters', []))
    return {
        'guessed_letters': [],
        'revealed_letters': starters,   # free letters (starters + paid hints)
        'mistakes': 0,
        'progress': len(starters),      # distinct title letters known so far
        'hints_used': 0,
        'free_miss_used': False,
    }


def hidden_letters(room_state, board):
    """Title letters this board hasn't found yet."""
    known = set(board['guessed_letters']) | set(board['revealed_letters'])
    return [l for l in room_state['target_set'] if l not in known]


def correct_guess_count(room_state, board):
    return sum(1 for g in board['guessed_letters'] if g in room_state['target_set'])


def board_score(board):
    return max(0, 1000 - board['mistakes'] * MISTAKE_COST - board['hints_used'] * HINT_COST)
ROOM_CLEANUP_DELAY = 300  # seconds an empty room is kept (allows page reloads)


def _first(params, key, default=''):
    values = params.get(key)
    return values[0] if values else default


def _clean_year(value):
    value = (value or '').strip()
    return value if (value.isdigit() and len(value) == 4) else ''


def _clean_name(value):
    return security.clean_player_name(value, MAX_NAME_LENGTH)


ALLOWED_ACTIONS = ('set_info', 'start_game', 'guess', 'reveal_hint')
VALID_TEAMS = ('team_A', 'team_B')
ERROR_MESSAGES = {
    'bad_request': "That request wasn't valid.",
    'rate_limited': 'Too many requests. Please wait a minute and try again.',
    'too_many_connections': 'Too many open connections from your network.',
    'server_busy': 'The server is busy right now. Please try again later.',
    'room_full': 'This room is full.',
}

class GameConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_code = self.scope['url_route']['kwargs']['room_code'].upper()   # codes are case-insensitive
        self.room_group_name = f'game_{self.room_code}'
        self._counted = False        # counted in the room's connection total
        self._ip_counted = False     # counted in the per-IP connection cap
        self.ip = security.ws_client_ip(self.scope)
        self.bucket = security.TokenBucket(security.WS_BUCKET_CAPACITY, security.WS_REFILL_PER_SEC)
        self.violations = deque()

        # Accept connection immediately so the browser handshake never hangs or times out
        await self.accept()

        if not ROOM_CODE_RE.fullmatch(self.room_code):
            await self._reject('bad_request', 4000)
            return
        if not security.IP_CONNECT.allow(self.ip):
            await self._reject('rate_limited', 4008)
            return
        if not security.WS_CONNECTIONS.acquire(self.ip, security.MAX_CONNECTIONS_PER_IP):
            await self._reject('too_many_connections', 4008)
            return
        self._ip_counted = True

        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        query_string = self.scope['query_string'].decode()
        params = parse_qs(query_string)

        # Invite links / the Join button add join=1: only enter a room that already
        # exists, instead of silently creating an empty one when the code is mistyped.
        if _first(params, 'join') == '1' and self.room_code not in ROOMS:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'code': 'room_not_found',
                'message': f"Room {self.room_code} doesn't exist (or has expired). "
                           "Check the code with the host and try again."
            }))
            await self.close(code=4004)
            return

        # Everything below comes from the client, so validate it.
        self.mode = _first(params, 'mode', 'coop')
        if self.mode not in VALID_MODES:
            self.mode = 'coop'
        raw_pid = _first(params, 'pid').strip()
        if not raw_pid:
            self.pid = uuid.uuid4().hex
        elif PID_RE.fullmatch(raw_pid):
            self.pid = raw_pid
        else:
            await self._reject('bad_request', 4000)
            return
        self.lang = _first(params, 'lang', 'en')
        if self.lang not in LANGUAGES:
            self.lang = 'en'
        try:
            self.max_players = max(1, min(8, int(_first(params, 'max_players', '2'))))
        except ValueError:
            self.max_players = 2
        self.coop_type = _first(params, 'coop_type', 'together')
        if self.coop_type not in VALID_COOP_TYPES:
            self.coop_type = 'together'
        self.difficulty = _first(params, 'difficulty', 'medium')
        if self.difficulty not in VALID_DIFFICULTIES:
            self.difficulty = 'medium'
        self.year_from = _clean_year(_first(params, 'year_from'))
        self.year_to = _clean_year(_first(params, 'year_to'))
        self.genre = _first(params, 'genre').strip()
        if self.genre not in GENRES:
            self.genre = ''

        # Normalize single-year search: if only one year provided, search that exact year
        if self.year_from and not self.year_to:
            self.year_to = self.year_from
        elif not self.year_from and self.year_to:
            self.year_from = self.year_to

        if self.year_from and self.year_to:
            try:
                if int(self.year_from) > int(self.year_to):
                    self.year_from, self.year_to = self.year_to, self.year_from
            except ValueError:
                pass

        if self.mode == 'single':
            self.max_players = 1

        if self.room_code not in ROOMS:
            if len(ROOMS) >= security.MAX_ROOMS:
                await self._reject('server_busy', 4009)
                return
            if not security.IP_ROOM_CREATE.allow(self.ip):
                await self._reject('rate_limited', 4008)
                return
            try:
                # Limit external movie fetch to 8.0 seconds max so user is never stuck waiting
                movie_data = await asyncio.wait_for(
                    sync_to_async(fetch_random_movie)(
                        lang=self.lang,
                        difficulty=self.difficulty,
                        year_from=self.year_from,
                        year_to=self.year_to,
                        genre=self.genre
                    ),
                    timeout=8.0
                )
            except Exception as e:
                print(f"Movie fetch timed out or failed for {self.room_code} ({e}), using instant fallback")
                movie_data = None

            if not movie_data or not movie_data.get('title'):
                movie_data = get_era_fallback(lang=self.lang, year_from=self.year_from, year_to=self.year_to)

            target = movie_data['title'].replace(" ", "")
            target_set = set(target)
            starter_letters = pick_starter_letters(movie_data['title'], self.difficulty)
            
            ROOMS.setdefault(self.room_code, {
                'movie': movie_data,
                'target_set': list(target_set),
                'starter_letters': starter_letters,
                'mode': self.mode,
                'max_players': self.max_players,
                'coop_type': self.coop_type,
                'status': 'playing' if self.mode == 'single' else 'waiting',
                'started_at': time.monotonic() if self.mode == 'single' else None,
                'winner': None,
                'winner_score': None,
                'connections': 0,
                'players': {}, # Maps pid -> board_id
                'player_info': {}, # Maps pid -> {'name': str}
                'boards': {},  # Maps board_id -> state
                'settings': {
                    'difficulty': self.difficulty,
                    'year_from': self.year_from,
                    'year_to': self.year_to,
                    'genre': self.genre,
                    'genre_name': GENRES.get(self.genre, ''),
                    'lang': self.lang,
                    'lang_name': LANGUAGES.get(self.lang, '')
                }
            })

        # Adopt the room's real settings (this also covers losing a creation race).
        self.mode = ROOMS[self.room_code]['mode']
        self.max_players = ROOMS[self.room_code]['max_players']
        self.coop_type = ROOMS[self.room_code]['coop_type']

        # Reject new players once the room is full (reconnecting players keep their seat).
        if (self.pid not in ROOMS[self.room_code]['players']
                and len(ROOMS[self.room_code]['players']) >= ROOMS[self.room_code]['max_players']):
            await self._reject('room_full', 4003)
            return

        ROOMS[self.room_code]['connections'] += 1
        self._counted = True

        if self.pid not in ROOMS[self.room_code]['players']:
            if self.mode in ['single', 'versus']:
                board_id = self.pid
            elif self.mode == 'coop':
                if self.coop_type == 'together':
                    board_id = 'team_all'
                else:
                    team_a = sum(1 for b in ROOMS[self.room_code]['players'].values() if b == 'team_A')
                    team_b = sum(1 for b in ROOMS[self.room_code]['players'].values() if b == 'team_B')
                    board_id = 'team_A' if team_a <= team_b else 'team_B'

            ROOMS[self.room_code]['players'][self.pid] = board_id

            if board_id not in ROOMS[self.room_code]['boards']:
                ROOMS[self.room_code]['boards'][board_id] = new_board(ROOMS[self.room_code])

        # Determine player display name (prioritize authenticated user, then param, then fallback)
        display_name = None
        user = self.scope.get('user')
        if user and user.is_authenticated and getattr(user, 'username', None):
            display_name = user.username
        else:
            display_name = _clean_name(_first(params, 'username') or _first(params, 'name'))

        if not display_name:
            display_name = f"Player {self.pid[-4:]}"

        if self.pid not in ROOMS[self.room_code]['player_info']:
            ROOMS[self.room_code]['player_info'][self.pid] = {
                'name': display_name,
                'is_ready': False
            }

        # Send initial state directly to the connecting client immediately
        await self.game_update({'state': ROOMS[self.room_code]})

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'game_update',
                'state': ROOMS[self.room_code]
            }
        )

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )

        if getattr(self, '_ip_counted', False):
            security.WS_CONNECTIONS.release(self.ip)
            self._ip_counted = False

        room = ROOMS.get(self.room_code)
        if room is not None and getattr(self, '_counted', False):
            room['connections'] = max(0, room['connections'] - 1)
            if room['connections'] == 0:
                # Keep the room briefly so a page reload can rejoin, then free it.
                asyncio.create_task(self._cleanup_room_later(self.room_code))

    @staticmethod
    async def _cleanup_room_later(room_code):
        await asyncio.sleep(ROOM_CLEANUP_DELAY)
        room = ROOMS.get(room_code)
        if room is not None and room['connections'] == 0:
            ROOMS.pop(room_code, None)

    async def _reject(self, code, close_code):
        """Tell the client why, then close the socket."""
        try:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'code': code,
                'message': ERROR_MESSAGES.get(code, ERROR_MESSAGES['bad_request']),
            }))
        finally:
            await self.close(code=close_code)

    async def _violation(self):
        """Count a bad or over-limit message; drop clients that keep doing it."""
        now = time.monotonic()
        self.violations.append(now)
        while self.violations and self.violations[0] < now - security.WS_VIOLATION_WINDOW:
            self.violations.popleft()
        if len(self.violations) >= security.WS_MAX_VIOLATIONS:
            await self._reject('rate_limited', 1008)

    async def receive(self, text_data=None, bytes_data=None):
        # Only small JSON text frames are accepted.
        if text_data is None:
            await self._violation()
            return
        if len(text_data) > security.WS_MAX_FRAME_CHARS:
            await self._reject('bad_request', 1009)
            return

        # Per-socket burst limit and per-IP limit across all of that IP's sockets.
        if not self.bucket.allow() or not security.IP_MESSAGES.allow(self.ip):
            await self._violation()
            return

        try:
            text_data_json = json.loads(text_data)
        except (TypeError, ValueError):
            await self._violation()
            return
        if not isinstance(text_data_json, dict):
            await self._violation()
            return
        action = text_data_json.get('action')
        if action not in ALLOWED_ACTIONS:
            await self._violation()
            return

        room_state = ROOMS.get(self.room_code)
        if room_state is None or self.pid not in room_state['players']:
            return

        if action == 'set_info':
            name = _clean_name(text_data_json.get('name'))
            team = text_data_json.get('team')

            if name:
                room_state['player_info'][self.pid]['name'] = name
            
            if isinstance(team, str) and room_state['coop_type'] == 'teams' and team in VALID_TEAMS:
                room_state['players'][self.pid] = team
                if team not in room_state['boards']:
                    room_state['boards'][team] = new_board(room_state)
                    
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'game_update',
                    'state': room_state
                }
            )
            
        elif action == 'start_game':
            if all_joined and all_ready:
                room_state['status'] = 'playing'
            if room_state.get('started_at') is None:
                room_state['started_at'] = time.monotonic()

            # Toggle ready state
            if self.pid in room_state['player_info']:
                room_state['player_info'][self.pid]['is_ready'] = True
                
            # Check if all players have joined and are ready
            all_joined = len(room_state['players']) == room_state['max_players']
            all_ready = all(info.get('is_ready') for info in room_state['player_info'].values())
            
            if all_joined and all_ready:
                room_state['status'] = 'playing'
                
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'game_update',
                    'state': room_state
                }
            )

        elif action == 'reveal_hint':
            if room_state.get('winner') or room_state.get('status') == 'waiting':
                return

            board_id = room_state['players'][self.pid]
            state = room_state['boards'][board_id]

            if state['mistakes'] >= MAX_MISTAKES or state['hints_used'] >= MAX_PAID_HINTS:
                return

            hidden = hidden_letters(room_state, state)
            # Never reveal the last letters: the player must still win by guessing.
            if len(hidden) <= MIN_HIDDEN_LETTERS:
                return

            letter = random.choice(hidden)
            state['revealed_letters'].append(letter)
            state['hints_used'] += 1
            state['progress'] += 1

            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'game_update',
                    'state': room_state
                }
            )

        elif action == 'guess':
            raw_letter = text_data_json.get('letter')
            # Exactly one ASCII letter. (Rules out look-alikes such as 'ı' or 'ſ' that
            # upper-case to I / S, and multi-character results like 'ß' -> 'SS'.)
            if (not isinstance(raw_letter, str) or len(raw_letter) != 1
                    or not raw_letter.isascii() or not raw_letter.isalpha()):
                return
            letter = raw_letter.upper()

            if room_state.get('winner') or room_state.get('status') == 'waiting':
                return

            board_id = room_state['players'][self.pid]
            state = room_state['boards'][board_id]

            # Enforce the mistake limit on the server, not just in the UI.
            if state['mistakes'] >= MAX_MISTAKES:
                return

            # Letters already shown for free can't be guessed again.
            if letter in state['revealed_letters']:
                return

            if letter not in state['guessed_letters']:
                state['guessed_letters'].append(letter)
                if letter in room_state['target_set']:
                    state['progress'] += 1
                    state['current_hit_streak'] = state.get('current_hit_streak', 0) + 1
                    state['max_hit_streak'] = max(
                        state.get('max_hit_streak', 0),
                        state['current_hit_streak']
                    )

                    if state['progress'] >= len(room_state['target_set']):
                        room_state['winner'] = board_id

                        winner_name = None
                        user = self.scope.get('user')
                        if user and user.is_authenticated and getattr(user, 'username', None):
                            winner_name = user.username
                        elif board_id in room_state['player_info']:
                            winner_name = room_state['player_info'][board_id]['name']
                        elif self.pid in room_state['player_info']:
                            winner_name = room_state['player_info'][self.pid]['name']
                        elif board_id == 'team_A':
                            winner_name = 'Team A'
                        elif board_id == 'team_B':
                            winner_name = 'Team B'
                        else:
                            winner_name = f"Player {self.pid[-4:]}"

                        started_at = room_state.get('started_at')
                        elapsed = (time.monotonic() - started_at) if started_at else 30.0

                        score_data = calculate_dynamic_score(room_state, board_id, state, elapsed)
                        room_state['winner_score'] = score_data
                        score = score_data['total']

                        from . import mongo
                        try:
                            await sync_to_async(mongo.add_score)(winner_name, score, room_state['mode'])
                        except Exception as e:
                            print(f"Could not save score: {type(e).__name__}")
                else:
                    state['current_hit_streak'] = 0
                    if (room_state['settings'].get('difficulty') in FREE_MISS_DIFFICULTIES
                            and not state['free_miss_used']):
                        state['free_miss_used'] = True   # first wrong guess is free
                    else:
                        state['mistakes'] += 1

                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        'type': 'game_update',
                        'state': room_state
                    }
                )

    async def game_update(self, event):
        state = event['state']
        board_id = state['players'].get(self.pid)
        local_state = state['boards'].get(board_id) if board_id else None
        mistakes = local_state['mistakes'] if local_state else 0
        is_game_over = state.get('winner') is not None or mistakes >= MAX_MISTAKES
        
        def get_board_name(b_id):
            if b_id == 'team_A': return 'Team A'
            if b_id == 'team_B': return 'Team B'
            if b_id == 'team_all': return 'Team'
            if b_id in state['player_info']: return state['player_info'][b_id]['name']
            return f"Player {b_id[-4:]}"

        opponents = []
        if board_id:
            for b_id, b_state in state['boards'].items():
                if b_id != board_id:
                    opponents.append({
                        'id': b_id,
                        'name': get_board_name(b_id),
                        'progress': b_state['progress'],
                        'mistakes': b_state['mistakes']
                    })
        
        word_board = []
        title_words = []
        current_word = []
        won = True
        guessed = [g.upper() for g in (local_state['guessed_letters'] if local_state else [])]
        revealed = [g.upper() for g in (local_state.get('revealed_letters', []) if local_state else [])]
        known_letters = set(guessed) | set(revealed)
        for char in state['movie']['title']:
            if char == ' ':
                word_board.append({'type': 'space'})
                if current_word:
                    title_words.append(current_word)
                    current_word = []
            else:
                is_letter = char.isalpha()
                is_revealed = (not is_letter) or (char.upper() in known_letters)
                if is_revealed:
                    word_board.append({'type': 'letter', 'char': char, 'guessed': True})
                    current_word.append({'char': char, 'guessed': True})
                else:
                    word_board.append({'type': 'letter', 'char': '', 'guessed': False})
                    current_word.append({'char': '', 'guessed': False})
                    won = False
        if current_word:
            title_words.append(current_word)
                    
        keyboard_rows = []
        for row in [list('QWERTYUIOP'), list('ASDFGHJKL'), list('ZXCVBNM')]:
            kb_row = []
            for letter in row:
                kb_class = "key"
                disabled = state['status'] == 'waiting' or is_game_over
                if letter in revealed:
                    disabled = True
                    kb_class += " correct revealed"
                elif letter in guessed:
                    disabled = True
                    if letter in state['target_set']:
                        kb_class += " correct"
                    else:
                        kb_class += " incorrect"
                kb_row.append({'letter': letter, 'class': kb_class, 'disabled': disabled})
            keyboard_rows.append(kb_row)
            
        difficulty = state.get('settings', {}).get('difficulty') or 'easy'
        base_blur = BLUR_BY_DIFFICULTY.get(difficulty, 24)
        blur_amount = 0 if (is_game_over or mistakes >= MAX_MISTAKES) else max(0, round(base_blur * (1 - mistakes / MAX_MISTAKES)))

        # The poster is blurred on the server; the browser never gets the sharp image
        # until the game is over. The URL is signed so the blur level can't be edited.
        poster_src = ''
        if state['movie'].get('poster'):
            # Signer (no timestamp): the same blur level always gives the same URL, so the
            # browser keeps the cached image instead of reloading it after every guess.
            poster_src = '/poster/' + signing.Signer(salt='poster').sign_object(
                {'r': self.room_code, 'b': int(blur_amount)}
            ) + '/'

        # Extra guidance for the local player
        title_letters = [c for c in state['movie']['title'] if 'A' <= c.upper() <= 'Z']
        correct_guesses = correct_guess_count(state, local_state) if local_state else 0
        hints_used = local_state.get('hints_used', 0) if local_state else 0
        hidden_count = len(hidden_letters(state, local_state)) if local_state else 0
        can_reveal_hint = bool(
            local_state
            and state['status'] == 'playing'
            and not is_game_over
            and hints_used < MAX_PAID_HINTS
            and hidden_count > MIN_HIDDEN_LETTERS
        )
        free_miss_available = bool(
            local_state
            and difficulty in FREE_MISS_DIFFICULTIES
            and not local_state.get('free_miss_used', False)
            and not is_game_over
        )
        # Easy mode shows the lead actor and tagline up front (server-side gated).
        lead_actor = ''
        tagline = ''
        if difficulty == 'easy':
            cast_text = state['movie'].get('cast') or ''
            if cast_text and 'unavailable' not in cast_text.lower():
                lead_actor = cast_text.split(',')[0].strip()
            tagline = state['movie'].get('tagline') or ''

        
        lobby_players = []
        for p_id, info in state['player_info'].items():
            team_display = ''
            p_board = state['players'].get(p_id)
            if p_board == 'team_A': team_display = ' - [Team A]'
            elif p_board == 'team_B': team_display = ' - [Team B]'
            lobby_players.append({
                'name': info['name'],
                'team_display': team_display,
                'is_ready': info.get('is_ready', False)
            })

        winner_title = ""
        winner_color = ""
        if state.get('winner'):
            if state['winner'] == board_id:
                winner_title = "You Won!"
                winner_color = "var(--correct)"
            else:
                winner_title = f"{get_board_name(state['winner'])} Won!"
                winner_color = "var(--incorrect)"
        elif mistakes >= MAX_MISTAKES:
            winner_title = "Game Over"
            winner_color = "var(--incorrect)"
            
        local_name = state['player_info'].get(self.pid, {}).get('name', '')
        local_ready = state['player_info'].get(self.pid, {}).get('is_ready', False)
        winner_score = state.get('winner_score') if state.get('winner') else None
        
        context = {
            'winner_score': winner_score,
            'did_local_win': bool(state.get('winner') and state['winner'] == board_id),
            'current_hit_streak': local_state.get('current_hit_streak', 0) if local_state else 0,
            'room_code': self.room_code,
            'state': state,
            'local_state': local_state,
            'local_board_id': board_id,
            'opponents': opponents,
            'has_opponents': len(opponents) > 0,
            'mistakes': mistakes,
            'max_mistakes': 3,
            'target_len': len(state['target_set']),
            'word_board': word_board,
            'title_words': title_words,
            'keyboard_rows': keyboard_rows,
            'blur_amount': blur_amount,
            'tier2_unlocked': mistakes >= 1 or correct_guesses >= CLUE2_CORRECT_GUESSES,
            'tier3_unlocked': mistakes >= 2 or correct_guesses >= CLUE3_CORRECT_GUESSES,
            'poster_src': poster_src,
            'title_letter_count': len(title_letters),
            'title_vowel_count': sum(1 for c in title_letters if c.upper() in VOWELS),
            'title_word_count': len(state['movie']['title'].split()),
            'starter_letters': ', '.join(state.get('starter_letters', [])),
            'can_reveal_hint': can_reveal_hint,
            'hints_left': max(0, MAX_PAID_HINTS - hints_used),
            'hint_cost': HINT_COST,
            'free_miss_available': free_miss_available,
            'lead_actor': lead_actor,
            'tagline': tagline,
            'lobby_players': lobby_players,
            'is_waiting': state.get('status') == 'waiting',
            'is_game_over': is_game_over,
            'show_team_selection': state.get('mode') == 'coop' and state.get('coop_type') == 'teams',
            'winner_title': winner_title,
            'winner_color': winner_color,
            'local_pid': self.pid,
            'local_name': local_name,
            'local_team': board_id if state.get('coop_type') == 'teams' else '',
            'local_ready': local_ready,
            'settings': state.get('settings', {}),
        }
        
        from django.template.loader import render_to_string
        html = await sync_to_async(render_to_string)('game/partials/game_state.html', context)

        await self.send(text_data=json.dumps({
            'type': 'update',
            'html': html
        }))

def new_board(room_state):
    starters = list(room_state.get('starter_letters', []))
    return {
        'guessed_letters': [],
        'revealed_letters': starters,   # free letters (starters + paid hints)
        'mistakes': 0,
        'progress': len(starters),      # distinct title letters known so far
        'hints_used': 0,
        'free_miss_used': False,
        'current_hit_streak': 0,
        'max_hit_streak': 0,
    }