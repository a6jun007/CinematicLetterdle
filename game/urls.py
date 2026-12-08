from django.urls import path, re_path
from . import views

urlpatterns = [
    path('', views.lobby, name='lobby'),
    re_path(r'^room/(?P<room_code>[A-Za-z0-9]{4,12})/$', views.room, name='room'),
    re_path(r'^poster/(?P<token>[A-Za-z0-9_\-:=.]{10,400})/$', views.poster, name='poster'),
    path('leaderboard/', views.leaderboard, name='leaderboard'),
    path('login/', views.login_view, name='login'),
    path('signup/', views.signup_view, name='signup'),
    path('logout/', views.logout_view, name='logout'),
]
