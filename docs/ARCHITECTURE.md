# ContentFlow — Architecture

A harness (orchestrator) drives a job through a state machine. Each stage is owned by one
specialised agent. Agents are stateless: they take typed input, return typed output, and
never touch job state — the harness decides what happens next, persists a checkpoint after
every step, retries transient failures, and routes feedback between agents.

## Pipeline

```mermaid
flowchart TD
    B([Brief: topic, style, duration, platforms]) --> H{{Harness / Orchestrator}}
    H --> SW[Script Writer]
    SW --> CV[Content Validator<br/>IG + YT guidelines]
    CV -- rejected + feedback --> SW
    CV -- approved --> MD[Model Director<br/>people + animals in the video's style]
    MD <--> LIB[(3D Model Library<br/>S3: GLB + index.json)]
    MD -- cast --> VR[Voice Recorder<br/>TTS · word times · scene lengths]
    VR --> VG[Video Generator]
    VG --> AG[Audio Generator<br/>music duck · captions · -14 LUFS]
    AG --> QA[Video QA]
    QA -- bad scenes --> VG
    QA -- audio issue --> AG
    QA -- passed --> IG[Instagram Packager]
    QA -- passed --> YT[YouTube Packager]
    IG --> FR{{Harness final review}}
    YT --> FR
    FR --> AP{Auto-publish?}
    AP -- no --> W[[AWAITING_APPROVAL<br/>human: approve jobId]]
    AP -- yes --> P[Publish: IG Graph API · YouTube Data API]
    W --> P
    P --> D([DONE])
```

## States

| State | Owner | Exit |
|---|---|---|
| `SCRIPTING` | script-writer | → `VALIDATING` |
| `VALIDATING` | content-validator | approved → `CASTING`; rejected → `SCRIPTING` with feedback (max `MAX_SCRIPT_REWRITES`) |
| `CASTING` | model-director | → `VOICING`. The cast is checkpointed, so render retries and `retry <jobId>` reuse it |
| `VOICING` | voice-recorder | → `RENDERING`. Sets each scene's length from its speech |
| `RENDERING` | video-generator | → `AUDIO` (a job with no saved cast or narration goes back to `CASTING` or `VOICING` first) |
| `AUDIO` | audio-generator | → `QA` |
| `QA` | video-qa | pass → `PACKAGING`; bad scenes → `RENDERING` (only those scenes); audio → `AUDIO` (max `MAX_RERENDERS`) |
| `PACKAGING` | instagram-packager ∥ youtube-packager | → `FINAL_REVIEW` |
| `FINAL_REVIEW` | harness | all checks pass → `AWAITING_APPROVAL` or `PUBLISHING` |
| `PUBLISHING` | harness + publishers | idempotent per part → `DONE` |

Any thrown error is retried with exponential backoff (`STAGE_RETRIES`); `NonRetryableError`
(bad credentials, policy rejection) fails fast. A `FAILED` job can be resumed with `retry <jobId>`
from the stage it failed in — earlier artifacts are kept.

## Agents

| Agent | Input → Output | Notes |
|---|---|---|
| **script-writer** | brief (+ previous draft, feedback) → `Script` | Scenes 3–8s, pace 1.6–3.4 words/s enforced, original characters only |
| **content-validator** | script → `ValidationReport` | Deterministic rules (banned phrases, IP names, length) + LLM policy review. Always adds AI-content disclosure |
| **model-director** | script → `CastingPlan` | Casts people and animals in the video's style (cartoon / roblox / minecraft, from the brief); searches the library folders of that style by kind+tags; generates missing models (Blender procedural / text-to-3D) and uploads them; tracks usage |
| **voice-recorder** | script → recorded narration + script with new scene lengths | TTS per scene with the time of every word (estimated when the provider gives none); takes are cached by text, so retries don't pay twice |
| **video-generator** | script + saved cast + word times → silent square master | Renderer chain: Blender → AI video API → (mock in dry-run). Re-renders only the scenes QA flags, keeps the cast |
| **audio-generator** | script + master + narration → mixed master + SRT | Narration placed on its scenes, captions timed to the words, music ducked under voice, loudness-normalised |
| **video-qa** | final master → `QAReport` | Resolution, duration, scene count, black frames (mapped to scenes), dead air, loudness, caption coverage |
| **instagram-packager / youtube-packager** | final master → parts | Split at scene boundaries near target part length, centre-crop square→9:16, burn captions in safe zone, "Part i/n" badge, platform-native title/caption/hashtags |

Agent-to-agent calls go through `ctx.invoke(name, input)` so they are traced in job history
and share the same retry policy. Casting used to be such a call from the video generator; it is
now its own `CASTING` step so its LLM call is not repeated when rendering is retried.

## Why a square master

Every scene is rendered at 1920×1920 with actors kept inside the centre 9:16 band. Instagram
and YouTube Shorts get a lossless 1080×1920 centre crop; a 16:9 YouTube long-form (1920×1080)
can be cut from the same render later without re-rendering.

## 3D model library

```
s3://<bucket>/<prefix>models/<group>/<kind>/<sha256-16>.glb
s3://<bucket>/<prefix>models/index.json
```
Content-addressed (no duplicates), searchable by group/kind/tags, with a `timesUsed` counter
so the director prefers proven assets — recurring characters stay on-model across videos.
For several workers writing concurrently, move `index.json` to a Mongo/Postgres collection
(only `ModelLibrary` changes).

## Scaling path

| Now | Later |
|---|---|
| `FileJobStore` (JSON + atomic rename) | Mongo/Postgres `JobStore` |
| In-process `JobQueue` | BullMQ / SQS — workers per stage (GPU boxes only for `RENDERING`) |
| Index in S3 JSON | DB table + vector search over model descriptions |
| CLI approval | Slack/Telegram approval button calling `harness.approve()` |
