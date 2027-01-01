import type { ReasoningSetting } from '../config.js';
import { NonRetryableError } from '../core/agent.js';
import { logger } from '../core/logger.js';

export type ReasoningEffort = 'minimal' | 'low' | 'medium' | 'high';

export interface JsonRequest<T> {
  /** Short label for logs / tracing, e.g. "script.write". */
  task: string;
  system: string;
  prompt: string;
  maxTokens?: number;
  fast?: boolean;
  /** How hard a thinking model should reason on this task. LLM_REASONING_EFFORT can override it. */
  reasoning?: ReasoningEffort;
  /** Return an error string if the parsed object is invalid; triggers one self-repair round. */
  validate?: (value: T) => string | undefined;
  /** Mends what can be mended when the corrected answer is still invalid; it is checked once more after that. */
  repair?: (value: T) => T;
  /** Used by MockLLM in dry-run mode so the whole pipeline runs offline. */
  mock: () => T;
}

export interface LLM {
  json<T>(req: JsonRequest<T>): Promise<T>;
}

export function extractJson(text: string): unknown {
  const fenced = text.match(/```(?:json)?\s*([\s\S]*?)```/);
  const body = fenced ? fenced[1] : text;
  const start = body.search(/[[{]/);
  const end = Math.max(body.lastIndexOf('}'), body.lastIndexOf(']'));
  if (start < 0 || end < start) throw new Error('no JSON object in model output');
  return JSON.parse(body.slice(start, end + 1));
}

type Message = { role: 'user' | 'assistant'; content: string };

/** Sends one chat request to a model and returns its text reply. */
type SendChat = (system: string, messages: Message[], req: JsonRequest<unknown>) => Promise<string>;

/**
 * Logs the exact JSON body sent to the model. Shown when LOG_LEVEL=debug.
 * Only the body is logged, never the headers, so the API key stays out of logs.
 */
function logRequestBody(provider: string, task: string, body: unknown) {
  logger.debug(`${provider} request for ${task}`, { body });
}

/**
 * Asks the model for JSON. If the reply is not valid JSON, or fails `req.validate`,
 * the model is told what was wrong and gets one more try. If that isn't right either, `req.repair` may mend it.
 * Shared by every real LLM below, so they only need to know how to send a chat request.
 */
export async function askForJson<T>(req: JsonRequest<T>, sendChat: SendChat): Promise<T> {
  const system = `${req.system}\n\nRespond with a single JSON value only. No prose, no markdown fences.`;
  const messages: Message[] = [{ role: 'user', content: req.prompt }];
  let problem: string | undefined;
  for (let round = 0; round < 2; round++) {
    const text = await sendChat(system, messages, req as JsonRequest<unknown>);
    problem = undefined;
    let value: T | undefined;
    try {
      value = extractJson(text) as T;
      problem = req.validate?.(value);
      if (problem && round && req.repair) {
        value = req.repair(value);
        problem = req.validate?.(value);
      }
    } catch (e) {
      problem = `invalid JSON: ${e}`;
    }
    if (!problem) return value as T;
    messages.push({ role: 'assistant', content: text }, { role: 'user', content: `That output is invalid: ${problem}. Return corrected JSON only.` });
  }
  throw new Error(`[${req.task}] model could not produce valid JSON: ${problem}`);
}

export class AnthropicLLM implements LLM {
  constructor(private opts: { apiKey: string; model: string; fastModel: string }) {}

  private async complete(system: string, messages: Message[], req: JsonRequest<unknown>) {
    const body = {
      model: req.fast ? this.opts.fastModel : this.opts.model,
      max_tokens: req.maxTokens ?? 4000,
      system,
      messages,
    };
    logRequestBody('Anthropic', req.task, body);

    const res = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'x-api-key': this.opts.apiKey,
        'anthropic-version': '2023-06-01',
        'content-type': 'application/json',
      },
      body: JSON.stringify(body),
    });
    if (res.status === 400 || res.status === 401 || res.status === 403) {
      throw new NonRetryableError(`Anthropic API ${res.status}: ${await res.text()}`);
    }
    if (!res.ok) throw new Error(`Anthropic API ${res.status}: ${await res.text()}`); // 429/5xx → harness retries
    const data = (await res.json()) as { content: { type: string; text?: string }[] };
    return data.content.filter((c) => c.type === 'text').map((c) => c.text).join('');
  }

  async json<T>(req: JsonRequest<T>): Promise<T> {
    return askForJson(req, (system, messages, request) => this.complete(system, messages, request));
  }
}

/** How long to wait for one reply. Thinking models and local models can be slow. */
const REQUEST_TIMEOUT_MS = 10 * 60_000;

/**
 * Any server that accepts the OpenAI chat-completions format, for example
 * Google Gemini (AI Studio), Ollama, LM Studio, llama.cpp or vLLM.
 */
export class OpenAICompatibleLLM implements LLM {
  constructor(
    private opts: {
      /** Shown in error messages, e.g. "Gemini". */
      name: string;
      /** Ends before `/chat/completions`, e.g. "http://localhost:11434/v1". */
      baseUrl: string;
      /** Leave empty for local servers that need no key. */
      apiKey: string;
      model: string;
      fastModel: string;
      /** LLM_REASONING_EFFORT. Pass 'off' for servers that may reject `reasoning_effort`. */
      reasoningEffort: ReasoningSetting;
    },
  ) {}

  /** `auto` → the task's own level, `off` → nothing (model default), anything else → that level. */
  private effortFor(req: JsonRequest<unknown>): ReasoningEffort | undefined {
    const setting = this.opts.reasoningEffort;
    if (setting === 'off') return undefined;
    return setting === 'auto' ? req.reasoning : setting;
  }

  private async complete(system: string, messages: Message[], req: JsonRequest<unknown>) {
    const { name, baseUrl, apiKey, model, fastModel } = this.opts;
    const url = `${baseUrl.replace(/\/+$/, '')}/chat/completions`;

    const headers: Record<string, string> = { 'content-type': 'application/json' };
    if (apiKey) headers.authorization = `Bearer ${apiKey}`;

    // No max_tokens on purpose: "thinking" models such as Gemini count their hidden
    // reasoning toward that limit, which can cut the JSON off halfway. The server's
    // own output limit is used instead.
    // Thinking tokens are billed as output, so each task asks for only as much reasoning as it needs.
    const effort = this.effortFor(req);
    const body = {
      model: req.fast ? fastModel : model,
      messages: [{ role: 'system', content: system }, ...messages],
      ...(effort ? { reasoning_effort: effort } : {}),
    };
    logRequestBody(name, req.task, body);

    let res: Response;
    try {
      // Give up on a request that hangs, so the harness can retry it instead of waiting forever.
      const signal = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
      res = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body), signal });
    } catch (e) {
      if (e instanceof Error && e.name === 'TimeoutError') {
        throw new Error(`${name}: no reply from ${url} after ${REQUEST_TIMEOUT_MS / 1000}s`);
      }
      throw new Error(`${name}: could not reach ${url} (${e}). Is the server running?`);
    }
    if (res.status === 400 || res.status === 401 || res.status === 403 || res.status === 404) {
      // Bad key, bad request or unknown model: retrying will not help.
      throw new NonRetryableError(`${name} API ${res.status}: ${await res.text()}`);
    }
    if (!res.ok) throw new Error(`${name} API ${res.status}: ${await res.text()}`); // 429/5xx → harness retries

    const data = (await res.json()) as { choices?: { message?: { content?: string | null } }[] };
    return data.choices?.[0]?.message?.content ?? '';
  }

  async json<T>(req: JsonRequest<T>): Promise<T> {
    return askForJson(req, (system, messages, request) => this.complete(system, messages, request));
  }
}

/**
 * Snapmint AI gateway. Speaks the Anthropic Messages format (`POST <baseUrl>/messages`)
 * and authenticates with `Authorization: Bearer <key>`.
 */
export class SnapmintLLMLite implements LLM {
  constructor(
    private opts: {
      /** Ends before `/messages`, e.g. "https://ai.snapmint.com/v1". */
      baseUrl: string;
      apiKey: string;
      model: string;
      fastModel: string;
    },
  ) {}

  private async complete(system: string, messages: Message[], req: JsonRequest<unknown>) {
    const { baseUrl, apiKey, model, fastModel } = this.opts;
    const url = `${baseUrl.replace(/\/+$/, '')}/messages`;

    const headers = {
      accept: 'application/json',
      'content-type': 'application/json',
      authorization: `Bearer ${apiKey}`,
    };
    const body = {
      model: req.fast ? fastModel : model,
      max_tokens: req.maxTokens ?? 4000,
      system,
      messages,
    };
    logRequestBody('Snapmint', req.task, body);

    let res: Response;
    try {
      // Give up on a request that hangs, so the harness can retry it instead of waiting forever.
      const signal = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
      res = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body), signal });
    } catch (e) {
      if (e instanceof Error && e.name === 'TimeoutError') {
        throw new Error(`Snapmint: no reply from ${url} after ${REQUEST_TIMEOUT_MS / 1000}s`);
      }
      throw new Error(`Snapmint: could not reach ${url} (${e}). Check SNAPMINT_URL and your network or VPN.`);
    }
    if (res.status === 400 || res.status === 401 || res.status === 403 || res.status === 404) {
      // Bad key, bad request or unknown model: retrying will not help.
      throw new NonRetryableError(`Snapmint API ${res.status}: ${await res.text()}`);
    }
    if (!res.ok) throw new Error(`Snapmint API ${res.status}: ${await res.text()}`); // 429/5xx → harness retries

    const data = (await res.json()) as { content?: { type: string; text?: string }[] };
    return (data.content ?? []).filter((c) => c.type === 'text').map((c) => c.text).join('');
  }

  async json<T>(req: JsonRequest<T>): Promise<T> {
    return askForJson(req, (system, messages, request) => this.complete(system, messages, request));
  }
}

/** Offline LLM for dry runs and tests: returns each agent's own mock payload. */
export class MockLLM implements LLM {
  async json<T>(req: JsonRequest<T>): Promise<T> {
    const v = req.mock();
    const problem = req.validate?.(v);
    if (problem) throw new Error(`[${req.task}] mock failed validation: ${problem}`);
    return v;
  }
}
