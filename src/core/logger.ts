// Structured JSON-lines logger. Swap for pino in production.
type Level = 'debug' | 'info' | 'warn' | 'error';
const order: Record<Level, number> = { debug: 10, info: 20, warn: 30, error: 40 };
const min = order[(process.env.LOG_LEVEL as Level) ?? 'info'] ?? 20;
const pretty = process.env.LOG_FORMAT !== 'json';

export function log(level: Level, msg: string, fields: Record<string, unknown> = {}) {
  if (order[level] < min) return;
  if (pretty) {
    const tag = [fields.jobId && String(fields.jobId).slice(0, 8), fields.agent].filter(Boolean).join(' ');
    const rest = { ...fields };
    delete rest.jobId;
    delete rest.agent;
    const extra = Object.keys(rest).length ? ' ' + JSON.stringify(rest) : '';
    console.log(`${new Date().toISOString().slice(11, 19)} ${level.toUpperCase().padEnd(5)} [${tag}] ${msg}${extra}`);
  } else {
    console.log(JSON.stringify({ ts: new Date().toISOString(), level, msg, ...fields }));
  }
}

export const logger = {
  debug: (m: string, f?: Record<string, unknown>) => log('debug', m, f),
  info: (m: string, f?: Record<string, unknown>) => log('info', m, f),
  warn: (m: string, f?: Record<string, unknown>) => log('warn', m, f),
  error: (m: string, f?: Record<string, unknown>) => log('error', m, f),
};
