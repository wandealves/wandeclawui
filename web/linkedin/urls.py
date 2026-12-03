from django.urls import path

from . import views

app_name = 'linkedin'

urlpatterns = [
    path('', views.draft_list, name='list'),
    path('<int:draft_id>/', views.card, name='card'),
    path('<int:draft_id>/publicar/', views.publish, name='publish'),
    path('<int:draft_id>/cancelar/', views.cancel, name='cancel'),
    path('<int:draft_id>/liberar/', views.release, name='release'),
    path('<int:draft_id>/editar/', views.edit, name='edit'),
]
