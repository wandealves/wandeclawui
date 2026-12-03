from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db.models import Q
from django.urls import reverse_lazy
from django.views.generic import ListView
from django.views.generic.edit import CreateView, DeleteView, UpdateView
from django_tables2 import SingleTableMixin

from .forms import SkillForm
from .models import Skill
from .tables import SkillTable

# CRUD com Class-Based Views, como o pessoa_list / pessoa_create / pessoa_update / pessoa_delete da aula.
# PermissionRequiredMixin faz a checagem `request.user.has_perm(...)`: sem a permissão, a resposta é 403.


class SkillListView(PermissionRequiredMixin, SingleTableMixin, ListView):
    permission_required = 'skills.view_skill'
    model = Skill
    table_class = SkillTable
    table_pagination = {'per_page': 10}
    template_name = 'skills/skill_list.html'

    def get_queryset(self):
        queryset = Skill.objects.all()
        busca = self.request.GET.get('q', '').strip()
        if busca:
            # OR no QuerySet com Q(), como no slide de ORM.
            queryset = queryset.filter(Q(name__icontains=busca) | Q(description__icontains=busca))
        situacao = self.request.GET.get('situacao')
        if situacao in ('ativas', 'inativas'):
            queryset = queryset.filter(is_active=(situacao == 'ativas'))
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['busca'] = self.request.GET.get('q', '')
        context['situacao'] = self.request.GET.get('situacao', '')
        context['total_ativas'] = Skill.objects.filter(is_active=True).count()
        return context


class SkillCreateView(PermissionRequiredMixin, CreateView):
    permission_required = 'skills.add_skill'
    model = Skill
    form_class = SkillForm
    success_url = reverse_lazy('skills:list')

    def form_valid(self, form):
        messages.success(self.request, f'Skill "{form.instance.name}" criada.')
        return super().form_valid(form)


class SkillUpdateView(PermissionRequiredMixin, UpdateView):
    permission_required = 'skills.change_skill'
    model = Skill
    form_class = SkillForm
    success_url = reverse_lazy('skills:list')

    def form_valid(self, form):
        messages.success(self.request, f'Skill "{form.instance.name}" atualizada.')
        return super().form_valid(form)


class SkillDeleteView(PermissionRequiredMixin, DeleteView):
    permission_required = 'skills.delete_skill'
    model = Skill
    template_name_suffix = '_delete'
    success_url = reverse_lazy('skills:list')

    def form_valid(self, form):
        messages.success(self.request, f'Skill "{self.object.name}" excluída.')
        return super().form_valid(form)
