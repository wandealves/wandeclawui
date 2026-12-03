from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from conversations.models import Conversation, Message


class PainelTests(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user('ana', password='x')
        self.beto = User.objects.create_user('beto', password='x')
        for dono, skill in ((self.ana, 'tradutor'), (self.ana, 'tradutor'), (self.beto, 'revisor')):
            conversa = Conversation.objects.create(user_id=f'web:{dono.pk}', owner=dono, channel='web', provider='gemini')
            Message.objects.create(conversation=conversa, role='user', content='oi')
            Message.objects.create(conversation=conversa, role='assistant', content='olá', metadata={'skill': skill})

    def test_exige_login(self):
        self.assertEqual(self.client.get(reverse('dashboard:painel')).status_code, 302)

    def test_usuario_ve_so_os_proprios_dados_com_graficos(self):
        self.client.force_login(self.ana)
        response = self.client.get(reverse('dashboard:painel'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_conversas'], 2)
        self.assertEqual(response.context['total_mensagens'], 4)
        self.assertEqual(response.context['total_skills_usadas'], 1)
        self.assertContains(response, 'plotly-graph-div')
        self.assertContains(response, 'tradutor')
        self.assertNotContains(response, 'revisor')

    def test_admin_ve_todos(self):
        self.beto.is_staff = True
        self.beto.save()
        self.client.force_login(self.beto)
        response = self.client.get(reverse('dashboard:painel'))
        self.assertEqual(response.context['total_conversas'], 3)
        self.assertEqual(response.context['total_skills_usadas'], 2)

    def test_sem_dados_mostra_aviso(self):
        self.client.force_login(User.objects.create_user('nova', password='x'))
        response = self.client.get(reverse('dashboard:painel'))
        self.assertContains(response, 'Nenhuma conversa ainda.')
