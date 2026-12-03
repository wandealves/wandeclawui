from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from . import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('entrar/', auth_views.LoginView.as_view(), name='login'),
    path('sair/', auth_views.LogoutView.as_view(), name='logout'),
    path('status/', views.status, name='status'),
    path('configuracoes/', include('settings_store.urls')),
    path('linkedin/', include('linkedin.urls')),
    path('', include('conversations.urls')),
]
