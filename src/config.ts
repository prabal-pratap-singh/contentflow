import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// Tiny .env loader so the project has zero runtime dependencies.
function loadDotEnv(path = resolve(process.cwd(), '.env')) {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, 'utf8').split('\n')) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (!m || line.trim().startsWith('#')) continue;
    const [, k, raw] = m;
    // KEY="value" keeps everything inside the quotes. KEY=value   # note drops the comment.
    const quoted = raw.match(/^(['"])(.*?)\1/);
    const value = quoted ? quoted[2] : raw.replace(/(^|\s+)#.*$/, '').trim();
    if (process.env[k] === undefined) process.env[k] = value;
  }
}
loadDotEnv();

const env = (k: string, d = '') => process.env[k] ?? d;
const num = (k: string, d: number) => (process.env[k] ? Number(process.env[k]) : d);
const bool = (k: string, d = false) => (process.env[k] ? ['1', 'true', 'yes'].includes(process.env[k]!.toLowerCase()) : d);

/** Which LLM the agents use. */
const LLM_PROVIDERS = ['anthropic', 'gemini', 'ollama', 'snapmint'] as const;
export type LlmProvider = (typeof LLM_PROVIDERS)[number];

const llmProvider = env('LLM_PROVIDER', 'anthropic') as LlmProvider;
if (!LLM_PROVIDERS.includes(llmProvider)) {
  throw new Error(`LLM_PROVIDER must be one of: ${LLM_PROVIDERS.join(', ')}. Got "${llmProvider}".`);
}

/**
 * How hard thinking models reason. `auto` uses each task's own level (script: medium;
 * validate, casting, package: low). `off` sends nothing, so the model's default applies.
 * A level forces that level on every task.
 */
const REASONING_SETTINGS = ['auto', 'off', 'minimal', 'low', 'medium', 'high'] as const;
export type ReasoningSetting = (typeof REASONING_SETTINGS)[number];
const reasoningEffort = env('LLM_REASONING_EFFORT', 'auto') as ReasoningSetting;
if (!REASONING_SETTINGS.includes(reasoningEffort)) {
  throw new Error(`LLM_REASONING_EFFORT must be one of: ${REASONING_SETTINGS.join(', ')}. Got "${reasoningEffort}".`);
}

/** True when the chosen LLM has what it needs to run for real. Ollama runs locally and needs no key. */
function llmIsReady(provider: LlmProvider) {
  if (provider === 'anthropic') return env('ANTHROPIC_API_KEY') !== '';
  if (provider === 'gemini') return env('GEMINI_API_KEY') !== '';
  if (provider === 'snapmint') return env('SNAPMINT_API_KEY') !== '';
  return true;
}

/** Height of the rendered picture, in px. */
const masterSize = num('RENDER_MASTER_SIZE', 1920);

export const config = {
  /** Defaults to on when the chosen LLM has no API key, so a fresh checkout runs offline. */
  dryRun: bool('DRY_RUN', !llmIsReady(llmProvider)),
  dataDir: resolve(env('DATA_DIR', './data')),
  /** Your own 3D models, as <style>/<kind>.glb. Picked up automatically. */
  modelsDir: resolve(env('MODELS_DIR', './assets/models')),

  llm: {
    provider: llmProvider,
    reasoningEffort,
    // Each provider has a main model and a cheaper "fast" model for high-volume metadata tasks.
    anthropic: {
      apiKey: env('ANTHROPIC_API_KEY'),
      model: env('ANTHROPIC_MODEL', 'claude-sonnet-5-5'),
      fastModel: env('ANTHROPIC_FAST_MODEL', 'claude-haiku-5-5'),
    },
    gemini: {
      url: 'https://generativelanguage.googleapis.com/v1beta/openai',
      apiKey: env('GEMINI_API_KEY'),
      model: env('GEMINI_MODEL', 'gemini-3.8-flash'),
      fastModel: env('GEMINI_FAST_MODEL', 'gemini-3.5-flash-lite'),
    },
    ollama: {
      url: env('OLLAMA_URL', 'http://localhost:11434/v1'),
      /** No default: it must be a model you have pulled (see `ollama list`). */
      model: env('OLLAMA_MODEL'),
      fastModel: env('OLLAMA_FAST_MODEL') || env('OLLAMA_MODEL'),
    },
    snapmint: {
      url: env('SNAPMINT_URL', 'https://ai.snapmint.com/v1'),
      apiKey: env('SNAPMINT_API_KEY'),
      model: env('SNAPMINT_MODEL', 'claude-sonnet-5'),
      fastModel: env('SNAPMINT_FAST_MODEL') || env('SNAPMINT_MODEL', 'claude-sonnet-5'),
    },
  },

  storage: {
    driver: env('STORAGE_DRIVER', 'local') as 'local' | 's3',
    bucket: env('S3_BUCKET'),
    region: env('S3_REGION', 'ap-south-1'),
    /** Set for R2 / MinIO / any S3-compatible store. */
    endpoint: env('S3_ENDPOINT'),
    accessKeyId: env('AWS_ACCESS_KEY_ID'),
    secretAccessKey: env('AWS_SECRET_ACCESS_KEY'),
    prefix: env('S3_PREFIX', 'contentflow/'),
  },

  render: {
    blenderBin: env('BLENDER_BIN', 'blender'),
    /** Full paths let a keg-only install (e.g. Homebrew ffmpeg-full) work without editing PATH. */
    ffmpegBin: env('FFMPEG_BIN', 'ffmpeg'),
    ffprobeBin: env('FFPROBE_BIN', 'ffprobe'),
    /** blender | ai | mock — first available wins in this order unless forced. */
    preferred: env('RENDERER', 'blender'),
    fps: num('RENDER_FPS', 30),
    /** Height of the rendered picture. */
    masterSize,
    /**
     * Its width. Default 9:16, all that Shorts and Reels use. Set it equal to the height for a
     * square master that can also be cropped to 16:9, at about 1.5x the render time.
     */
    masterWidth: num('RENDER_MASTER_WIDTH', Math.round((masterSize * 9) / 32) * 2),
    /** Target render time for one ~45 s video, in minutes. The smoke test (`npm run blender:smoke -- --timing`) checks against it. */
    budgetMinutes: num('RENDER_BUDGET_MINUTES', 45),
    aiVideo: { endpoint: env('AI_VIDEO_ENDPOINT'), apiKey: env('AI_VIDEO_API_KEY') },
    textTo3d: { endpoint: env('TEXT_TO_3D_ENDPOINT'), apiKey: env('TEXT_TO_3D_API_KEY') },
  },

  tts: {
    provider: env('TTS_PROVIDER', 'elevenlabs'),
    elevenLabsKey: env('ELEVENLABS_API_KEY'),
    voiceId: env('ELEVENLABS_VOICE_ID', ''),
    modelId: env('ELEVENLABS_MODEL_ID', 'eleven_multilingual_v2'),
    musicDir: env('MUSIC_DIR', './assets/music'),
  },

  harness: {
    concurrency: num('HARNESS_CONCURRENCY', 2),
    maxScriptRewrites: num('MAX_SCRIPT_REWRITES', 3),
    maxRerenders: num('MAX_RERENDERS', 2),
    stageRetries: num('STAGE_RETRIES', 3),
    /** If false, the harness stops at AWAITING_APPROVAL and waits for `approve <jobId>`. */
    autoPublish: bool('AUTO_PUBLISH', false),
  },

  instagram: {
    igUserId: env('IG_USER_ID'),
    accessToken: env('IG_ACCESS_TOKEN'),
    graphVersion: env('IG_GRAPH_VERSION', 'v21.0'),
  },

  youtube: {
    clientId: env('YT_CLIENT_ID'),
    clientSecret: env('YT_CLIENT_SECRET'),
    refreshToken: env('YT_REFRESH_TOKEN'),
    privacyStatus: env('YT_PRIVACY', 'private') as 'private' | 'unlisted' | 'public',
    categoryId: env('YT_CATEGORY_ID', '27'), // Education
  },
};

export type Config = typeof config;
