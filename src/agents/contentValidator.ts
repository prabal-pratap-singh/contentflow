import type { Agent, AgentContext } from '../core/agent.js';
import type { ContentBrief, Script, ValidationIssue, ValidationReport } from '../core/types.js';
import { CONTENT_POLICY, PLATFORM_SPECS } from '../policies/platformGuidelines.js';
import { totalDuration } from './scriptWriter.js';

interface Input {
  script: Script;
  brief: ContentBrief;
}

const IP_TERMS = /\b(minecraft|roblox|steve|alex|herobrine|creeper|enderman|noob|bacon hair|mario|pikachu|mickey|spongebob|fortnite)\b/i;

/**
 * Two layers:
 *  1. Deterministic rules (cheap, never hallucinate): banned phrases, IP names, limits.
 *  2. LLM policy review against Instagram + YouTube guidelines for judgement calls.
 * Any "block" issue rejects the script and sends feedback to the Script Writer.
 */
export class ContentValidatorAgent implements Agent<Input, ValidationReport> {
  readonly name = 'content-validator';
  readonly description = 'Checks a script against Instagram & YouTube community/recommendation guidelines and approves or rejects it.';

  async run({ script, brief }: Input, ctx: AgentContext): Promise<ValidationReport> {
    const issues: ValidationIssue[] = [...this.ruleChecks(script, brief)];

    const review = await ctx.llm.json<{ issues: ValidationIssue[] }>({
      task: 'script.validate',
      system: `You are a trust & safety reviewer for Instagram Reels and YouTube Shorts.
Block if the script falls into any of: ${CONTENT_POLICY.blockCategories.join('; ')}.
Warn (do not block) for: ${CONTENT_POLICY.warnCategories.join('; ')}.
Be precise: only raise real problems, cite the scene id, and say exactly how to fix it.`,
      prompt: `Audience: ${brief.audience ?? 'general 13+'}\nScript:\n${JSON.stringify(script, null, 2)}\n
Return {"issues":[{"severity":"block"|"warn","rule":string,"platform":"instagram"|"youtube"|"all","detail":string,"sceneId"?:string}]} — empty array if clean.`,
      fast: false,
      reasoning: 'low',
      validate: (r) => (Array.isArray(r?.issues) ? undefined : 'issues must be an array'),
      mock: () => ({ issues: [] }),
    });
    issues.push(...review.issues);

    const blocks = issues.filter((i) => i.severity === 'block');
    const report: ValidationReport = {
      approved: blocks.length === 0,
      issues,
      feedback: blocks.length
        ? blocks.map((b, i) => `${i + 1}. [${b.rule}${b.sceneId ? ` @${b.sceneId}` : ''}] ${b.detail}`).join('\n')
        : issues.length ? `Approved with warnings:\n${issues.map((w) => `- ${w.detail}`).join('\n')}` : 'Approved.',
      // Both platforms require labelling realistic synthetic media; we always disclose.
      requiredDisclosures: [CONTENT_POLICY.disclosures.aiGenerated],
    };
    ctx.log(report.approved ? 'script approved' : 'script rejected', { blocks: blocks.length, warnings: issues.length - blocks.length });
    return report;
  }

  private ruleChecks(script: Script, brief: ContentBrief): ValidationIssue[] {
    const out: ValidationIssue[] = [];
    const texts: [string | undefined, string][] = [
      [undefined, script.title], [undefined, script.hook], [undefined, script.cta], [undefined, script.description],
      ...script.scenes.flatMap((s) => [[s.id, s.narration], [s.id, s.onScreenText ?? ''], [s.id, s.visual], ...(s.effects ?? []).map((e) => [s.id, e.label ?? ''])] as [string, string][]),
    ];
    for (const [sceneId, text] of texts) {
      for (const re of CONTENT_POLICY.bannedPhrases) {
        if (re.test(text)) {
          out.push({ severity: 'block', rule: 'banned-phrase', platform: 'all', sceneId, detail: `"${text}" matches ${re} (engagement bait / scam / medical claim). Rewrite it as a natural line.` });
        }
      }
    }
    for (const c of script.characters) {
      if (IP_TERMS.test(`${c.name} ${c.description} ${c.kind}`)) {
        out.push({ severity: 'block', rule: 'third-party-ip', platform: 'all', detail: `Character "${c.name}" references a trademarked game/character. Use an original character in a similar art style.` });
      }
    }
    const total = totalDuration(script);
    const longest = Math.max(...brief.platforms.map((p) => PLATFORM_SPECS[p].maxDurationSec));
    if (total > longest * 4) {
      out.push({ severity: 'block', rule: 'too-long', platform: 'all', detail: `${total}s is too long even as a multi-part series; cut to under ${longest * 4}s.` });
    }
    if (script.hashtags.length > Math.min(...brief.platforms.map((p) => PLATFORM_SPECS[p].maxHashtags))) {
      out.push({ severity: 'warn', rule: 'hashtags', platform: 'all', detail: 'Too many hashtags; packagers will trim them.' });
    }
    const hookWords = script.scenes[0]?.narration.split(/\s+/).length ?? 0;
    if (hookWords > 22) out.push({ severity: 'warn', rule: 'slow-hook', platform: 'all', sceneId: 's1', detail: 'Opening line is long; the hook should land in ~2 seconds.' });
    return out;
  }
}
