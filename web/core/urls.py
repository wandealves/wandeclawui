from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from . import views

# Rotas principais do projeto: cada app tem o próprio urls.py, incluído aqui (como em bdpratico/urls.py).
urlpatterns = [
    path('admin/', admin.site.urls),
    path('entrar/', auth_views.LoginView.as_view(redirect_authenticated_user=True), name='login'),
    path('sair/', auth_views.LogoutView.as_view(), name='logout'),
    path('', include('accounts.urls')),
    path('painel/', include('dashboard.urls')),
    path('skills/', include('skills.urls')),
    path('status/', views.status, name='status'),
    path('configuracoes/', include('settings_store.urls')),
    path('linkedin/', include('linkedin.urls')),
    path('', include('conversations.urls')),
]
