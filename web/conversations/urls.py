from django.urls import path

from . import views

app_name = 'chat'

urlpatterns = [
    path('', views.home, name='home'),
    path('enviar/', views.send, name='send_new'),
    path('c/<str:conversation_id>/', views.detail, name='detail'),
    path('c/<str:conversation_id>/enviar/', views.send, name='send'),
    path('c/<str:conversation_id>/responder/', views.respond, name='respond'),
    path('c/<str:conversation_id>/excluir/', views.delete, name='delete'),
    path('c/<str:conversation_id>/audio/<int:message_id>/', views.reply_audio, name='audio'),
    path('c/<str:conversation_id>/arquivo/<int:message_id>/<int:index>/', views.download_file, name='file'),
]
