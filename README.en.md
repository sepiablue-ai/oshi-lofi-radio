# Oshi Lo-Fi Radio — an endless lo-fi work video generator for your favorite character

[日本語](README.md) | English

Give it one 2D illustration of your favorite character ("oshi") and it keeps generating and playing lo-fi work videos **entirely on your own PC**.
While one song plays, ComfyUI makes the next song (BGM) and new cuts (keyframe image → 3-second loop video) in the background, and each one goes on screen as soon as it is ready.

See [docs/design.en.md](docs/design.en.md) for the design and behavior, and [docs/generation_profile.en.md](docs/generation_profile.en.md) for measured generation times.

## Features

- **A pool of three cuts**: the screen holds three 3-second loop videos and moves to the next cut every 30 seconds (10 loops) with a 1.5-second crossfade. A newly generated cut replaces the oldest one right away, even in the middle of a song.
- **Generation ahead, one song at a time**: while a song plays, the next song's BGM (`YuE2`) and one new cut are generated. The BGM fades out over the last 3 seconds of the song and the next song starts. The video pool carries on across songs.
- **Rooms that carry on**: while the time of day and the character stay the same, the "room" (season and weather) is kept and only one new cut is made per song. Once all three cuts have been replaced, or when the time of day or the character changes, three cuts are made for a new room. A new room starts playing as soon as its first video and its BGM are done; the other two cuts are swapped in as they finish.
- **When generation falls behind**: if the next song is not ready when a song ends, a random saved scene's song plays instead (the video keeps the newest cuts). With no saved scenes, the same song repeats.
- **Serial subprocess workers**: `gen_image.py` (`P-H3-Image`), `gen_video.py` (`pi-H3 / fl2va`, with the same first and last frame) and `gen_audio.py` (`YuE2`) each run as their own subprocess, one at a time, so they never compete for VRAM.
- **Time of day**: following the OS clock (morning 5–10, daytime 11–16, evening 17–19, night 20–4) or a manual choice, the light, the mood and the major/minor tendency of the music change.
- **Scenes built from parts**: location, decor, props, pose, framing, motion, music genre and instruments are drawn from `assets/prompts/*.md` and combined. Add or remove parts by editing the markdown ([assets/prompts/README.en.md](assets/prompts/README.en.md)).
- **Extras**:
  - Save the current scene as a favorite with one click, and play favorites only
  - Replay saved scenes at random without the GPU (saves power)
  - Pomodoro timer (work 10 / 25 / 50 min, break 5 min); during a break, scenes with a break pose are made first
  - Upload the character's reference image (i2i reference)
- **CPU mock mode (default)**: without a GPU or models, every feature can be tried with placeholder images and videos made by Pillow and FFmpeg, and BGM synthesized in Python.

## Folder layout

| Path | In git | Contents |
|---|---|---|
| `backend/` | yes | FastAPI server, generation orchestrator, workers (image, video, BGM) |
| `frontend/` | yes | React + Vite UI (`node_modules/` and `dist/` are not tracked) |
| `assets/prompts/` | yes | Prompt parts (markdown) combined into scenes and songs |
| `assets/character/` | no | Your character's reference images (bring your own) |
| `assets/presets/` | no | Optional preset scenes (none are created at startup) |
| `docs/` | yes | Design document and measured generation times |
| `tests/` | yes | Tests that run on the CPU only |
| `start_oshi_lofi.bat` / `local_settings.example.bat` | yes | Launcher and a sample of per-PC settings |
| `local_settings.bat` | no | Per-PC settings (copy it from the sample) |
| `data/` | no | Generated scenes (`buffer/`), favorites (`favorites/`), app state (`user_state.json`) |
| `tmp/` | no | Scratch files for experiments |
| `.venv/` | no | Python virtual environment |

Generated scenes stay in `data/buffer/` and are never deleted automatically (the random replay mode uses them). Delete the folders of scenes you do not need if disk space runs low.

## Requirements

| Item | Details |
|---|---|
| OS | Windows 10 / 11 (the launcher is a Windows batch file) |
| Python | 3.10 or later (tested with 3.10.6) |
| Node.js | Used to build the frontend (tested with Node.js 24 / Vite 6 / React 19) |
| FFmpeg | `ffmpeg` and `ffprobe` on PATH (mock video/audio, reading audio length) |
| GPU (real generation) | Tested on an RTX 4070 12GB. ComfyUI runs on a single GPU |

## Setup

### 1. The app

```powershell
git clone https://github.com/sepiablue-ai/oshi-lofi-radio.git
```

```powershell
cd oshi-lofi-radio
```

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
cd frontend; npm install; npm run build; cd ..
```

CPU mock mode works at this point (see "Run without ComfyUI").

### 2. ComfyUI for real generation (optional)

Real generation needs a ComfyUI with the following nodes and models.

**Nodes**

| Node | Provided by |
|---|---|
| `MiniMaxH3SigmaShift` / `MiniMaxH3ImageToVideo` / `PH3ImageConditioning` | ComfyUI core (`comfy_extras/nodes_minimax_h3.py`) |
| `BlockSparseAttention` | ComfyUI core (`comfy_extras/nodes_sparse_attention.py`) |
| `EmptyYuE2LatentAudio` / `YuE2GenerateABC` / `YuE2GenerateMusic` | ComfyUI core (`comfy_extras/nodes_yue2.py`) |
| `Load LakonLab Adapter` / `pi-Flow Scheduler` | [Lakonik/ComfyUI-piFlow](https://github.com/Lakonik/ComfyUI-piFlow) (tested with 1.4.0) |

Tested with ComfyUI core `dba377b9` (2026-11-10).

**Models** (under `ComfyUI/models/`)

| Use | File | Folder |
|---|---|---|
| Keyframe image | `p-h3-image_int8_convrot.safetensors` | `diffusion_models` |
| | `p-h3-image_text_encoder_int8_convrot.safetensors` | `text_encoders` |
| | `p-h3-image_vae_int8_convrot.safetensors` | `vae` |
| 3-second loop video | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `diffusion_models` |
| | `pi_h3_2step_adapter.safetensors` | `loras` |
| | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders` |
| | `minimax_h3_video_vae_int8_convrot.safetensors` | `vae` |
| BGM | `yue2_3b_int8_convrot.safetensors` | `checkpoints` |
| Video upscale (optional) | `RealESRGAN_x2plus.pth` | `upscale_models` |

By default videos are 1216×832, 3 seconds (73 frames at 24 fps). Upscaling is off by default.

### 3. Per-PC settings

Copy `local_settings.example.bat` to `local_settings.bat` and set the ComfyUI folder (the folder one level above `ComfyUI\main.py`). `local_settings.bat` is not tracked by git.

```bat
set "OSHI_COMFY_DIR=C:\ComfyUI_windows_portable"
```

ComfyUI's Python is looked up in `.venv\Scripts\python.exe`, `python_embeded\python.exe` and `venv\Scripts\python.exe`, in that order. Set `OSHI_COMFY_PYTHON` if it lives elsewhere.

| Variable | Default | Meaning |
|---|---|---|
| `OSHI_COMFY_DIR` | none | ComfyUI folder (needed when the launcher starts ComfyUI) |
| `OSHI_COMFY_PYTHON` | auto-detected | `python.exe` that runs ComfyUI |
| `OSHI_COMFY_PORT` | `8195` | ComfyUI port |
| `OSHI_GPU_INDEX` | `0` | `CUDA_VISIBLE_DEVICES` given to ComfyUI |
| `OSHI_COMFYUI_OUTPUT_DIR` | `OSHI_COMFY_DIR\ComfyUI\output` | ComfyUI output folder the results are moved from directly (otherwise they are fetched through the API) |
| `OSHI_REALESRGAN_SCRIPT` | none | External script for the "realesr-animevideov3 (2x)" upscale (no upscaling when unset) |

### 4. Your character's reference image

No reference image is included. Upload one from the settings drawer, or put an image (png / jpg / webp) in `assets/character/`.

## Usage (starting and quitting)

### Start

1. Double-click `start_oshi_lofi.bat`. A console window opens and starts ComfyUI and the app. If ComfyUI is already running on the configured port, that instance is used. If ComfyUI is not running and `OSHI_COMFY_DIR` is not set, the launcher stops with an error (for the mock mode only, follow "Run without ComfyUI").
2. When startup finishes, `http://127.0.0.1:8000` opens in your browser. Press 「再生して作業をはじめる」 (Play and start working).
3. For real generation, open the gear button at the bottom right (settings and character image) and set 「生成エンジンモード」 (generation engine mode) to 「ローカルComfyUI GPU生成」 (local ComfyUI GPU generation). The default is the CPU mock.

At startup the app plays the newest saved scene of the current time of day and keeps building on its room. With no saved scenes, playback starts once the first scene (first cut + BGM) is ready.

`start_oshi_lofi.bat` accepts these options: `--no-browser`, `--comfy-dir <folder>`, `--comfy-port <port>`, `--gpu-index <index>`, `--app-port <port>`, `--comfy-wait-sec <seconds>`. The launcher starts ComfyUI with `--disable-pinned-memory`.

### Playback modes (top left)

| Mode (UI label) | Behavior |
|---|---|
| 新しく生成（GPU） — generate new | Keeps generating the next song and new cuts while music plays |
| 保存済みをランダム（GPUなし） — saved, at random | Plays the scenes made so far at random. The GPU is not used |
| お気に入りだけ — favorites only | Plays the scenes saved with the heart, in order. The GPU is not used |

While generating, a 「止める」 (Stop) button appears at the top right. It switches to the random replay mode, stops generation and frees VRAM. To resume, choose 「新しく生成（GPU）」 at the top left.

### Settings drawer (gear at the bottom right)

You can change the character image, the time of day (auto / morning / daytime / evening / night), the generation engine mode (`mock` / `comfyui` / `command`), the video resolution, BGM vocals (instrumental / English vocals), the song length (90 / 180 / 200 / 240 s, default 200 s) and the number of cuts (1–3, default 3), the video upscaler, the commands for `command` mode, automatic generation ahead on/off, and manual start/stop of generation. Settings are saved in `data/user_state.json`.

YuE2 songs do not match the requested length exactly and vary from song to song (roughly 160–210 s for 200 s).

### Quit

- Press the **power button (quit the app)** at the bottom right. The app and the ComfyUI started by `start_oshi_lofi.bat` exit, and the console window closes. If ComfyUI was already running before, it is left running and only its VRAM is freed.
- You can also press **Ctrl+C** in the console window.
- Closing the browser tab does not quit the app. However, generation stops 60 seconds after the last tab closes (it resumes when you open the page again).

## Run without ComfyUI (CPU mock mode)

Start only the backend (it also serves the built frontend).

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

To use the frontend dev server, run `npm run dev` in `frontend`. It starts at `http://127.0.0.1:5173` and proxies `/api`, `/media` and `/ws` to `127.0.0.1:8000`.

## Generate with your own commands (`command` mode)

Set the generation engine mode to `command` in the settings drawer (or in `data/user_state.json`) and set a command template for each worker.

Available placeholders:
- **Image (`image_command`)**: `{prompt}`, `{reference}`, `{output}`, `{width}`, `{height}`, `{time_slot}`, `{action}`
- **Video (`video_command`)**: `{first_frame}`, `{last_frame}`, `{prompt}`, `{output}`, `{duration}`, `{fps}`, `{variant}`
- **BGM (`audio_command`)**: `{prompt}`, `{output}`, `{duration}`, `{time_slot}` (`{output}` is `bgm.flac`)

## Tests (CPU only)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## License

[MIT License](LICENSE). Models, ComfyUI and custom nodes are subject to their own licenses.
