from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class RegistroTests(TestCase):
    url = reverse('registrar')

    def dados(self, **extra):
        return {'username': 'maria', 'email': 'maria@example.com',
                'password1': 'Senha-Forte-2026', 'password2': 'Senha-Forte-2026', **extra}

    def test_pagina_de_cadastro_abre(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Criar conta')

    def test_cadastro_grava_usuario_e_ja_entra(self):
        response = self.client.post(self.url, self.dados())
        self.assertRedirects(response, reverse('chat:home'))
        usuario = User.objects.get(username='maria')
        self.assertEqual(usuario.email, 'maria@example.com')
        self.assertTrue(usuario.check_password('Senha-Forte-2026'))
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.assertEqual(int(self.client.session['_auth_user_id']), usuario.pk)

    def test_usuario_repetido_e_recusado(self):
        User.objects.create_user('maria', password='x')
        response = self.client.post(self.url, self.dados(email='outra@example.com'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_email_repetido_e_recusado(self):
        User.objects.create_user('joao', email='Maria@Example.com', password='x')
        response = self.client.post(self.url, self.dados())
        self.assertContains(response, 'Já existe uma conta com este e-mail.')
        self.assertFalse(User.objects.filter(username='maria').exists())

    def test_senha_fraca_ou_diferente_e_recusada(self):
        self.client.post(self.url, self.dados(password1='123', password2='123'))
        self.client.post(self.url, self.dados(password2='Outra-Senha-2026'))
        self.assertFalse(User.objects.filter(username='maria').exists())

    def test_usuario_logado_vai_para_o_chat(self):
        self.client.force_login(User.objects.create_user('ana', password='x'))
        self.assertRedirects(self.client.get(self.url), reverse('chat:home'))

    def test_login_tem_link_para_cadastro(self):
        response = self.client.get(reverse('login'))
        self.assertContains(response, f'href="{self.url}"')

    def test_conta_nova_entra_pelo_login(self):
        self.client.post(self.url, self.dados())
        self.client.post(reverse('logout'))
        response = self.client.post(reverse('login'), {'username': 'maria', 'password': 'Senha-Forte-2026'})
        self.assertRedirects(response, reverse('chat:home'))
