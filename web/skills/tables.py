import django_tables2 as tables
from django.template.defaultfilters import truncatechars
from django_tables2.utils import A

from .models import Skill


class SkillTable(tables.Table):
    """Tabela de skills (django-tables2), no mesmo formato da `pessoa_table` vista em aula."""

    name = tables.LinkColumn('skills:update', args=[A('pk')], verbose_name='Nome')
    description = tables.Column(verbose_name='Descrição')
    is_active = tables.BooleanColumn(verbose_name='Ativa')
    updated_at = tables.DateTimeColumn(format='d/m/Y H:i', verbose_name='Atualizada em')
    editar = tables.LinkColumn('skills:update', args=[A('pk')], text='Editar', orderable=False,
                               empty_values=(), verbose_name='', attrs={'a': {'class': 'btn btn-sm btn-outline-primary'}})
    excluir = tables.LinkColumn('skills:delete', args=[A('pk')], text='Excluir', orderable=False,
                                empty_values=(), verbose_name='', attrs={'a': {'class': 'btn btn-sm btn-outline-danger'}})

    class Meta:
        model = Skill
        fields = ('name', 'description', 'is_active', 'updated_at')
        attrs = {'class': 'table table-striped table-hover align-middle'}
        order_by = 'name'

    def render_description(self, value):
        return truncatechars(value, 110)
