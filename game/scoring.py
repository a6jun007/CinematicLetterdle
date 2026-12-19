import math

MISTAKE_COST = 200
HINT_COST = 100

DIFFICULTY_MULTIPLIERS = {
    'easy': 1.00,
    'medium': 1.25,
    'hard': 1.60,
}


def get_speed_bonus(elapsed_seconds, max_bonus=300, grace_sec=10.0, cutoff_sec=120.0):
    """Smooth per-second decay so ties are rare and every second matters."""
    elapsed = max(0.0, float(elapsed_seconds))
    if elapsed <= grace_sec:
        return max_bonus
    if elapsed >= cutoff_sec:
        return 0
    ratio = 1.0 - ((elapsed - grace_sec) / (cutoff_sec - grace_sec))
    return round(max_bonus * ratio)


def get_complexity_bonus(room_state):
    """Rewards titles with more unrevealed unique letters the player had to deduce."""
    target_count = len(room_state.get('target_set', []))
    starter_count = len(room_state.get('starter_letters', []))
    letters_to_find = max(0, target_count - starter_count)
    return min(180, letters_to_find * 12)


def get_combo_bonus(max_hit_streak):
    """Rewards 3+ consecutive right letters without a wrong guess."""
    if max_hit_streak < 3:
        return 0
    return min(150, (max_hit_streak - 2) * 20)


def get_obscurity_multiplier(movie):
    """
    Scales from 1.00x (blockbusters) up to 1.25x (obscure films) using TMDB vote_count.
    If vote_count isn't in movie_data, falls back to a modest classic-era bonus.
    """
    vote_count = movie.get('vote_count')
    if isinstance(vote_count, (int, float)) and vote_count > 0:
        log_votes = math.log10(max(vote_count, 50))
        # log10(100)=2.0 (deep cut) -> 1.25x, log10(25000)~=4.4 (blockbuster) -> 1.00x
        normalized = min(1.0, max(0.0, (4.4 - log_votes) / 2.4))
        return round(1.00 + (0.25 * normalized), 2)

    try:
        year = int(str(movie.get('year', ''))[:4])
        if year < 1980:
            return 1.15
        if year < 1995:
            return 1.08
    except (TypeError, ValueError):
        pass
    return 1.00


def get_mode_bonus(room_state, board_id, board):
    """Differentiates Versus lead margins and Co-op clean team solves."""
    mode = room_state.get('mode', 'single')
    if mode == 'versus':
        opponent_progress = [
            b['progress']
            for b_id, b in room_state.get('boards', {}).items()
            if b_id != board_id
        ]
        if opponent_progress:
            margin = max(0, board['progress'] - max(opponent_progress))
            return 120 + min(150, margin * 25)
        return 120

    if mode == 'coop' and board['mistakes'] <= 1:
        return 100

    return 0


def get_cinema_rank(score, mistakes, hints_used):
    if mistakes == 0 and hints_used == 0 and score >= 1900:
        return 'Oscar Winner'
    if score >= 1650:
        return 'Box Office Smash'
    if score >= 1300:
        return "Critics' Pick"
    if score >= 950:
        return 'Cult Classic'
    return 'Saved in the Edit'


def calculate_dynamic_score(room_state, board_id, board, elapsed_seconds):
    settings = room_state.get('settings', {})
    difficulty = settings.get('difficulty', 'medium')
    movie = room_state.get('movie', {})

    base = max(0, 1000 - board['mistakes'] * MISTAKE_COST - board['hints_used'] * HINT_COST)
    flawless_bonus = (
        125
        if (board['mistakes'] == 0 and board['hints_used'] == 0 and not board.get('free_miss_used'))
        else 0
    )
    speed_bonus = get_speed_bonus(elapsed_seconds)
    complexity_bonus = get_complexity_bonus(room_state)
    combo_bonus = get_combo_bonus(board.get('max_hit_streak', 0))

    diff_mult = DIFFICULTY_MULTIPLIERS.get(difficulty, 1.25)
    obscurity_mult = get_obscurity_multiplier(movie)

    # Slight dampening if Free Mode uses narrow year/genre filters
    has_custom_filters = bool(settings.get('year_from') or settings.get('year_to') or settings.get('genre'))
    filter_mult = 0.90 if has_custom_filters else 1.00

    mode_bonus = get_mode_bonus(room_state, board_id, board)

    subtotal = base + flawless_bonus + speed_bonus + complexity_bonus + combo_bonus
    total = round(subtotal * diff_mult * obscurity_mult * filter_mult) + mode_bonus

    return {
        'total': total,
        'rank': get_cinema_rank(total, board['mistakes'], board['hints_used']),
        'elapsed_seconds': round(elapsed_seconds, 1),
        'breakdown': {
            'base': base,
            'flawless_bonus': flawless_bonus,
            'speed_bonus': speed_bonus,
            'complexity_bonus': complexity_bonus,
            'combo_bonus': combo_bonus,
            'max_hit_streak': board.get('max_hit_streak', 0),
            'difficulty_mult': diff_mult,
            'obscurity_mult': obscurity_mult,
            'filter_mult': filter_mult,
            'mode_bonus': mode_bonus,
        },
    }