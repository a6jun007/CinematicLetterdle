import json
import re
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.views.decorators.http import require_POST
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from . import mongo

def lobby(request):
    return render(request, 'game/index.html')

def room(request, room_code):
    return render(request, 'game/room.html', {'room_code': room_code})

def leaderboard(request):
    top_scores = mongo.get_top_scores(10)
    for entry in top_scores:
        name = entry.get('username') or entry.get('name') or 'Player'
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
    data = parse_request_data(request)
    identifier = data.get('identifier', '').strip()
    password = data.get('password', '')

    if not identifier or not password:
        return JsonResponse({'success': False, 'error': 'Please enter both username/email and password.'}, status=400)

    # Support login with either username or email (case-insensitive)
    user = User.objects.filter(username__iexact=identifier).first()
    if not user:
        user = User.objects.filter(email__iexact=identifier).first()

    if not user:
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
        return JsonResponse({'success': False, 'error': 'Invalid username/email or password.'}, status=400)

@require_POST
def signup_view(request):
    data = parse_request_data(request)
    username = data.get('username', '').strip()
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not username:
        return JsonResponse({'success': False, 'error': 'Username is required.'}, status=400)

    if len(username) < 3:
        return JsonResponse({'success': False, 'error': 'Username must be at least 3 characters long.'}, status=400)

    if len(username) > 30:
        return JsonResponse({'success': False, 'error': 'Username cannot exceed 30 characters.'}, status=400)

    if not re.match(r'^[a-zA-Z0-9_.-]+$', username):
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
    except Exception as e:
        return JsonResponse({'success': False, 'error': f'Failed to create account: {str(e)}'}, status=500)

def logout_view(request):
    logout(request)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'success': True})
    return redirect('lobby')