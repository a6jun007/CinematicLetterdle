from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'^ws/game/(?P<room_code>[A-Za-z0-9]{4,12})/$', consumers.GameConsumer.as_asgi()),
]
