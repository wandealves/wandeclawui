from django.urls import path

from . import views

app_name = 'skills'

urlpatterns = [
    path('', views.SkillListView.as_view(), name='list'),
    path('nova/', views.SkillCreateView.as_view(), name='create'),
    path('<int:pk>/editar/', views.SkillUpdateView.as_view(), name='update'),
    path('<int:pk>/excluir/', views.SkillDeleteView.as_view(), name='delete'),
]
