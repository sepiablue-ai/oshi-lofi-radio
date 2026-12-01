from __future__ import annotations

import argparse
import math
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

from backend.config import REALESRGAN_VIDEO_SCRIPT
from backend.workers.comfyui_client import ComfyUIClient
from backend.workers.common import cleanup_memory, ensure_parent, run_command_template


def generate_mock_loop_video(
    *,
    first_frame: Path,
    last_frame: Path,
    output_path: Path,
    duration: float,
    fps: int,
    variant: int,
) -> None:
    """Create a seamless CPU-encoded MP4 loop where frame 0 and end match smoothly."""
    ensure_parent(output_path)
    with Image.open(first_frame) as base_raw:
        base = base_raw.convert("RGB")
        width, height = base.size
        # Ensure even dimensions for yuv420p / libx264
        width -= width % 2
        height -= height % 2
        if base.size != (width, height):
            base = base.resize((width, height), Image.Resampling.LANCZOS)

    total_frames = max(12, int(round(duration * fps)))
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output_path),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for idx in range(total_frames):
            # Periodic phase in [0, 2*pi) guarantees frame[total_frames] == frame[0]
            phase = (2.0 * math.pi * idx) / total_frames
            breath = math.sin(phase)
            shimmer = 0.5 * (1.0 - math.cos(phase * (1 + (variant % 2))))

            # Subtle breathing zoom + warm lamp flicker
            brightness = 1.0 + 0.03 * breath + (0.015 if variant % 2 == 1 else 0.0) * shimmer
            frame = ImageEnhance.Brightness(base).enhance(brightness)

            # Very gentle vertical micro-bob (1-3 px) returning seamlessly to 0
            shift_y = int(round(math.sin(phase) * (2.0 + (variant % 2))))
            if shift_y != 0:
                shifted = Image.new("RGB", (width, height))
                shifted.paste(frame, (0, shift_y))
                if shift_y > 0:
                    top_strip = frame.crop((0, 0, width, shift_y))
                    shifted.paste(top_strip, (0, 0))
                else:
                    bot_strip = frame.crop((0, height + shift_y, width, height))
                    shifted.paste(bot_strip, (0, height + shift_y))
                frame = shifted

            # Ambient floating dust / starlight particles moving along closed loops
            overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay, "RGBA")
            for p in range(10):
                px_base = int(width * (0.12 + 0.075 * p))
                py_base = int(height * (0.20 + 0.055 * ((p * 3 + variant) % 8)))
                angle = phase + p * 0.7 + variant * 1.1
                px = int(px_base + math.cos(angle) * (8 + p % 5))
                py = int(py_base + math.sin(angle) * (6 + p % 4))
                alpha = int(40 + 55 * (0.5 + 0.5 * math.sin(angle)))
                r = 2 + (p % 2)
                draw.ellipse((px - r, py - r, px + r, py + r), fill=(255, 236, 192, alpha))

            composed = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
            proc.stdin.write(composed.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg mock video encoding failed with exit code {ret}")


def generate_comfyui_fl2va_video(
    *,
    first_frame: Path,
    last_frame: Path,
    prompt: str,
    output_path: Path,
    variant: int,
    comfyui_url: str,
    comfyui_output_dir: Path | None,
    width: int = 1216,
    height: int = 832,
    length: int = 73,
    upscale_model: str = "realesr-animevideov3-x2",
    free_vram_after: bool = True,
) -> None:
    """Generate a seamless first=last frame loop MP4 via pi-H3 2step (VAE decode) + optional Real-ESRGAN upscale.

    The DWD (decoder-free) adapter combined with sol-attn produced a face glitch around 1 s in near-static
    scenes (A/B test 2026-11-29), so the standard 2step adapter + video VAE decode is used instead.
    """
    client = ComfyUIClient(base_url=comfyui_url, output_dir=comfyui_output_dir)
    run_seed = random.randint(1, 2**31 - 1)
    w = max(512, (width // 32) * 32)
    h = max(512, (height // 32) * 32)
    prefix = f"oshi_lofi/pih3_vae_{run_seed}_v{variant}"

    uploaded_first = client.upload_image(first_frame)
    uploaded_last = (
        uploaded_first
        if first_frame.resolve() == last_frame.resolve()
        else client.upload_image(last_frame)
    )

    # She never speaks: without an explicit "lips remain completely closed" and a concrete non-vocal
    # soundscape, H3 sometimes moved her mouth as if talking (user report 2026-11-30). Wording follows the
    # official H3 prompt guide (silent on-screen character: "lips remain completely closed").
    # Camera as a natural sentence, as the official H3 guide asks ("The camera holds a static shot ..."), instead
    # of the label "fixed static camera" alone: some videos zoomed in on her face mid-loop (2026-12-01).
    h3_prompt = (
        f"integrated_multimodal_description: [Shot 1] 2D anime illustration, {prompt}. "
        f"The camera holds a static shot at the same distance from her for the whole shot, keeping the "
        f"composition of the first frame from start to end. "
        f"She stays silent the whole time and her lips remain completely closed.\n\n"
        f"overall_soundscape: Soft quiet room tone with faint fabric rustles and her calm, quiet breathing.\n\n"
        f"non_diegetic_music: None."
    )

    graph: dict[str, dict] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "Load LakonLab Adapter",
            "inputs": {
                "model": ["1", 0],
                "adapter_name": "pi_h3_2step_adapter.safetensors",
                "adapter_strength": 1.0,
            },
        },
        "3": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                "type": "minimax",
                "device": "default",
            },
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": "minimax_h3_video_vae_int8_convrot.safetensors"},
        },
        "19": {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {"model": ["2", 0], "shift_video": 12.0, "shift_audio": 3.0},
        },
        "20": {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": ["19", 0],
                "selection": "sol-attn",
                "selection.tau": 1.0,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": "0, 1",
                "min_tokens": 12288,
                "extra_tokens": 256,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        },
        "21": {
            "class_type": "LoadImage",
            "inputs": {"image": uploaded_first},
        },
        "23": {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["21", 0],
                "upscale_method": "lanczos",
                "width": w,
                "height": h,
                "crop": "center",
            },
        },
        "22": {
            "class_type": "LoadImage",
            "inputs": {"image": uploaded_last},
        },
        "24": {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["22", 0],
                "upscale_method": "lanczos",
                "width": w,
                "height": h,
                "crop": "center",
            },
        },
        "6": {
            "class_type": "MiniMaxH3ImageToVideo",
            "inputs": {
                "clip": ["3", 0],
                "vae": ["4", 0],
                "first_frame": ["23", 0],
                "last_frame": ["24", 0],
                "prompt": h3_prompt,
                "width": w,
                "height": h,
                "length": length,
            },
        },
        "7": {
            "class_type": "KSamplerSelect",
            "inputs": {"sampler_name": "euler"},
        },
        "8": {
            "class_type": "pi-Flow Scheduler",
            "inputs": {
                "model": ["20", 0],
                "steps": 2,
                "min_raw_t": 0.0,
                "max_raw_t": 0.93,
                "final_step_size_scale": 0.6,
            },
        },
        "9": {
            "class_type": "BasicGuider",
            "inputs": {"model": ["20", 0], "conditioning": ["6", 0]},
        },
        "10": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": run_seed},
        },
        "11": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["10", 0],
                "guider": ["9", 0],
                "sampler": ["7", 0],
                "sigmas": ["8", 0],
                "latent_image": ["6", 1],
            },
        },
        "12": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["11", 0], "vae": ["4", 0]},
        },
    }

    images_ref: list = ["12", 0]
    use_external_anime_x2 = upscale_model == "realesr-animevideov3-x2"
    if upscale_model and upscale_model.lower() != "none" and not use_external_anime_x2:
        graph["50"] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": upscale_model},
        }
        graph["51"] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {
                "upscale_model": ["50", 0],
                "image": ["12", 0],
            },
        }
        images_ref = ["51", 0]

    graph["14"] = {
        "class_type": "CreateVideo",
        "inputs": {
            "images": images_ref,
            "fps": 24.0,
        },
    }
    graph["15"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["14", 0],
            "filename_prefix": prefix,
            "format": "auto",
            "codec": "auto",
        },
    }

    raw_mp4_path = output_path
    tmp_ctx = tempfile.TemporaryDirectory() if use_external_anime_x2 else None
    if tmp_ctx is not None:
        raw_mp4_path = Path(tmp_ctx.name) / "raw_pih3.mp4"

    try:
        try:
            prompt_id = client.queue_prompt(graph)
            print(
                f"[gen_video] queued ComfyUI pi-H3 2step VAE prompt_id={prompt_id} ({w}x{h}, {length}f, upscale={upscale_model})",
                flush=True,
            )
            entry = client.wait_for_history(prompt_id, timeout_sec=600.0)
            outputs = entry.get("outputs", {}).get("15", {})
            file_list = outputs.get("videos") or outputs.get("gifs") or outputs.get("images") or []
            ensure_parent(raw_mp4_path)
            if file_list:
                client.download_output(file_list[0], raw_mp4_path)
            elif comfyui_output_dir and comfyui_output_dir.exists():
                matches = sorted(
                    (comfyui_output_dir / "oshi_lofi").glob(f"pih3_vae_{run_seed}_v{variant}*.mp4"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if not matches:
                    raise RuntimeError(f"SaveVideo finished but no mp4 found for prefix {prefix}")
                shutil.move(str(matches[0]), str(raw_mp4_path))
            else:
                raise RuntimeError(f"Could not locate SaveVideo output: {outputs}")
        finally:
            if free_vram_after:
                client.free_vram()

        if use_external_anime_x2:
            if not REALESRGAN_VIDEO_SCRIPT or not Path(REALESRGAN_VIDEO_SCRIPT).exists():
                raise FileNotFoundError(
                    "Real-ESRGAN upscale script not found. Set OSHI_REALESRGAN_SCRIPT "
                    f"(current: {REALESRGAN_VIDEO_SCRIPT or 'unset'})"
                )
            ensure_parent(output_path)
            up_cmd = [
                sys.executable,
                "-X",
                "utf8",
                str(REALESRGAN_VIDEO_SCRIPT),
                str(raw_mp4_path),
                "--scale",
                "2",
                "--output",
                str(output_path),
                "--overwrite",
            ]
            print("[gen_video] running lightweight realesr-animevideov3 2x upscale...", flush=True)
            res = subprocess.run(up_cmd, check=False)
            if res.returncode != 0 or not output_path.exists():
                raise RuntimeError(f"realesr-animevideov3 2x upscale failed (exit={res.returncode})")
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


# H3 is trained on about 124-362 frames. 73-frame first = last loops drew leaves and specks drifting through the
# room in roughly half of the videos; the same keyframe, prompt and seed at 124 frames had none (2026-12-01).
H3_MIN_FRAMES = 124


def _duration_to_h3_frames(duration_sec: float) -> int:
    """Official MiniMax H3 frame rounding formula: 17k + 5 (e.g. 5.0s -> 124f), at least H3_MIN_FRAMES."""
    n = max(H3_MIN_FRAMES, int(round(duration_sec * 24.0)))
    return n + (5 - (n % 17)) % 17


def main() -> None:
    parser = argparse.ArgumentParser(description="pi-H3 (fl2va) seamless loop video worker")
    parser.add_argument("--mode", choices=["mock", "comfyui", "command"], default="mock")
    parser.add_argument("--first-frame", required=True)
    parser.add_argument("--last-frame", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--fps", type=int, default=12)
    parser.add_argument("--variant", type=int, default=0)
    parser.add_argument("--width", type=int, default=1216)
    parser.add_argument("--height", type=int, default=832)
    parser.add_argument("--upscale-model", default="realesr-animevideov3-x2")
    parser.add_argument("--comfyui-url", default="http://127.0.0.1:8195")
    parser.add_argument("--comfyui-output-dir", default="")
    parser.add_argument("--no-free-vram", action="store_true")
    parser.add_argument("--command-template", default="")
    args = parser.parse_args()

    first_frame = Path(args.first_frame)
    last_frame = Path(args.last_frame)
    output_path = Path(args.output)
    comfy_out = Path(args.comfyui_output_dir) if args.comfyui_output_dir else None

    try:
        if args.mode == "comfyui":
            generate_comfyui_fl2va_video(
                first_frame=first_frame,
                last_frame=last_frame,
                prompt=args.prompt,
                output_path=output_path,
                variant=args.variant,
                comfyui_url=args.comfyui_url,
                comfyui_output_dir=comfy_out,
                width=args.width,
                height=args.height,
                length=_duration_to_h3_frames(args.duration),
                upscale_model=args.upscale_model,
                free_vram_after=not args.no_free_vram,
            )
        elif args.mode == "command":
            ensure_parent(output_path)
            run_command_template(
                args.command_template,
                {
                    "first_frame": str(first_frame),
                    "last_frame": str(last_frame),
                    "prompt": args.prompt,
                    "output": str(output_path),
                    "duration": str(args.duration),
                    "fps": str(args.fps),
                    "variant": str(args.variant),
                },
            )
            if not output_path.exists():
                raise FileNotFoundError(f"Expected output video not created: {output_path}")
        else:
            generate_mock_loop_video(
                first_frame=first_frame,
                last_frame=last_frame,
                output_path=output_path,
                duration=args.duration,
                fps=args.fps,
                variant=args.variant,
            )
        print(f"[gen_video] generated {output_path}", flush=True)
    finally:
        cleanup_memory()


if __name__ == "__main__":
    main()
