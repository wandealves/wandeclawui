from datetime import timedelta

import plotly.graph_objs as go
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone
from plotly.offline import plot

from conversations.models import Conversation, Message
from skills.models import Skill

DIAS = 30


def _figura_html(figura, incluir_plotlyjs=False):
    """Converte a figura do Plotly em um <div> para o template, como na pagina12 da aula."""
    figura.update_layout(
        template='plotly_white', title_x=0.5, height=340, margin={'l': 40, 'r': 20, 't': 50, 'b': 40},
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
    )
    return plot(figura, output_type='div', include_plotlyjs='cdn' if incluir_plotlyjs else False,
                config={'displayModeBar': False, 'responsive': True})


@login_required
def painel(request):
    # Administradores veem tudo; os demais usuários, só as próprias conversas.
    conversas = Conversation.objects.all()
    if not request.user.is_staff:
        conversas = conversas.filter(owner=request.user)
    mensagens = Message.objects.filter(conversation__in=conversas)

    # Mensagens por dia nos últimos 30 dias (GROUP BY dia com values + annotate).
    hoje = timezone.localdate()
    inicio = hoje - timedelta(days=DIAS - 1)
    por_dia = (mensagens.filter(created_at__date__gte=inicio)
               .annotate(dia=TruncDate('created_at')).values('dia')
               .annotate(total=Count('id')).order_by('dia'))
    totais = {linha['dia']: linha['total'] for linha in por_dia}
    eixo_x = [inicio + timedelta(days=i) for i in range(DIAS)]
    eixo_y = [totais.get(dia, 0) for dia in eixo_x]

    figura_dias = go.Figure()
    figura_dias.add_trace(go.Scatter(x=eixo_x, y=eixo_y, mode='lines+markers', line_color='rgb(13, 110, 253)',
                                     name='Mensagens'))
    figura_dias.update_layout(title='Mensagens por dia (últimos 30 dias)', xaxis_title='Dia', yaxis_title='Mensagens')

    # Respostas por skill: a skill usada fica em metadata['skill'] das mensagens do assistente.
    por_skill = (mensagens.filter(role=Message.Role.ASSISTANT, metadata__skill__isnull=False)
                 .values('metadata__skill').annotate(total=Count('id')).order_by('-total')[:10])
    figura_skills = go.Figure(go.Bar(
        x=[linha['total'] for linha in por_skill], y=[linha['metadata__skill'] for linha in por_skill],
        orientation='h', marker_color='rgb(25, 135, 84)'))
    figura_skills.update_layout(title='Respostas por skill', xaxis_title='Respostas', yaxis={'autorange': 'reversed'})

    # Conversas por canal (web × Telegram).
    por_canal = conversas.values('channel').annotate(total=Count('id')).order_by('channel')
    rotulos = dict(Conversation.Channel.choices)
    figura_canais = go.Figure(go.Pie(labels=[rotulos.get(linha['channel'], linha['channel']) for linha in por_canal],
                                     values=[linha['total'] for linha in por_canal], hole=.45))
    figura_canais.update_layout(title='Conversas por canal')

    dicionario = {
        'total_conversas': conversas.count(),
        'total_mensagens': mensagens.exclude(role=Message.Role.TOOL).count(),
        'total_skills_ativas': Skill.objects.filter(is_active=True).count(),
        'total_skills_usadas': len(por_skill),
        'grafico_dias': _figura_html(figura_dias, incluir_plotlyjs=True),
        'grafico_skills': _figura_html(figura_skills) if por_skill else None,
        'grafico_canais': _figura_html(figura_canais) if por_canal else None,
        'todos': request.user.is_staff,
    }
    return render(request, 'dashboard/painel.html', dicionario)
