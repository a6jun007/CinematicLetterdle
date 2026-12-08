"""
ASGI config for cinematic_letterdle project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from channels.security.websocket import AllowedHostsOriginValidator

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'cinematic_letterdle.settings')

django_asgi_app = get_asgi_application()

import game.routing

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # Rejects WebSocket connections from origins not in ALLOWED_HOSTS
    # (prevents cross-site WebSocket hijacking).
    "websocket": AllowedHostsOriginValidator(
        AuthMiddlewareStack(
            URLRouter(
                game.routing.websocket_urlpatterns
            )
        )
    ),
})
