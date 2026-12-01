# Oshi Lo-Fi Radio — an endless lo-fi work video generator for your favorite character

[日本語](README.md) | English

Give it one 2D illustration of your favorite character ("oshi") and it keeps generating and playing lo-fi work videos **entirely on your own PC**.
While one song plays, ComfyUI makes the next song (BGM) and new cuts (keyframe image → 5-second loop video) in the background, and each one goes on screen as soon as it is ready.

See [docs/design.en.md](docs/design.en.md) for the design and behavior, and [docs/generation_profile.en.md](docs/generation_profile.en.md) for measured generation times.

## Demo video

https://github.com/user-attachments/assets/1c2f3b95-67ee-4695-9913-a065ec23e22c

## Setup on Windows (ComfyUI GPU generation)

### Requirements

| Item | Details |
|---|---|
| OS | Windows 10 / 11 (the launcher is a Windows batch file) |
| Git | Used to clone this repository and install ComfyUI-piFlow |
| Python | 3.10 or later (tested with 3.10.6) |
| Node.js | Used to build the frontend (tested with Node.js 24 / Vite 6 / React 19) |
| FFmpeg | `ffmpeg` and `ffprobe` on PATH (BGM conversion and reading audio duration) |
| GPU (real generation) | Tested on an RTX 4070 12GB. ComfyUI runs on a single GPU |

### 1. Set up ComfyUI and the models

If you are new to ComfyUI, download and extract the Windows Portable build for your GPU. You can also use an existing installation. [Official ComfyUI installation guide](https://docs.comfy.org/installation/comfyui_portable_windows)

Install ComfyUI-piFlow in `ComfyUI/custom_nodes/` and make sure you have the nodes and model files listed below. [ComfyUI-piFlow installation instructions](https://github.com/Lakonik/ComfyUI-piFlow#installation)

**Nodes**

| Node | Provided by |
|---|---|
| `MiniMaxH3SigmaShift` / `MiniMaxH3ImageToVideo` / `PH3ImageConditioning` | ComfyUI core (`comfy_extras/nodes_minimax_h3.py`) |
| `BlockSparseAttention` | ComfyUI core (`comfy_extras/nodes_sparse_attention.py`) |
| `EmptyYuE2LatentAudio` / `YuE2GenerateABC` / `YuE2GenerateMusic` | ComfyUI core (`comfy_extras/nodes_yue2.py`) |
| `Load LakonLab Adapter` / `pi-Flow Scheduler` | [Lakonik/ComfyUI-piFlow](https://github.com/Lakonik/ComfyUI-piFlow) (tested with 1.4.0) |

Tested with ComfyUI core commit `dba377b9` (2026-11-10). [Tested commit](https://github.com/Comfy-Org/ComfyUI/commit/dba377b9)

**Models**

Use the links to download the required models and put each file in the specified folder under `ComfyUI/models/`.

| Use | File | Folder |
|---|---|---|
| Keyframe image | [`p-h3-image_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/diffusion_models/p-h3-image_int8_convrot.safetensors) | `diffusion_models` |
| | [`p-h3-image_text_encoder_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/text_encoders/p-h3-image_text_encoder_int8_convrot.safetensors) | `text_encoders` |
| | [`p-h3-image_vae_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/vae/p-h3-image_vae_int8_convrot.safetensors) | `vae` |
| 5-second loop video | [`minimax_h3_fl2va_pruned_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors) | `diffusion_models` |
| | [`pi_h3_2step_adapter.safetensors`](https://huggingface.co/Lakonik/pi-H3/tree/main/pi_h3_2step_adapter) | `loras` |
| | [`qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors) | `text_encoders` |
| | [`minimax_h3_video_vae_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_int8_convrot.safetensors) | `vae` |
| BGM | [`yue2_3b_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/YuE2/blob/main/checkpoints/yue2_3b_int8_convrot.safetensors) | `checkpoints` |
| Video upscale (optional) | `RealESRGAN_x2plus.pth` | `upscale_models` |

For the pi-H3 2-step adapter, rename the downloaded `diffusion_pytorch_model.safetensors` to `pi_h3_2step_adapter.safetensors`.

By default videos are 1216×832, about 5 seconds (124 frames at 24 fps). Videos are never shorter than 124 frames: at 73 frames, below H3's trained range (about 124-362 frames), leaves and specks of light sometimes drifted around indoors. Upscaling is off by default.

### 2. Set up the app

Run these commands in PowerShell.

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
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

### 3. Set the ComfyUI location

In File Explorer, open the `oshi-lofi-radio` folder. Make a copy of `local_settings.example.bat` in the same folder and rename the copy to `local_settings.bat`. If `local_settings.bat` already exists, use that file.

If you cannot see `.bat` at the end of the filename, turn on **File name extensions** in File Explorer before renaming it.

Open `local_settings.bat` in Notepad, edit the `OSHI_COMFY_DIR` line, and save the file. For example, if your entry point is `C:\ComfyUI_windows_portable\ComfyUI\main.py`, use the following setting.

```bat
set "OSHI_COMFY_DIR=C:\ComfyUI_windows_portable"
```

### 4. Add your character's reference image

Put the character image (PNG, JPG, or WebP) for your first generation in `assets/character/`. After launch, use the gear menu at the bottom right to add or select images.

### 5. Launch and play the first scene

1. Double-click `start_oshi_lofi.bat`. The launcher starts ComfyUI and the app. If ComfyUI is already running on the configured port, the launcher reuses it.
2. The browser opens `http://127.0.0.1:8000`. GPU generation is selected on the first launch. If you previously chose another mode, select 「ローカルComfyUI GPU生成」 (local ComfyUI GPU generation) from the gear menu at the bottom right.
3. On the first run, wait for the first cut and BGM, then click 「再生して作業をはじめる」 (play and start working). If you have saved scenes, the app resumes from the most recent one for the current time of day.

## Usage

### Playback modes (top left)

| Mode (UI label) | Behavior |
|---|---|
| 新しく生成（GPU） — generate new | Keeps generating the next song and new cuts while music plays |
| 保存済みをランダム（GPUなし） — saved, at random | Plays the scenes made so far at random. The GPU is not used |
| お気に入りだけ — favorites only | Plays the scenes saved with the heart, in order. The GPU is not used |

While generating, a 「止める」 (Stop) button appears at the top right. It switches to the random replay mode, stops generation and frees VRAM. To resume, choose 「新しく生成（GPU）」 at the top left.

### Settings drawer (gear at the bottom right)

You can change the character image, the time of day (auto / morning / daytime / evening / night), the generation engine mode, the video resolution, BGM vocals (instrumental / English vocals), the song length (90 / 180 / 200 / 240 s, default 200 s) and the number of cuts on screen (1–3, default 3), the video upscaler, automatic generation ahead on/off, and manual start/stop of generation. Settings are saved in `data/user_state.json`.

The interface is available in Japanese and English. On first use it opens in Japanese if your browser prefers Japanese, and in English otherwise. You can switch languages in the settings drawer. Your choice is saved in the browser.

YuE2 songs do not match the requested length exactly and vary from song to song (roughly 160–210 s for 200 s).

### Quit

- Press the **power button (quit the app)** at the bottom right. The app and the ComfyUI started by `start_oshi_lofi.bat` exit, and the console window closes. If ComfyUI was already running before, it is left running and only its VRAM is freed.
- You can also press **Ctrl+C** in the console window.
- Closing the browser tab does not quit the app. However, generation stops 60 seconds after the last tab closes (it resumes when you open the page again).

### Launcher settings

ComfyUI's Python is looked up in `.venv\Scripts\python.exe`, `python_embeded\python.exe` and `venv\Scripts\python.exe`, in that order. Set `OSHI_COMFY_PYTHON` if it lives elsewhere.

| Variable | Default | Meaning |
|---|---|---|
| `OSHI_COMFY_DIR` | none | ComfyUI folder (needed when the launcher starts ComfyUI) |
| `OSHI_COMFY_PYTHON` | auto-detected | `python.exe` that runs ComfyUI |
| `OSHI_COMFY_PORT` | `8195` | ComfyUI port |
| `OSHI_GPU_INDEX` | `0` | `CUDA_VISIBLE_DEVICES` given to ComfyUI |
| `OSHI_COMFYUI_OUTPUT_DIR` | `OSHI_COMFY_DIR\ComfyUI\output` | ComfyUI output folder the results are moved from directly (otherwise they are fetched through the API) |
| `OSHI_REALESRGAN_SCRIPT` | none | External script for the "realesr-animevideov3 (2x)" upscale (no upscaling when unset) |
| `OSHI_APP_HOST` | `127.0.0.1` | Address the app listens on (`0.0.0.0` lets other devices on the same LAN open it) |

If you use `OSHI_COMFY_PORT` or `--comfy-port` to select a port other than `8195`, also set `settings.comfyui_url` in `data/user_state.json` to `http://127.0.0.1:<port>`. The same applies when reusing a running ComfyUI instance.

`start_oshi_lofi.bat` accepts `--no-browser`, `--comfy-dir <folder>`, `--comfy-port <port>`, `--gpu-index <index>`, `--app-host <address>`, `--app-port <port>`, `--comfy-wait-sec <seconds>`. The launcher starts ComfyUI with `--disable-pinned-memory`.

### Watching from another device on the same LAN

Launch with **`start_oshi_lofi_lan.bat`** instead of `start_oshi_lofi.bat` (it only calls `start_oshi_lofi.bat` with `--app-host 0.0.0.0`). The console prints a line with `http://192.168.x.x:8000`; open that address in the browser of your phone or another PC.

- The app has no login. Anyone on the same LAN can operate it, including quitting it with the power button. Use it only on a network you trust, such as your home.
- ComfyUI stays on `127.0.0.1` and is not exposed to the LAN.
- If other devices cannot connect, check that Windows Firewall allows inbound connections for Python (the `python.exe` the `.venv` is based on) or for port 8000.
- A tab open on another device counts as a viewer, so generation keeps running while it is open.

## Features

- **Video pool**: the screen holds three 5-second loop videos (1–3 in the settings) and moves to the next cut every 30 seconds with a 1.5-second crossfade. A newly generated cut replaces the oldest one right away, even in the middle of a song.
- **Generation ahead, one song at a time**: while a song plays, the app makes the next BGM (`YuE2`) and then one new cut. The next song can play as soon as its BGM is ready if it can reuse an existing cut. On first launch or with one cut on screen, it waits for the new cut. The BGM fades out over the last 3 seconds before the next song starts.
- **One video per song**: within one song, only the next song (BGM) and one video are made. Season, weather, music, pose and the rest are drawn again for every song.
- **Auto-hide controls**: during playback, with the drawer and prompt panel closed, the top and bottom controls fade out completely after 3.2 seconds of inactivity. Move the mouse or tap the screen to show them again.
- **When generation falls behind**: if the next song is not ready when a song ends, a random saved scene's song plays instead (the video keeps the newest cuts). With no saved scenes, the same song repeats.
- **Serial subprocess workers**: `gen_image.py` (`P-H3-Image`), `gen_video.py` (`pi-H3 / fl2va`, with the same first and last frame) and `gen_audio.py` (`YuE2`) each run as their own subprocess, one at a time, so they never compete for VRAM.
- **Time of day**: following the OS clock (morning 5–10, daytime 11–16, evening 17–19, night 20–4) or a manual choice, the light, the mood and the major/minor tendency of the music change.
- **Scenes built from parts**: location, decor, props, pose, framing, motion, music genre and instruments are drawn from `assets/prompts/*.md` and combined. Add or remove parts by editing the markdown ([assets/prompts/README.en.md](assets/prompts/README.en.md)).
- **Extras**:
  - Save the current scene as a favorite with one click, and play favorites only
  - Replay saved scenes at random without the GPU (saves power)
  - Pomodoro timer (work 10 / 25 / 50 min, break 5 min); during a break, scenes with a break pose are made first
  - Upload the character's reference image (i2i reference)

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
| `start_oshi_lofi.bat` / `start_oshi_lofi_lan.bat` / `local_settings.example.bat` | yes | Local and LAN launchers, plus a sample of per-PC settings |
| `local_settings.bat` | no | Per-PC settings (copy it from the sample) |
| `data/` | no | Generated scenes (`buffer/`), favorites (`favorites/`), app state (`user_state.json`) |
| `tmp/` | no | Scratch files for experiments |
| `.venv/` | no | Python virtual environment |

Generated scenes stay in `data/buffer/` and are never deleted automatically (the random replay mode uses them). Delete the folders of scenes you do not need if disk space runs low.

## Tests (CPU only)

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests
```

To use the frontend dev server, run `npm.cmd run dev` in `frontend`. It starts at `http://127.0.0.1:5173` and proxies `/api`, `/media` and `/ws` to `127.0.0.1:8000`.

## License

[MIT License](LICENSE). Models, ComfyUI and custom nodes are subject to their own licenses.
