from django.urls import path

from . import views

app_name = 'settings'

urlpatterns = [
    path('', views.settings_page, name='page'),
    path('testar/', views.test_provider, name='test'),
    path('redefinir/<str:key>/', views.reset_field, name='reset'),
    path('<slug:slug>/', views.save_group, name='save'),
]
