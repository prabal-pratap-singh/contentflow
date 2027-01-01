// Shared domain types. Every agent consumes/produces these, and the harness
// persists them on the Job so any stage can be resumed after a crash.

import type { SceneSetting, TimeOfDay } from '../policies/sceneSettings.js';

export type Platform = 'instagram' | 'youtube';
/** The look of a whole video: people, animals and surroundings (src/policies/videoStyles.ts). */
export type VideoStyle = 'cartoon' | 'roblox' | 'minecraft';
/** The folders of the model library. Cartoon videos use both animal and human. */
export type ModelGroup = 'animal' | 'human' | 'blocky' | 'roblox' | 'minecraft';

export type CameraMove = 'static' | 'push-in' | 'orbit' | 'pan-left' | 'pan-right';
/** One camera shot within a scene. */
export interface Shot {
  /** Everybody in the picture, one character from about the waist up, or its face. */
  view: 'wide' | 'medium' | 'close-up';
  /** Whom a medium shot or close-up shows. */
  on?: string;
  move?: CameraMove;
}

export interface ContentBrief {
  topic: string;
  audience?: string;
  tone?: string;
  language?: string;
  targetDurationSec: number;
  platforms: Platform[];
  style: VideoStyle;
}

// ---------- Script ----------
export interface Scene {
  id: string; // "s1", "s2", ...
  durationSec: number;
  narration: string;
  /** What the viewer sees — used by the Model Director + renderer. */
  visual: string;
  /** Character names referenced in this scene (must exist in Script.characters). */
  characters: string[];
  /** What each character does, one after the other, e.g. { "Ollie": ["walk", "look-around", "talk"] }. Older scripts have one verb. */
  actions?: Record<string, string | string[]>;
  /** Camera move of a scene without `shots` (older scripts). */
  camera?: CameraMove;
  /** The shots of the scene, in order. Missing → planned by src/policies/shots.ts. */
  shots?: Shot[];
  onScreenText?: string;
  /** Which Blender set the scene happens in (src/policies/sceneSettings.ts). Missing on older scripts → meadow. */
  setting?: SceneSetting;
  timeOfDay?: TimeOfDay;
}

export interface CharacterSpec {
  name: string;
  description: string; // "a curious orange octopus with big eyes"
  /** Free-form kind used to search the model library, e.g. "octopus", "teen-boy", "robot". */
  kind: string;
}

export interface Script {
  version: number;
  title: string;
  hook: string;
  characters: CharacterSpec[];
  scenes: Scene[];
  cta: string;
  hashtags: string[];
  description: string;
  /** Background music folder, chosen to fit the content: assets/music/<genre>/<mood>/. Missing on older scripts. */
  music?: { genre: string; mood: string };
}

// ---------- Validation ----------
export interface ValidationIssue {
  severity: 'block' | 'warn';
  rule: string;
  platform: Platform | 'all';
  detail: string;
  sceneId?: string;
}

export interface ValidationReport {
  approved: boolean;
  issues: ValidationIssue[];
  /** Actionable rewrite instructions fed back to the Script Writer on rejection. */
  feedback: string;
  /** e.g. AI-generated content disclosure flags to set when publishing. */
  requiredDisclosures: string[];
}

// ---------- 3D assets ----------
/** How big something is in real life, in metres. Long, low animals (fish, snakes, insects) go by length. */
export type RealSize = { height: number } | { length: number };

export interface ModelAsset {
  id: string;
  /** Library folder. Called `style` because the stored catalogue (models/index.json) does. */
  style: ModelGroup;
  kind: string;
  tags: string[];
  uri: string; // s3://bucket/models/... or file://...
  format: 'glb';
  animations: string[];
  source: 'library' | 'generated' | 'procedural';
  sha256: string;
  createdAt: string;
  timesUsed: number;
  /** Real size of a typical one (assets/models/sizes.json). */
  size?: RealSize;
  /** Set for models picked up from the models folder, e.g. "animal/fox.glb". */
  folderFile?: string;
  /** Its file was replaced or removed: not cast again, but earlier jobs can still render it. */
  retired?: boolean;
}

export interface CastingPlan {
  style: VideoStyle;
  rationale: string;
  cast: { character: string; assetId: string; reused: boolean; /** Missing on older jobs. */ size?: RealSize }[];
  environment: { description: string; assetId?: string };
}

// ---------- Media ----------
export interface RenderedScene {
  sceneId: string;
  path: string;
  durationSec: number;
  renderer: string;
}

export interface VideoArtifact {
  path: string; // silent master
  width: number;
  height: number;
  fps: number;
  durationSec: number;
  scenes: RenderedScene[];
}

export interface Caption {
  start: number;
  end: number;
  text: string;
}

export interface AudioArtifact {
  voiceoverPath: string;
  mixPath: string;
  durationSec: number;
  captions: Caption[];
  /** Background track that was mixed in, if any. */
  musicPath?: string;
}

export interface FinalVideo {
  path: string; // master with audio
  durationSec: number;
  captionsPath: string; // .srt
}

export interface QACheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface QAReport {
  passed: boolean;
  checks: QACheck[];
  /** Scene ids the Video Generator should re-render. */
  rerenderScenes: string[];
  /** True if only audio needs regenerating. */
  redoAudio: boolean;
}

export interface ClipPart {
  index: number;
  total: number;
  path: string;
  durationSec: number;
  width: number;
  height: number;
  title: string;
  caption: string;
  hashtags: string[];
}

export interface PlatformPackage {
  platform: Platform;
  parts: ClipPart[];
}

export interface PublishResult {
  platform: Platform;
  partIndex: number;
  remoteId: string;
  url?: string;
  status: 'published' | 'dry-run' | 'failed';
  error?: string;
}

// ---------- Job ----------
export type JobState =
  | 'CREATED'
  | 'SCRIPTING'
  | 'VALIDATING'
  | 'CASTING' // Model Director
  | 'RENDERING' // Video Generator
  | 'AUDIO'
  | 'QA'
  | 'PACKAGING'
  | 'FINAL_REVIEW'
  | 'AWAITING_APPROVAL'
  | 'PUBLISHING'
  | 'DONE'
  | 'FAILED';

export interface JobEvent {
  at: string;
  stage: JobState | string;
  agent?: string;
  type: 'transition' | 'agent_start' | 'agent_end' | 'retry' | 'feedback' | 'error' | 'info';
  message: string;
  data?: unknown;
}

export interface Job {
  id: string;
  brief: ContentBrief;
  state: JobState;
  createdAt: string;
  updatedAt: string;
  /** How many times each loop has gone round (script rewrites, QA rerenders...). */
  loops: Record<string, number>;
  artifacts: {
    script?: Script;
    validation?: ValidationReport;
    casting?: CastingPlan;
    video?: VideoArtifact;
    audio?: AudioArtifact;
    final?: FinalVideo;
    qa?: QAReport;
    packages?: Partial<Record<Platform, PlatformPackage>>;
    finalReview?: QACheck[];
    publish?: PublishResult[];
  };
  /** Feedback carried into the next run of a stage (e.g. validator → writer). */
  pendingFeedback?: { stage: JobState; feedback: string; rerenderScenes?: string[] };
  approvedBy?: string;
  error?: string;
  history: JobEvent[];
}
