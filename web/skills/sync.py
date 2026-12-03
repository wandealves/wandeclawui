"""Sincronização entre o model `Skill` e os arquivos `.agents/skills/<pasta>/SKILL.md`."""

from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction

from agent.skills import FileSkillSource, parse_skill, render_skill

from .models import Skill


@dataclass
class SyncResult:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)


@transaction.atomic
def import_skills(skills_dir: str | Path) -> SyncResult:
    """Arquivos → banco. Cria ou atualiza pelo nome; não mexe em `is_active` nem apaga skills."""
    result = SyncResult()
    for item in FileSkillSource(skills_dir).load_files():
        values = {'description': item.skill.description, 'content': item.skill.content, 'folder': item.folder}
        skill = Skill.objects.filter(name=item.skill.name).first()
        if skill is None:
            Skill.objects.create(name=item.skill.name, **values)
            result.created.append(item.skill.name)
        elif any(getattr(skill, key) != value for key, value in values.items()):
            for key, value in values.items():
                setattr(skill, key, value)
            skill.save()
            result.updated.append(skill.name)
        else:
            result.unchanged.append(skill.name)
    return result


def export_skills(skills_dir: str | Path, queryset=None) -> SyncResult:
    """Banco → arquivos. Só reescreve o `SKILL.md` quando nome, descrição ou instruções mudam."""
    result = SyncResult()
    for skill in queryset if queryset is not None else Skill.objects.all():
        path = Path(skills_dir) / (skill.folder or skill.name) / 'SKILL.md'
        metadata = skill.to_metadata()
        # Compara o conteúdo já interpretado: diferenças só de formatação não reescrevem o arquivo.
        if path.is_file() and parse_skill(path.read_text(encoding='utf-8')) == metadata:
            result.unchanged.append(skill.name)
            continue
        (result.updated if path.exists() else result.created).append(skill.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_skill(metadata), encoding='utf-8')
    return result
