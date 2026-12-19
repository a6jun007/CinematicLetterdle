from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import LoginForm, RegisterForm

MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300  # 5 minutes


def _get_client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _safe_next_url(request, fallback="/"):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


def login_view(request):
    if request.user.is_authenticated:
        return redirect("/")

    form = LoginForm(request.POST or None)
    next_url = request.GET.get("next", "")

    if request.method == "POST":
        ip = _get_client_ip(request)
        rate_key = f"login_attempts:{ip}"
        attempts = cache.get(rate_key, 0)

        if attempts >= MAX_LOGIN_ATTEMPTS:
            form.add_error(None, "Too many failed login attempts. Please try again in 5 minutes.")
        elif form.is_valid():
            identifier = form.cleaned_data["identifier"]
            password = form.cleaned_data["password"]
            remember_me = form.cleaned_data["remember_me"]

            user = authenticate(request, username=identifier, password=password)
            if user is not None:
                cache.delete(rate_key)
                login(request, user)
                request.session.set_expiry(1209600 if remember_me else 0)  # 14 days vs browser close
                return redirect(_safe_next_url(request))

            cache.set(rate_key, attempts + 1, LOCKOUT_SECONDS)
            form.add_error(None, "Invalid username/email or password.")

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


def register_view(request):
    if request.user.is_authenticated:
        return redirect("/")

    form = RegisterForm(request.POST or None)
    next_url = request.GET.get("next", "")

    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
        messages.success(request, f"Welcome to Cinematic Letterdle, {user.username}!")
        return redirect(_safe_next_url(request))

    return render(request, "accounts/register.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("/")


@login_required
def profile_view(request):
    return render(request, "accounts/profile.html")