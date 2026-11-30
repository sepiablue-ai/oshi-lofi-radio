@echo off
rem Copy this file to local_settings.bat and edit it for your PC.
rem local_settings.bat is ignored by git.

rem Folder that contains ComfyUI\main.py (required to start ComfyUI from start_oshi_lofi.bat).
rem ComfyUI's python is searched in .venv\Scripts, python_embeded, venv\Scripts.
set "OSHI_COMFY_DIR=C:\ComfyUI_windows_portable"

rem Optional: explicit python.exe for ComfyUI.
rem set "OSHI_COMFY_PYTHON=C:\ComfyUI_windows_portable\python_embeded\python.exe"

rem ComfyUI port / GPU index used by the launcher.
set "OSHI_COMFY_PORT=8195"
set "OSHI_GPU_INDEX=0"

rem Optional: external Real-ESRGAN video upscale script (for "realesr-animevideov3-x2").
rem set "OSHI_REALESRGAN_SCRIPT=C:\tools\upscale-video-realesrgan\scripts\upscale_video.py"
