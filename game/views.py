import json
import re
from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponse, Http404
from django.core import signing
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.views.decorators.http import require_POST
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from . import mongo
from . import security
from . import posters

def lobby(request):
    return render(request, 'game/index.html')

def room(request, room_code):
    return render(request, 'game/room.html', {'room_code': room_code.upper()})

def leaderboard(request):
    top_scores = mongo.get_top_scores(10)
    for entry in top_scores:
        name = entry.get('username') or entry.get('name') or 'Player'
        name = name if isinstance(name, str) else 'Player'
        entry['username'] = name
        entry['is_current_user'] = request.user.is_authenticated and (name.lower() == request.user.username.lower())
    return render(request, 'game/leaderboard.html', {'scores': top_scores})

def parse_request_data(request):
    if request.content_type == 'application/json':
        try:
            return json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST

@require_POST
def login_view(request):
    ip = security.http_client_ip(request)
    if not security.LOGIN_BY_IP.allow(ip):
        return JsonResponse({'success': False, 'error': 'Too many login attempts. Please wait a few minutes and try again.'}, status=429)

    data = parse_request_data(request)
    identifier = data.get('identifier', '') if isinstance(data, dict) or hasattr(data, 'get') else ''
    password = data.get('password', '') if hasattr(data, 'get') else ''
    # Strictly typed: a JSON object/array here must never reach a query.
    if not isinstance(identifier, str) or not isinstance(password, str) or len(identifier) > 254 or len(password) > 256:
        return JsonResponse({'success': False, 'error': 'Invalid username/email or password.'}, status=400)
    identifier = identifier.strip()

    fail_key = identifier.lower()
    if security.LOGIN_FAILS_BY_ID.blocked(fail_key):
        return JsonResponse({'success': False, 'error': 'Too many failed attempts for this account. Please wait a few minutes.'}, status=429)

    if not identifier or not password:
        return JsonResponse({'success': False, 'error': 'Please enter both username/email and password.'}, status=400)

    # Support login with either username or email (case-insensitive)
    user = User.objects.filter(username__iexact=identifier).first()
    if not user:
        user = User.objects.filter(email__iexact=identifier).first()

    if not user:
        security.LOGIN_FAILS_BY_ID.record(fail_key)
        return JsonResponse({'success': False, 'error': 'Invalid username/email or password.'}, status=400)

    auth_user = authenticate(request, username=user.username, password=password)
    if auth_user is not None:
        login(request, auth_user)
        return JsonResponse({
            'success': True,
            'username': auth_user.username,
            'email': auth_user.email
        })
    else:
        security.LOGIN_FAILS_BY_ID.record(fail_key)
        return JsonResponse({'success': False, 'error': 'Invalid username/email or password.'}, status=400)

@require_POST
def signup_view(request):
    if not security.SIGNUP_BY_IP.allow(security.http_client_ip(request)):
        return JsonResponse({'success': False, 'error': 'Too many sign-ups from your network. Please try again later.'}, status=429)

    data = parse_request_data(request)
    username = data.get('username', '') if hasattr(data, 'get') else ''
    email = data.get('email', '') if hasattr(data, 'get') else ''
    password = data.get('password', '') if hasattr(data, 'get') else ''
    if not all(isinstance(v, str) for v in (username, email, password)) or len(email) > 254 or len(password) > 256:
        return JsonResponse({'success': False, 'error': 'Invalid sign-up details.'}, status=400)
    username = username.strip()
    email = email.strip().lower()

    if not username:
        return JsonResponse({'success': False, 'error': 'Username is required.'}, status=400)

    if len(username) < 3:
        return JsonResponse({'success': False, 'error': 'Username must be at least 3 characters long.'}, status=400)

    if len(username) > 30:
        return JsonResponse({'success': False, 'error': 'Username cannot exceed 30 characters.'}, status=400)

    if not security.USERNAME_RE.fullmatch(username):
        return JsonResponse({'success': False, 'error': 'Username can only contain letters, numbers, dots, hyphens, and underscores.'}, status=400)

    if not email:
        return JsonResponse({'success': False, 'error': 'Email is required.'}, status=400)

    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({'success': False, 'error': 'Please enter a valid email address.'}, status=400)

    if not password:
        return JsonResponse({'success': False, 'error': 'Password is required.'}, status=400)

    if len(password) < 6:
        return JsonResponse({'success': False, 'error': 'Password must be at least 6 characters long.'}, status=400)

    if User.objects.filter(username__iexact=username).exists():
        return JsonResponse({'success': False, 'error': 'Username is already taken.'}, status=400)

    if User.objects.filter(email__iexact=email).exists():
        return JsonResponse({'success': False, 'error': 'Email is already registered.'}, status=400)

    try:
        user = User.objects.create_user(username=username, email=email, password=password)
        login(request, user)
        return JsonResponse({
            'success': True,
            'username': user.username,
            'email': user.email
        })
    except Exception:
        return JsonResponse({'success': False, 'error': 'Failed to create account. Please try again.'}, status=500)

@require_POST
def logout_view(request):
    logout(request)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'success': True})
    return redirect('lobby')


def poster(request, token):
    """Serve the room's poster, blurred on the server by the level signed into the token."""
    if not security.POSTER_BY_IP.allow(security.http_client_ip(request)):
        return HttpResponse(status=429)
    try:
        payload = signing.Signer(salt='poster').unsign_object(token)
        room_code, blur = payload['r'], int(payload['b'])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise Http404
    if not security.ROOM_CODE_RE.fullmatch(str(room_code)):
        raise Http404

    from .consumers import ROOMS   # imported here to avoid a circular import at startup
    room = ROOMS.get(room_code)
    url = room['movie'].get('poster') if room else ''
    if not url:
        raise Http404
    try:
        data = posters.render_poster(url, blur)
    except Exception:
        raise Http404
    response = HttpResponse(data, content_type='image/jpeg')
    response['Cache-Control'] = 'private, max-age=300'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
