from django.contrib.auth import login
from django.shortcuts import redirect, render

from .forms import RegistroForm


def registrar(request):
    """Cria uma conta nova no banco SQLite e já entra com ela."""
    if request.user.is_authenticated:
        return redirect('chat:home')

    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            usuario = form.save()  # grava o usuário (com a senha em hash) na tabela auth_user
            login(request, usuario)
            return redirect('chat:home')
    else:
        form = RegistroForm()

    return render(request, 'registration/registrar.html', {'form': form})
