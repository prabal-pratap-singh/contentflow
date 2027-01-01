// Composition root: picks real vs dry-run implementations and wires every agent into the harness.
import { join } from 'node:path';
import { config } from './config.js';
import { AudioGeneratorAgent } from './agents/audioGenerator.js';
import { ContentValidatorAgent } from './agents/contentValidator.js';
import { ModelDirectorAgent } from './agents/modelDirector.js';
import { PlatformPackagerAgent } from './agents/platformPackager.js';
import { ScriptWriterAgent } from './agents/scriptWriter.js';
import { VideoGeneratorAgent } from './agents/videoGenerator.js';
import { VideoQAAgent } from './agents/videoQA.js';
import { VoiceRecorderAgent } from './agents/voiceRecorder.js';
import { Harness } from './core/harness.js';
import { FileJobStore } from './core/jobStore.js';
import { AnthropicLLM, MockLLM, OpenAICompatibleLLM, SnapmintLLMLite, type LLM } from './llm/llm.js';
import { LocalAssetStore, S3AssetStore, type AssetStore } from './services/assetStore.js';
import { BlenderProceduralGenerator, PlaceholderGenerator, TextTo3DGenerator } from './services/modelGenerators.js';
import { ModelLibrary } from './services/modelLibrary.js';
import { InstagramPublisher } from './services/publishers/instagram.js';
import { DryRunPublisher } from './services/publishers/publisher.js';
import { YouTubePublisher } from './services/publishers/youtube.js';
import { AIVideoRenderer, BlenderRenderer, MockRenderer } from './services/renderers/renderer.js';
import { ElevenLabsTTS, MockTTS } from './services/tts/tts.js';

/** Picks the real LLM from LLM_PROVIDER in .env. */
function createLLM(): LLM {
  const { provider, anthropic, gemini, ollama, snapmint, reasoningEffort } = config.llm;

  if (provider === 'gemini') {
    return new OpenAICompatibleLLM({ name: 'Gemini', baseUrl: gemini.url, apiKey: gemini.apiKey, model: gemini.model, fastModel: gemini.fastModel, reasoningEffort });
  }

  if (provider === 'ollama') {
    if (!ollama.model) throw new Error('Set OLLAMA_MODEL in .env to a model you have pulled (run `ollama list` to see them).');
    // Not every local model or server accepts `reasoning_effort`, so Ollama gets the model default.
    return new OpenAICompatibleLLM({ name: 'Ollama', baseUrl: ollama.url, apiKey: '', model: ollama.model, fastModel: ollama.fastModel, reasoningEffort: 'off' });
  }

  if (provider === 'snapmint') {
    return new SnapmintLLMLite({ baseUrl: snapmint.url, apiKey: snapmint.apiKey, model: snapmint.model, fastModel: snapmint.fastModel });
  }

  return new AnthropicLLM(anthropic);
}

export function buildHarness() {
  const dry = config.dryRun;

  const llm = dry ? new MockLLM() : createLLM();

  const assets: AssetStore = config.storage.driver === 's3'
    ? new S3AssetStore({ ...config.storage })
    : new LocalAssetStore(join(config.dataDir, 'assets'));

  const models = new ModelLibrary(assets, { excludePlaceholders: !dry });

  const tts = dry || !config.tts.elevenLabsKey ? new MockTTS() : new ElevenLabsTTS({ apiKey: config.tts.elevenLabsKey, voiceId: config.tts.voiceId, modelId: config.tts.modelId });

  const agents = [
    new ScriptWriterAgent(),
    new ContentValidatorAgent(),
    new ModelDirectorAgent([
      new BlenderProceduralGenerator(config.render.blenderBin), // roblox/minecraft-style + simple animals/humans
      new TextTo3DGenerator(config.render.textTo3d),             // detailed animals/humans
      new PlaceholderGenerator(),                                 // dry-run only
    ]),
    new VideoGeneratorAgent([
      new BlenderRenderer(config.render.blenderBin),
      new AIVideoRenderer(config.render.aiVideo),
      new MockRenderer(), // dry-run only
    ]),
    new VoiceRecorderAgent(tts),
    new AudioGeneratorAgent(),
    new VideoQAAgent(),
    new PlatformPackagerAgent('instagram'),
    new PlatformPackagerAgent('youtube'),
  ];

  const publishers = dry
    ? { instagram: new DryRunPublisher('instagram'), youtube: new DryRunPublisher('youtube') }
    : { instagram: new InstagramPublisher(config.instagram, assets), youtube: new YouTubePublisher(config.youtube) };

  const store = new FileJobStore(join(config.dataDir, 'jobs'));
  return { harness: new Harness({ config, store, llm, assets, models, agents, publishers }), store, models, config };
}
