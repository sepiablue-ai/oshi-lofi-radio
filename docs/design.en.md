# Endless lo-fi work video generator for your favorite character — design

[日本語](design.md) | English

This document describes how the current code (`backend/`, `frontend/`) behaves.

## 1. Overview

### 1.1 Concept
A web application that, like a lo-fi "study with me" stream, keeps **generating and playing videos of your own favorite 2D character entirely on your local PC**.

### 1.2 Background and the problems it solves
* **Avoiding 3D conversion**: turning a 2D character into a 3D model easily loses the delicate charm and style of the original drawing. Feeding the 2D illustration directly to image and video generation models keeps its look while adding natural motion.
* **Never getting boring**: instead of a fixed loop, the next song and new cuts are generated while a song plays, and each goes on screen as soon as it is ready, which gives a feeling of "spending time together".

---

## 2. System architecture

To dedicate the GPU (VRAM) to one generation at a time, the **playback frontend** and the **serial generation backend (orchestrator)** are separate.

```text
+-------------------------------------------------------------------+
|                        Frontend (Player UI)                       |
|  - Crossfades between the cuts on screen (3) every 30 s           |
|  - BGM playback (fades out over the last 3 s, then next song)     |
|  - Playback modes, favorites, Pomodoro, settings drawer           |
+---------------------------------+---------------------------------+
                                  | HTTP / WebSocket (127.0.0.1)
+---------------------------------v---------------------------------+
|                 Backend (Orchestrator & API Server)               |
|  - Scene now playing (Slot A) and next song's scene (Slot B)      |
|  - Video pool (cuts on screen): one new cut per song              |
|  - Combining prompt parts (time of day, cut, song)                |
|  - Runs generation tasks strictly one at a time (VRAM lock)       |
+---------+-----------------------+-----------------------+---------+
          | separate subprocesses |                       |
          v                       v                       v
+-------------------+   +-------------------+   +-------------------+
|  gen_image.py     |   |  gen_video.py     |   |  gen_audio.py     |
|   (P-H3-Image)    |   |  (pi-H3 / fl2va)  |   |      (YuE2)       |
| keyframe from ref |   | first = last frame|   | ~3 min BGM        |
+-------------------+   +-------------------+   +-------------------+
          \_______________________|_______________________/
                                  v
                    ComfyUI (HTTP API, single GPU)
```

### 2.1 Technology stack
* **Frontend**: TypeScript + Vite + React (the build is served by the backend)
* **Backend**: Python 3.10+ / FastAPI / Uvicorn
* **Launch**: `start_oshi_lofi.bat` → `backend/launcher.py` starts ComfyUI (`--disable-pinned-memory`) and the app, and on exit stops only the ComfyUI it started itself
* **Models** (through ComfyUI):
  * **Keyframe**: `P-H3-Image` (INT8, edit generation with the character image as reference, generated directly at 1216×832, 8 steps)
  * **Loop video**: `pi-H3` 2-step (MiniMax H3 `fl2va` + pi-Flow adapter, `BlockSparseAttention`, VAE decode, 124 frames at 24 fps)
  * **BGM**: `YuE2` (INT8, writes an ABC score first and then renders it; instrumental by default, English vocals optional)
* **Media**: FFmpeg / ffprobe (mock video and audio, reading audio length)
* **Execution modes**: `comfyui` (real generation, the first-run default with the Windows launcher), `mock` (CPU-generated placeholders, the default when running the backend directly), `command` (your own commands)

---

## 3. Generation pipeline and VRAM management

### 3.1 Seamless loop videos
With `ref2va` the first and last frames do not match and the loop jumps, so videos are made in two stages.

1. **Keyframe (`P-H3-Image`)**: one keyframe is made from the character image and the scene prompt (time of day, location, props, pose, ...). Both eyes are open (a first frame with closed eyes broke the eyes in the video).
2. **Loop video (`pi-H3` / `fl2va`)**: an about 5-second (124-frame) video is made with the keyframe as **both the first and the last frame**. Since they are identical, the loop has no seam. The video prompt asks for closed lips (no talking) and for the gaze of the first frame to be kept.
3. **BGM (`YuE2`)**: a chill BGM of about 3 minutes is made from the genre, instruments, rhythm, tempo and major/minor drawn for the song (200 s requested by default; the actual length varies per song, roughly 160–210 s). The BGM is kept as the FLAC file ComfyUI writes.

### 3.2 Serial execution
Loading image, video and music models into VRAM at the same time does not fit, so generation always runs one task at a time.

* The orchestrator holds a VRAM lock, so only one generation task runs at once.
* Each worker starts as its own Python subprocess and exits when done.
* While the same model is used repeatedly (e.g. the keyframes of one scene), it stays loaded in ComfyUI; after the last use it is released with ComfyUI's `/free`.
* When generation is stopped (the Stop button, switching to a mode that does not use the GPU, quitting), the worker is stopped, ComfyUI's queue is cleared and the running prompt is interrupted.

### 3.3 What one generation makes
One generation makes **exactly the next song (BGM) and one video**. Several cuts are never made at once: a 124-frame video takes about 96 s, and within one song (about 3 min) there is time for the BGM and one video only ([generation_profile.en.md](generation_profile.en.md)).

* **Order**: BGM → keyframe → video. If an existing cut can carry over, the scene is saved and can play as soon as its BGM is ready. The new video replaces a cut on screen as soon as it is ready.
* **Drawn again for every song**: season, weather and the music parts per song; location, decor, props, framing, pose and motion per new cut. Nothing is kept fixed over several songs. Season, weather and music avoid the previous song's parts; location, decor, framing and pose avoid those of the other cuts still on screen.
* **Scene folder**: the BGM, the new cut, and the newest cuts of the previous song that are shown with it (hard links, or copies if linking fails). Videos are stored oldest first as `loop_01.mp4`, `loop_02.mp4`, ... Replaying a saved scene shows the cuts that were on screen with its song.
* **When no cut can carry over**: the scene is saved after its new video is ready. This applies on first launch with no saved scenes and when the number of cuts is set to one.

---

## 4. Playback control

### 4.1 Scenes and the video pool
The backend holds the "scene now playing" (`Slot A`) and the "next song's scene" (`Slot B`). Separately, the cuts on screen (`video_loop_variants`, default 3) are handled as the **video pool**.

* When a new cut is ready, it replaces the oldest cut in the pool right away (even mid-song). While the pool has fewer cuts than the setting, the cut is added instead. The browser is notified over WebSocket.
* When the next song starts, the pool is not reset to that scene's cuts; it keeps the newest cuts.
* The player loops the video and every 30 seconds crossfades to the next cut over 1.5 s. A swapped-in cut is shown at once, and the 30-second rotation continues from it.

### 4.2 Changing songs
* The BGM fades out over the last 3 seconds of the song (`fade_out_lead_sec`) and the next song's scene starts.
* When a scene can play ahead of its new video, the new cut is added to its record (`files.videos` and `cut_parts`) once the video is ready. This keeps the record and files in sync if generation stops midway.
* No other extra cuts are made; the GPU waits until the song ends. When the song changes, generation of the following song starts.
* With several tabs open, one song end advances only once (the client tells the server which song ended).

### 4.3 When generation falls behind
* If the next song is not ready when a song ends, a song not played yet in this session is picked at random from the saved scenes (generated and favorites). The video keeps the newest cuts.
* With no saved scenes, the same song repeats with a fade-in.

### 4.4 Startup and shutdown
* At startup, folders of generations stopped midway (no `scene_meta.json`) are deleted. Playback then starts from the newest saved scene of the current time of day, and the next generation adds one new cut to its cuts. With no scenes at all, the app waits until the first scene (BGM + one video) is ready.
* Generation runs only while a browser tab is open. It stops 60 seconds after the last tab closes and resumes when a tab opens again.
* The power button in the UI quits the app. If the launcher started ComfyUI, it is stopped too; a ComfyUI that was already running is left running and only its VRAM is freed.

### 4.5 Playback interface
* The interface supports Japanese and English. It uses the browser's preferred language on first use and saves manual selections in the browser.
* While BGM plays with both the drawer and the prompt panel closed, the top and bottom controls fade out completely after 3.2 seconds of inactivity. Moving the mouse or pressing on the screen brings them back.
* Progress and remaining time are estimates based on each generation stage's expected duration and elapsed time.

---

## 5. Scenes and prompts

### 5.1 Time of day
The time of day comes from the OS clock (or a manual choice in the settings) and changes the light and mood.

| Time of day | Hours | Light and mood |
| :--- | :--- | :--- |
| **Morning** | 05:00 - 10:59 | warm golden morning rim light, soft pastel highlights |
| **Daytime** | 11:00 - 16:59 | crisp natural daylight, balanced soft shadows |
| **Evening** | 17:00 - 19:59 | golden hour orange backlight, rich warm tones |
| **Night** | 20:00 - 04:59 | amber lamp light, deep indigo shadows |

Unless the genre part says otherwise, major or minor is chosen with a per-time-of-day chance (minor: morning 20% / daytime 35% / evening 55% / night 60%).

### 5.2 Prompt parts
Scenes are built from the parts in `assets/prompts/*.md` (format: [assets/prompts/README.en.md](../assets/prompts/README.en.md)).

| Drawn per | Axes |
| :--- | :--- |
| song (look) | season, weather |
| new cut | location, decor, props (1–2), pose, framing, motion |
| song (music) | genre (tempo, major/minor), lead instrument, backing, rhythm |

Music parts are drawn again for every song too, avoiding the previous song's parts. The score (key, chord progression, melody, rhythm) is also randomized per song.

### 5.3 Notes on video prompts
* No floating or falling motions (leaves, petals, clouds, rain, snow, twinkling stars) and no glittering light (they turned into leaves flying around indoors, dark smudges in the sky and sparkling spots).
* The gaze is not fixed; it stays as in the first frame. No large motions.

---

## 6. Extras

1. **Favorites**: copies the current scene (keyframes, videos, BGM, prompts) to `data/favorites/`. The "favorites only" mode plays only those, in order.
2. **Saved scenes at random**: plays scenes made so far at random without the GPU. The Stop button during generation switches to this mode.
3. **Pomodoro timer**: work 10 / 25 / 50 min + break 5 min. During a break, scenes with a break pose are made first. Work time is accumulated on the server.

The earlier "unlock" idea (more desk props as work time grows) was replaced by drawing props from the markdown parts every time, so it no longer exists (`unlocked_items` in `scene_meta.json` is kept for compatibility and holds the prop IDs).

---

## 7. Data and folders

### 7.1 Folder layout
```text
oshi-lofi-radio/
├── frontend/                 # React + Vite player UI
├── backend/
│   ├── main.py               # FastAPI server (API, WebSocket, serving the UI)
│   ├── launcher.py           # starts and stops ComfyUI and the app together
│   ├── orchestrator.py       # playback, video pool, serial generation pipeline
│   ├── prompt_builder.py     # builds prompts from the time of day and pose
│   ├── prompt_parts.py       # loads and draws the parts in assets/prompts/*.md
│   ├── storage.py            # scenes, favorites and state on disk
│   └── workers/
│       ├── gen_image.py      # P-H3-Image (keyframes)
│       ├── gen_video.py      # pi-H3 fl2va (5-second loop videos)
│       └── gen_audio.py      # YuE2 (BGM)
├── assets/
│   ├── prompts/              # prompt parts (markdown)
│   ├── character/            # your character images (bring your own)
│   └── presets/              # optional preset scenes
└── data/
    ├── buffer/               # generated scenes (never deleted automatically)
    ├── favorites/            # scenes saved as favorites
    └── user_state.json       # playback mode, settings, total work time
```

### 7.2 Scene folder
A scene is one folder, `data/buffer/<scene_id>/`.

| File | Contents |
| :--- | :--- |
| `keyframe.png`, `keyframe_02.png`, `keyframe_03.png` | keyframe of each cut (`keyframe.png` is the scene's poster) |
| `loop_01.mp4` – `loop_03.mp4` | Loop video (about 5 s) of each cut |
| `bgm.flac` | the song's BGM |
| `scene_meta.json` | scene metadata (written once the first cut and the BGM are done) |

### 7.3 Scene metadata (`scene_meta.json`)
```json
{
  "scene_id": "20261130_171518_morning_turning_pages",
  "created_at": "2026-11-30T17:15:18+09:00",
  "time_slot": "morning",
  "action": "turning_pages",
  "unlocked_items": ["macarons", "warm_desk_lamp"],
  "prompts": {
    "image": "2D anime girl preserving the exact reference character design ...",
    "video": "keeps the same gaze and pose as in the first frame ...",
    "audio": "bossa nova lounge, gentle syncopated groove, mellow grand piano ..."
  },
  "files": {
    "keyframe": "keyframe.png",
    "videos": ["loop_01.mp4", "loop_02.mp4", "loop_03.mp4"],
    "audio": "bgm.flac"
  },
  "audio_duration_sec": 203.12,
  "is_favorite": false,
  "source": "buffer",
  "action_label": "(display name of the pose, season, weather and location, in Japanese)",
  "time_slot_label": "朝 (Morning)",
  "is_break_scene": false,
  "is_rare": false,
  "scene_parts": {
    "season": "summer", "weather": "clear",
    "music_genre": "bossa_nova", "music_lead": "grand_piano",
    "music_backing": "string_section", "music_rhythm": "finger_snaps"
  },
  "cut_parts": [
    {"location": "bed_lap_desk", "decor": "plant_shelf", "prop1": "small_radio",
     "pose": "writing_notebook", "framing": "wide_room", "motion": "hair_sway"},
    {"location": "kitchen_counter", "decor": "woven_tapestry", "prop1": "iced_drink",
     "pose": "planner_stickers", "framing": "three_quarter", "motion": "hair_sway"},
    {"location": "study_desk", "decor": "bookshelf", "prop1": "macarons", "prop2": "warm_desk_lamp",
     "pose": "turning_pages", "framing": "over_table", "motion": "hair_sway"}
  ],
  "parts_summary": "(display names of season, weather and location)",
  "character": "(character image file name without extension)"
}
```

`files.videos` and `cut_parts` are oldest first. The last one is the cut made with this song; the ones before it were carried over from the previous song. The season and weather in `scene_parts` are those of the cut made with this song.

### 7.4 Storage
* Scenes in `data/buffer/` are never deleted automatically (the random replay mode uses them). Delete them by hand if disk space runs low.
* Cuts carried over from the previous song are hard links, so the same video is not stored twice.
* Results are moved out of ComfyUI's output folder; no copy is left there.
* Folders of generations stopped before their BGM was saved (no `scene_meta.json` yet) are deleted at startup and when generation is stopped. A generation stopped after its BGM stays as a scene with that song and the cuts carried over from the previous song.

---

## 8. Status

* **Implemented**: serial subprocess generation (mock / comfyui / command), video pool (one new video per song), song changes and fallback, time of day, markdown prompt parts, favorites and random replay of saved scenes, Pomodoro, launcher and quitting from the UI, stopping generation when the tab is closed.
* **Not implemented**: a desktop app (Tauri etc.), multiple GPUs (not assumed, since this is meant for distribution).
