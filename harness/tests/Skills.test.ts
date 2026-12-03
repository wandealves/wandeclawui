import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { SkillLoader } from '../src/skills/SkillLoader.js';
import { SkillRouter } from '../src/skills/SkillRouter.js';

function makeSkillsDir(files: Record<string, string | null>): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'skills-'));
  for (const [folder, content] of Object.entries(files)) {
    fs.mkdirSync(path.join(dir, folder));
    if (content !== null) fs.writeFileSync(path.join(dir, folder, 'SKILL.md'), content);
  }
  return dir;
}

test('carrega skills válidas e ignora pastas sem SKILL.md ou com frontmatter inválido', () => {
  const dir = makeSkillsDir({
    boa: '---\nname: boa\ndescription: Uma skill boa\n---\n# Corpo',
    ghost: null,
    sem_frontmatter: '# Só um header\nname: x',
    sem_descricao: '---\nname: incompleta\n---\ncorpo',
  });

  const skills = new SkillLoader(dir).loadAll();
  assert.deepEqual(skills.map((skill) => skill.name), ['boa']);
});

test('skill duplicada: a última lida substitui a anterior', () => {
  const dir = makeSkillsDir({
    a: '---\nname: dup\ndescription: primeira\n---\n',
    b: '---\nname: dup\ndescription: segunda\n---\n',
  });

  const skills = new SkillLoader(dir).loadAll();
  assert.equal(skills.length, 1);
  assert.equal(skills[0].description, 'segunda');
});

test('diretório inexistente retorna lista vazia', () => {
  assert.deepEqual(new SkillLoader('/caminho/que/nao/existe').loadAll(), []);
});

test('router: parse de decisão com fallback para null', () => {
  const skills = [{ name: 'prd-manager', description: 'x', filePath: '' }];
  assert.equal(SkillRouter.parseDecision('{"skillName": "prd-manager"}', skills), 'prd-manager');
  assert.equal(SkillRouter.parseDecision('```json\n{"skillName":"prd-manager"}\n```', skills), 'prd-manager');
  assert.equal(SkillRouter.parseDecision('{"skillName": null}', skills), null);
  assert.equal(SkillRouter.parseDecision('{"skillName": "inventada"}', skills), null);
  assert.equal(SkillRouter.parseDecision('não é json', skills), null);
  assert.equal(SkillRouter.parseDecision(null, skills), null);
});

test('router: primeira mensagem vai sem contexto; continuação leva a skill e a resposta anterior', async () => {
  const calls: Array<Array<{ role: string; content: string | null }>> = [];
  const provider = {
    name: 'fixo',
    async chat(messages: Array<{ role: string; content: string | null }>) {
      calls.push(messages);
      return { content: '{"skillName": "post-linkedin"}' };
    },
  };
  const skills = [{ name: 'post-linkedin', description: 'Posts', content: '' }];
  const router = new SkillRouter(provider as never);

  await router.route('faça um post sobre LLM', skills);
  assert.equal(calls[0][1].content, 'faça um post sobre LLM');

  const chosen = await router.route('mitos e expectativas sobre LLMs', skills, {
    previousSkill: 'post-linkedin',
    lastReply: 'Preciso de um detalhe: qual é o ângulo?',
  });
  assert.equal(chosen, 'post-linkedin');
  assert.match(calls[1][0].content ?? '', /mantenha a skill da resposta anterior/);
  assert.match(calls[1][1].content ?? '', /Skill usada na resposta anterior: post-linkedin/);
  assert.match(calls[1][1].content ?? '', /qual é o ângulo\?/);
  assert.match(calls[1][1].content ?? '', /Mensagem atual do usuário:\nmitos e expectativas sobre LLMs$/);
});

test('router: trecho da resposta anterior é limitado', () => {
  const content = SkillRouter.buildUserContent('publique', { lastReply: 'x'.repeat(5000) });
  assert.match(content, /Skill usada na resposta anterior: nenhuma/);
  assert.ok(content.length < 800);
});
