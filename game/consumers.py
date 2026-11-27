import json
import asyncio
from urllib.parse import parse_qs
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import sync_to_async
from .tmdb import fetch_random_movie, get_era_fallback, GENRES, LANGUAGES

ROOMS = {}

class GameConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_code = self.scope['url_route']['kwargs']['room_code']
        self.room_group_name = f'game_{self.room_code}'
        
        # Accept connection immediately so the browser handshake never hangs or times out
        await self.accept()
        
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )

        query_string = self.scope['query_string'].decode()
        params = parse_qs(query_string)
        self.mode = params.get('mode', ['coop'])[0]
        self.pid = params.get('pid', [self.channel_name])[0]
        self.lang = params.get('lang', ['en'])[0]
        self.max_players = int(params.get('max_players', ['2'])[0])
        self.coop_type = params.get('coop_type', ['together'])[0]
        self.difficulty = params.get('difficulty', ['medium'])[0]
        self.year_from = params.get('year_from', [''])[0].strip()
        self.year_to = params.get('year_to', [''])[0].strip()
        self.genre = params.get('genre', [''])[0].strip()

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
            
            ROOMS[self.room_code] = {
                'movie': movie_data,
                'target_set': list(target_set),
                'mode': self.mode,
                'max_players': self.max_players,
                'coop_type': self.coop_type,
                'status': 'playing' if self.mode == 'single' else 'waiting',
                'winner': None,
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
            }
        else:
            self.mode = ROOMS[self.room_code]['mode']
            self.max_players = ROOMS[self.room_code]['max_players']
            self.coop_type = ROOMS[self.room_code]['coop_type']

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
                ROOMS[self.room_code]['boards'][board_id] = {
                    'guessed_letters': [],
                    'mistakes': 0,
                    'progress': 0
                }

        # Determine player display name (prioritize authenticated user, then param, then fallback)
        display_name = None
        user = self.scope.get('user')
        if user and user.is_authenticated and getattr(user, 'username', None):
            display_name = user.username
        else:
            display_name = params.get('username', [None])[0] or params.get('name', [None])[0]
            if display_name:
                display_name = display_name.strip()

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

    async def receive(self, text_data):
        text_data_json = json.loads(text_data)
        action = text_data_json.get('action')

        if action == 'set_info':
            name = text_data_json.get('name')
            team = text_data_json.get('team')
            room_state = ROOMS[self.room_code]
            
            if name:
                room_state['player_info'][self.pid]['name'] = name
            
            if team and room_state['coop_type'] == 'teams' and team in ['team_A', 'team_B']:
                room_state['players'][self.pid] = team
                if team not in room_state['boards']:
                    room_state['boards'][team] = {
                        'guessed_letters': [],
                        'mistakes': 0,
                        'progress': 0
                    }
                    
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'game_update',
                    'state': room_state
                }
            )
            
        elif action == 'start_game':
            room_state = ROOMS[self.room_code]
            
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

        elif action == 'guess':
            letter = text_data_json.get('letter').upper()
            room_state = ROOMS[self.room_code]
            
            if room_state.get('winner') or room_state.get('status') == 'waiting':
                return
                
            board_id = room_state['players'][self.pid]
            state = room_state['boards'][board_id]
            
            if letter not in state['guessed_letters']:
                state['guessed_letters'].append(letter)
                if letter in room_state['target_set']:
                    state['progress'] += 1
                    if state['progress'] >= len(room_state['target_set']):
                        room_state['winner'] = board_id
                        
                        # Calculate and save score under real username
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
                        
                        score = 1000 - (state['mistakes'] * 200)
                        
                        from . import mongo
                        await sync_to_async(mongo.add_score)(winner_name, score, room_state['mode'])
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
        is_game_over = state.get('winner') is not None or mistakes >= 3
        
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
        for char in state['movie']['title']:
            if char == ' ':
                word_board.append({'type': 'space'})
                if current_word:
                    title_words.append(current_word)
                    current_word = []
            else:
                is_letter = char.isalpha()
                is_revealed = (not is_letter) or (char.upper() in guessed)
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
                if letter in guessed:
                    disabled = True
                    if letter in state['target_set']:
                        kb_class += " correct"
                    else:
                        kb_class += " incorrect"
                kb_row.append({'letter': letter, 'class': kb_class, 'disabled': disabled})
            keyboard_rows.append(kb_row)
            
        blur_amount = 0 if (is_game_over or mistakes >= 3) else max(0, 24 - (mistakes * 8))
        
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
        elif mistakes >= 3:
            winner_title = "Game Over"
            winner_color = "var(--incorrect)"
            
        local_name = state['player_info'].get(self.pid, {}).get('name', '')
        local_ready = state['player_info'].get(self.pid, {}).get('is_ready', False)
        
        context = {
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
            'tier2_unlocked': mistakes >= 1,
            'tier3_unlocked': mistakes >= 2,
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
