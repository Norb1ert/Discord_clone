from django.contrib.auth import views as auth_views
from django.urls import path

from . import views


urlpatterns = [
    path('', views.app_view, name='app'),
    path('login/', auth_views.LoginView.as_view(template_name='chat/login.html'), name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('signup/', views.signup_view, name='signup'),
    path('profile/', views.profile_view, name='profile'),
    path('api/bootstrap/', views.bootstrap, name='bootstrap'),
    path('api/search/', views.search, name='search'),
    path('api/channels/<int:channel_id>/messages/', views.messages, name='messages'),
    path('api/channels/<int:channel_id>/messages/send/', views.send_message, name='send_message'),
    path('api/channels/<int:channel_id>/stream/', views.stream_messages, name='stream_messages'),
    path('api/channels/<int:channel_id>/join/', views.join_channel, name='join_channel'),
    path('api/channels/<int:channel_id>/voice/join/', views.join_voice_channel, name='join_voice_channel'),
    path('api/channels/<int:channel_id>/voice/leave/', views.leave_voice_channel, name='leave_voice_channel'),
    path('api/channels/<int:channel_id>/voice/state/', views.voice_state, name='voice_state'),
    path('api/channels/<int:channel_id>/voice/signal/', views.voice_signal, name='voice_signal'),
    path('api/dm/start/<int:user_id>/', views.start_dm, name='start_dm'),
    path('api/dm/<int:thread_id>/messages/', views.dm_messages, name='dm_messages'),
    path('api/dm/<int:thread_id>/messages/send/', views.send_dm, name='send_dm'),
    path('api/dm/<int:thread_id>/stream/', views.stream_dm, name='stream_dm'),
    path('api/communities/<int:community_id>/channels/create/', views.create_channel, name='create_channel'),
    path('api/communities/<int:community_id>/roles/create/', views.create_role, name='create_role'),
    path('api/communities/<int:community_id>/roles/assign/', views.assign_role, name='assign_role'),
    path('api/communities/<int:community_id>/users/block/', views.block_user, name='block_user'),
    path('api/communities/<int:community_id>/users/report/', views.report_user, name='report_user'),
    path('api/messages/<int:message_id>/delete/', views.delete_message, name='delete_message'),
    path('api/messages/<int:message_id>/react/', views.react_message, name='react_message'),
]
