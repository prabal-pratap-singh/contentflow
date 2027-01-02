# ContentFlow

A multi-agent pipeline that turns a topic into published Instagram Reels and YouTube Shorts:
it writes the script, validates it, casts 3D models, renders the video, adds audio, runs QA,
cuts platform-specific parts and publishes them.

```
topic → Script Writer ⇄ Content Validator → Model Director (3D library on S3) → Voice Recorder
      → Video Generator → Audio Generator → Video QA ⇄ (re-render / redo audio) → IG Packager ∥ YT Packager
      → Harness final review → [human approve] → publish
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the state machine and agent contracts.

## Quick start (offline, no keys)

```bash
npm install
npm run run:dry
# or
DRY_RUN=1 npx tsx src/cli.ts run --topic "Why octopuses have three hearts" --duration 100
```

The dry run uses a mock LLM, mock renderer (styled title cards), mock TTS and mock
publishers. It still runs the real harness, ffmpeg editing, QA, captions, splitting and
cropping, so you get real 1080×1920 MP4 parts in `data/work/<jobId>/`. The mock script's
first draft contains engagement bait on purpose, so you can see the validator reject it and
the writer fix it.

Requires Node 20+ and ffmpeg/ffprobe (with libass) on PATH.

## Going live

1. `cp .env.example .env` and fill in:
   - `LLM_PROVIDER`: the agents' LLM, one of `anthropic` (set `ANTHROPIC_API_KEY`),
     `gemini` (set `GEMINI_API_KEY` from Google AI Studio), `ollama` (set `OLLAMA_MODEL`)
     or `snapmint` (set `SNAPMINT_API_KEY`; calls `https://ai.snapmint.com/v1/messages`)
   - `STORAGE_DRIVER=s3` plus bucket credentials: model library and Instagram upload URLs
   - `BLENDER_BIN`: Blender 4.x for procedural characters and scene rendering
   - `ELEVENLABS_*`: voiceover
   - `IG_*` and `YT_*`: publishing credentials
2. Optionally set `AI_VIDEO_*` (hosted video model fallback) and `TEXT_TO_3D_*` (detailed
   animal/human models). Both adapters use a generic submit → poll contract, so adjust the
   field names in `renderer.ts` / `modelGenerators.ts` to match your provider.
3. Add licensed music to `assets/music/`, and downloaded 3D models to `assets/models/<group>/<kind>.glb`
   (e.g. `assets/models/animal/fox.glb`; the groups are `animal`, `human`, `blocky`,
   which both blocky styles share, `roblox` and `minecraft`). Models are picked up on the next run. Add the real size of a new model in metres to
   `assets/models/sizes.json`, e.g. `"animal/fox": { "height": 0.6 }` (`length` for fish, snakes and
   insects): characters are shown in proportion to each other. Without it the LLM estimates one.
4. Run a job. It stops at `AWAITING_APPROVAL`, so review the parts in `data/work/<jobId>/`, then
   run `approve <jobId>` to publish. Set `AUTO_PUBLISH=1` once you trust it.

## CLI

```
run --topic "..." [--style cartoon|roblox|minecraft] [--duration 45] [--platforms instagram,youtube]
status <jobId>    list <jobs>    approve <jobId>    retry <jobId>    resume <jobId>    models [group]    wishes
import-model <file.glb> --group animal --kind fox [--tags "red,forest"]
```

`--style` is the look of the whole video: its people, animals and surroundings. Without it you
get `cartoon`, which uses the ready-made models in `assets/models/animal` and `human`. `roblox`
and `minecraft` build blocky worlds, and only cast models from `blocky`, their own folder or newly
generated blocky ones, so the look never mixes. Any style can have people and animals together.

## Layout

```
src/
  core/        harness (state machine), agent contract, job store, queue, types
  agents/      scriptWriter, contentValidator, modelDirector, videoGenerator,
               audioGenerator, videoQA, platformPackager (instagram + youtube)
  services/    assetStore (S3 SigV4 / local), modelLibrary, modelGenerators,
               renderers (blender / ai-video / mock), tts, ffmpeg, publishers
  policies/    platform specs + content policy (edit these, not the agents)
  llm/         Anthropic client + offline mock
blender/       make_character.py (procedural rigged people and animals), render_scene.py,
               acting.py (several actions per scene), shots.py (camera), effects.py, weather.py,
               events.py, objects.py, fxkit.py (rain, fire, explosions, rainbow, objects…),
               interact.py (looking, pointing, giving, coming and going),
               gait.py (steps that match the speed, feet that stay where they are put),
               giants.py (who is far too big for the stage, and the low camera that shows it),
               faces.py (blinking, a mouth that follows the words, eyes for animals that have none, pupils that look at the story or the camera)
```

## Notes and caveats

- **Original characters only.** "Roblox-style" and "Minecraft-style" here mean the blocky
  art style. Using the games' actual characters or branding risks copyright strikes, and
  the validator blocks it.
- **AI disclosure.** Both platforms require labelling realistic synthetic media. Captions
  include a disclosure line, and the YouTube upload sets `containsSyntheticMedia`.
- **Platform limits** in `src/policies/platformGuidelines.ts` are conservative defaults.
  Re-check them against current Instagram/YouTube docs before going live.
- **YouTube API projects** that haven't passed Google's audit can only upload as private.
  **Instagram** needs a Business/Creator account with `instagram_content_publish`.
- `npm test` runs the unit tests (`test/`), `npm run typecheck` checks the types.
- The Blender scripts target 4.x (tested on 4.5). After changing them, run `npm run blender:smoke` to render
  every set into a contact sheet, and `npm run blender:smoke -- --timing` to check the render-time budget.
  The target is 45 minutes for a 45 s video (`RENDER_BUDGET_MINUTES`).
  Sets live in `blender/sets.py`; their names and descriptions in `src/policies/sceneSettings.ts`.
- **Actions and shots.** In a script, each character has a list of `actions` per scene, played one after the
  other (`blender/acting.py`), and each scene has 1–3 `shots` (wide, medium, close-up; `blender/shots.py`).
  An action can start on a word of the narration: `{ "do": "point", "at": "rainbow" }`.
  Scenes without shots get a simple plan from `src/policies/shots.ts`. Older scripts still render.
- **Script rules.** The video ends with a spoken invitation to follow, whoever is in three or more scenes does something
  and is seen from near, and the narration only names what is shown. The reviewer sends the first two drafts back for wrong
  facts, exaggerated sizes and things that aren't shown; after that only the platforms' rules can stop a video
  (`src/agents/scriptWriter.ts`, `contentValidator.ts`).
- **Pictures that fit the words.** `src/policies/story.ts` compares every scene with its narration: what somebody is said to do
  is done, food and animals that are named are there, a card shows what its label says, the topic is seen within 2 seconds,
  and nobody leaves when the next scene is in the same place. The model is asked once to correct it; then everything but a
  missing animal is mended if there is room for it. The word lists are English; in other languages only the opening and who leaves are checked.
  A wide shot longer than 5 s gets a nearer one in between, unless something would be missed (`break_up` in `blender/shots.py`).
- **Food and tables.** `stir` cooks at a stove, `set-table` puts plates on a table and `eat` with a `show` really eats it, with a
  fork from a plate or out of the hand. Furniture and tools come by themselves (`blender/tables.py`, `blender/food.py`).
- **Moods.** `"moods": { "Mia": "happy" }` changes the brows and the mouth: friendly, happy, surprised, worried, sad, angry or
  serious (`src/policies/moods.ts`, `MOODS` in `blender/faces.py`). Without one they are friendly.
- **Voice first.** The narration is recorded before rendering (`VOICING`). Its length decides how long each scene
  is, so a video can come out a bit longer or shorter than `--duration`. Takes are kept in `data/work/<jobId>/voice/`
  and reused on a retry.
- **Effects.** A scene can have up to 3 `effects`, each starting on a word: weather (rain, snow, lightning, leaves, fog),
  fire, fireflies, a shooting star, bubbles, confetti, a rainbow, a light-beam, sparkles, an arrow, a question-mark, an
  object or a picture; big events (explosion, fireworks, volcano, meteor, earthquake, tornado); light and magic (aurora,
  sun-rays, giant-sun, portal, electricity, smoke-puff); and splash, sound-waves or a shower of any object. Their names and what the script-writer reads are in `src/policies/effects.ts`; how they're built
  in `blender/effects.py`, `weather.py` and `events.py`, the 36 objects in `objects.py` and `food.py`, and the tools for glows, glass and particles
  in `fxkit.py`. Weather also changes the light of the whole set. A close-up in which an effect would be out of view
  becomes a wide shot. When a script asks for an effect that doesn't exist, the model gets one chance to correct it; after
  that the closest one is used, or none, and the video goes on (`src/policies/effectRepair.ts`). `wishes` lists what was
  asked for and is missing, the most wanted first (`data/effect-wishes.json`).
- **Interaction.** An action can be aimed: `{ "do": "talk", "to": "Pip" }`, `{ "do": "point", "to": "effect" }`,
  `{ "do": "give", "to": "Pip", "show": "coin" }`. Who has nothing else to do looks at the speaker and at new effects
  (`blender/interact.py`).
- **Giants.** Somebody far too big for the stage, such as most dinosaurs, keeps the real size and stands behind it among
  the trees, filmed from close to the ground, so the size next to a person is right (`blender/giants.py`). Trees and cars
  in its way are left out. It only walks the way it looks; without a movement of its own for it, it grazes, looks around
  and nods with its neck. Its medium shot shows it from the chest up, and effects `on` it are as far away as it is. Indoors, in the cave, the sky, the ocean and under water there
  is no room for that, and everybody is made smaller instead.
- **Bow and arrow.** `{ "do": "shoot", "to": "Pip" }` (or `"left"` / `"right"`, out of the picture) takes an arrow, draws
  and shoots; bow, quiver and arrow come by themselves. It needs 4–5 s. The archer stands further back than the others,
  and the arrow always lands in the ground beside a character, never in one. People with fingers get the full movement,
  blocky ones and robots a simpler one; animals can't shoot (`blender/archery.py`; the props and the eagle are built by
  `blender/build_bow.py` and `blender/build_eagle.py`).
- **Cliff and giant sun.** They're independent. `cliff` is a place for any time of day; its rock is built after everybody has
  moved, so the ledge is under their feet: narrow for one character who stays, wide for groups and for who walks
  (`blender/cliff.py`). `giant-sun` is an effect for open places at sunset (not the forest, city, farm, alien planet, or under
  a roof); it also changes the sky and the light, and stays while the place does (`blender/giantsun.py`). Both look different in every
  style. The blocky eagles come from `blender/build_blocky_eagle.py`.
- **Steps and hands.** Whoever walks or runs moves exactly as fast as their steps take them, so feet don't slide; with
  little room the steps get slower and smaller (`blender/gait.py`, `Act.set_out` in `render_scene.py`). Fingers move in
  every movement, and point or hold something when the story says so (`blender/motions.py`).
- **Connected scenes.** `{ "do": "walk", "to": "right" }` as the last action leaves the scene; in the next place the
  character comes in from the left. Characters keep their side, the same place always looks the same, and rain or a
  rainbow lasts while the place doesn't change (`src/policies/continuity.ts`).
- The Blender scripts have not been run in CI. Expect to tune them on your
  machine (camera framing, lighting, the EEVEE engine name).
