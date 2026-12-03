import { ILlmProvider } from '../llm/types.js';
import { Logger } from '../utils/Logger.js';
import { SkillMetadata } from './SkillLoader.js';

const logger = new Logger('SkillRouter');
const REPLY_EXCERPT_CHARS = 600;

/** Contexto da conversa para o roteador: a resposta anterior do assistente e a skill usada nela. */
export interface RouteContext {
  previousSkill?: string | null;
  lastReply?: string | null;
}

/**
 * "Passo zero": uma chamada barata ao LLM, só com nome + descrição das skills,
 * para decidir qual skill (se alguma) deve ser injetada no AgentLoop.
 *
 * Além da mensagem atual, recebe a skill da resposta anterior e um trecho dela: assim uma continuação
 * curta ("mitos sobre LLMs", "publique", "mais curto") segue na mesma skill em vez de cair em outra.
 */
export class SkillRouter {
  constructor(private readonly provider: ILlmProvider) {}

  async route(userMessage: string, skills: SkillMetadata[], context: RouteContext = {}): Promise<string | null> {
    if (skills.length === 0) return null;

    try {
      const response = await this.provider.chat(
        [
          { role: 'system', content: SkillRouter.buildPrompt(skills) },
          { role: 'user', content: SkillRouter.buildUserContent(userMessage, context) },
        ],
        { temperature: 0 },
      );
      return SkillRouter.parseDecision(response.content, skills);
    } catch (error) {
      logger.error('Router falhou; seguindo sem skill', error);
      return null;
    }
  }

  static buildPrompt(skills: SkillMetadata[]): string {
    const catalog = skills.map(({ name, description }) => ({ name, description }));
    return [
      'Você é um roteador de intenções. Escolha no máximo UMA skill do catálogo que atenda à mensagem do usuário.',
      'Se nenhuma skill for claramente adequada (ex.: saudações, conversa casual, perguntas gerais), escolha null.',
      'Quando houver <contexto>, use-o para entender continuações: se a mensagem atual responde a uma pergunta da ' +
        'resposta anterior, traz um detalhe que faltava, pede ajuste ou confirma a ação (ex.: um tema solto, ' +
        '"pode ser", "mais curto", "publique"), mantenha a skill da resposta anterior. Troque de skill só quando a ' +
        'mensagem atual for claramente um pedido novo.',
      'Responda APENAS com JSON válido, sem texto adicional, exatamente neste formato:',
      '{"skillName": "<nome-da-skill>"} ou {"skillName": null}',
      '',
      `Catálogo de skills: ${JSON.stringify(catalog)}`,
    ].join('\n');
  }

  /** Sem resposta anterior, vai só a mensagem; com ela, vai junto o contexto da conversa. */
  static buildUserContent(userMessage: string, context: RouteContext = {}): string {
    const reply = context.lastReply?.trim();
    if (!reply) return userMessage;
    const excerpt = reply.length > REPLY_EXCERPT_CHARS ? `${reply.slice(0, REPLY_EXCERPT_CHARS)}…` : reply;
    return [
      '<contexto>',
      `Skill usada na resposta anterior: ${context.previousSkill || 'nenhuma'}`,
      `Resposta anterior do assistente: ${excerpt}`,
      '</contexto>',
      '',
      'Mensagem atual do usuário:',
      userMessage,
    ].join('\n');
  }

  /** Qualquer erro de parse ou skill inexistente vira `null` (fallback para chat livre). */
  static parseDecision(raw: string | null, skills: SkillMetadata[]): string | null {
    const json = raw?.match(/\{[\s\S]*\}/)?.[0];
    if (!json) return null;
    try {
      const skillName = (JSON.parse(json) as { skillName?: unknown }).skillName;
      if (typeof skillName !== 'string') return null;
      return skills.some((skill) => skill.name === skillName) ? skillName : null;
    } catch {
      return null;
    }
  }
}
