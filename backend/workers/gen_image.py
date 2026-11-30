from __future__ import annotations

import argparse
import hashlib
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from backend.workers.comfyui_client import ComfyUIClient
from backend.workers.common import cleanup_memory, ensure_parent, run_command_template

PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "morning": {
        "sky_top": (122, 178, 224),
        "sky_bottom": (253, 217, 176),
        "room_wall": (52, 56, 74),
        "room_accent": (255, 223, 170),
        "desk": (98, 72, 58),
        "desk_top": (132, 98, 78),
        "lamp_glow": (255, 232, 175),
        "char_hair": (76, 58, 98),
        "char_cloth": (235, 228, 240),
    },
    "daytime": {
        "sky_top": (78, 152, 228),
        "sky_bottom": (188, 228, 248),
        "room_wall": (46, 58, 72),
        "room_accent": (175, 230, 210),
        "desk": (106, 80, 62),
        "desk_top": (144, 112, 86),
        "lamp_glow": (255, 244, 206),
        "char_hair": (64, 54, 92),
        "char_cloth": (224, 236, 246),
    },
    "evening": {
        "sky_top": (84, 52, 118),
        "sky_bottom": (244, 134, 88),
        "room_wall": (44, 34, 56),
        "room_accent": (255, 162, 108),
        "desk": (74, 48, 44),
        "desk_top": (106, 68, 58),
        "lamp_glow": (255, 188, 118),
        "char_hair": (58, 40, 74),
        "char_cloth": (232, 212, 218),
    },
    "night": {
        "sky_top": (14, 18, 42),
        "sky_bottom": (38, 48, 92),
        "room_wall": (24, 24, 40),
        "room_accent": (255, 196, 122),
        "desk": (46, 36, 44),
        "desk_top": (70, 54, 62),
        "lamp_glow": (255, 204, 130),
        "char_hair": (46, 40, 78),
        "char_cloth": (208, 202, 226),
    },
}


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def generate_mock_keyframe(
    *,
    output_path: Path,
    prompt: str,
    time_slot: str,
    action: str,
    items: list[str],
    reference_path: Path | None,
    width: int,
    height: int,
) -> None:
    palette = PALETTES.get(time_slot, PALETTES["night"])
    seed = int(hashlib.sha256(f"{prompt}:{time_slot}:{action}".encode("utf-8")).hexdigest()[:8], 16)

    img = Image.new("RGBA", (width, height), palette["room_wall"] + (255,))
    draw = ImageDraw.Draw(img, "RGBA")

    # 1. Window background with time-of-day gradient
    win_box = (int(width * 0.06), int(height * 0.08), int(width * 0.56), int(height * 0.64))
    win_h = max(1, win_box[3] - win_box[1])
    for y in range(win_box[1], win_box[3]):
        t = (y - win_box[1]) / win_h
        col = _lerp_color(palette["sky_top"], palette["sky_bottom"], t)
        draw.line([(win_box[0], y), (win_box[2], y)], fill=col + (255,))

    # Celestial / sky accents
    if time_slot == "night":
        # Moon + stars + distant city bokeh
        mx, my = int(width * 0.16), int(height * 0.20)
        draw.ellipse((mx - 24, my - 24, mx + 24, my + 24), fill=(255, 246, 210, 235))
        draw.ellipse((mx - 14, my - 28, mx + 28, my + 16), fill=palette["sky_top"] + (255,))
        for i in range(28):
            sx = win_box[0] + 18 + ((seed + i * 97) % (win_box[2] - win_box[0] - 36))
            sy = win_box[1] + 14 + ((seed + i * 53) % int(win_h * 0.58))
            r = 1 + (i % 2)
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 250, 225, 190))
        # Distant skyline
        for i in range(9):
            bx = win_box[0] + i * int((win_box[2] - win_box[0]) / 9)
            bw = int((win_box[2] - win_box[0]) / 10)
            bh = 55 + ((seed + i * 31) % 95)
            draw.rectangle((bx, win_box[3] - bh, bx + bw, win_box[3]), fill=(20, 24, 46, 230))
            for wy in range(win_box[3] - bh + 12, win_box[3] - 12, 16):
                if (seed + i + wy) % 3 == 0:
                    draw.rectangle((bx + 8, wy, bx + 16, wy + 7), fill=(255, 214, 140, 170))
    else:
        # Sun glow & soft clouds
        sx = int(width * (0.44 if time_slot == "evening" else 0.22))
        sy = int(height * (0.42 if time_slot == "evening" else 0.22))
        sun_col = (255, 178, 118, 170) if time_slot == "evening" else (255, 244, 200, 160)
        draw.ellipse((sx - 46, sy - 46, sx + 46, sy + 46), fill=sun_col)
        for i in range(4):
            cx = win_box[0] + 60 + ((seed + i * 131) % (win_box[2] - win_box[0] - 160))
            cy = win_box[1] + 50 + i * 32
            draw.ellipse((cx - 58, cy - 18, cx + 58, cy + 18), fill=(255, 250, 245, 95))

    # Window frame & mullions
    draw.rectangle(win_box, outline=(28, 26, 38, 255), width=10)
    mid_x = (win_box[0] + win_box[2]) // 2
    mid_y = (win_box[1] + win_box[3]) // 2
    draw.line([(mid_x, win_box[1]), (mid_x, win_box[3])], fill=(28, 26, 38, 255), width=7)
    draw.line([(win_box[0], mid_y), (win_box[2], mid_y)], fill=(28, 26, 38, 255), width=7)

    # Bookshelf silhouette on right wall
    shelf_box = (int(width * 0.64), int(height * 0.12), int(width * 0.94), int(height * 0.64))
    draw.rounded_rectangle(shelf_box, radius=10, fill=(32, 28, 44, 220), outline=(58, 50, 74, 255), width=3)
    for row in range(3):
        ry = shelf_box[1] + 100 + row * 105
        draw.line([(shelf_box[0] + 12, ry), (shelf_box[2] - 12, ry)], fill=(68, 56, 78, 255), width=5)
        bx = shelf_box[0] + 22
        for b in range(7):
            bw = 18 + ((seed + row * 13 + b * 7) % 16)
            bh = 52 + ((seed + row * 19 + b * 11) % 34)
            col = (
                80 + ((seed + b * 29) % 100),
                74 + ((seed + row * 41) % 90),
                110 + ((seed + b * 17) % 95),
                220,
            )
            if bx + bw < shelf_box[2] - 20:
                draw.rectangle((bx, ry - bh, bx + bw, ry - 3), fill=col)
            bx += bw + 6

    # 2. Desk surface
    desk_y = int(height * 0.67)
    draw.rectangle((0, desk_y, width, height), fill=palette["desk"] + (255,))
    draw.rectangle((0, desk_y, width, desk_y + 24), fill=palette["desk_top"] + (255,))

    # 3. Character area (preserve aspect ratio if reference image provided)
    if reference_path and reference_path.exists():
        try:
            with Image.open(reference_path) as ref_raw:
                ref = ref_raw.convert("RGBA")
                max_w = int(width * 0.36)
                max_h = int(height * 0.56)
                contained = ImageOps.contain(ref, (max_w, max_h), method=Image.Resampling.LANCZOS)
                frame_pad = 12
                cx = int(width * 0.62) - contained.width // 2
                cy = desk_y - contained.height + 24
                # Soft card/portrait glow behind reference so it blends nicely
                card_box = (
                    cx - frame_pad,
                    cy - frame_pad,
                    cx + contained.width + frame_pad,
                    cy + contained.height + frame_pad,
                )
                draw.rounded_rectangle(
                    card_box,
                    radius=18,
                    fill=(20, 18, 30, 140),
                    outline=palette["room_accent"] + (160,),
                    width=3,
                )
                img.alpha_composite(contained, (cx, cy))
        except Exception:
            _draw_stylized_character(draw, width, height, desk_y, palette, action)
    else:
        _draw_stylized_character(draw, width, height, desk_y, palette, action)

    # 4. Unlocked desk items
    _draw_desk_items(draw, width, height, desk_y, items, palette)

    # 5. Soft warm lamp light glow overlay
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow, "RGBA")
    lx, ly = int(width * 0.22), int(height * 0.58)
    for radius, alpha in ((340, 26), (220, 42), (120, 62)):
        gdraw.ellipse(
            (lx - radius, ly - radius, lx + radius, ly + radius),
            fill=palette["lamp_glow"] + (alpha,),
        )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=28))
    img = Image.alpha_composite(img, glow)

    ensure_parent(output_path)
    img.convert("RGB").save(output_path, format="PNG")


def _draw_stylized_character(
    draw: ImageDraw.ImageDraw,
    width: int,
    height: int,
    desk_y: int,
    palette: dict[str, tuple[int, int, int]],
    action: str,
) -> None:
    cx = int(width * 0.61)
    head_y = int(height * 0.36)

    # Back hair silhouette
    draw.ellipse((cx - 88, head_y - 72, cx + 92, head_y + 135), fill=palette["char_hair"] + (255,))
    # Shoulders / cardigan
    draw.pieslice(
        (cx - 125, desk_y - 160, cx + 125, desk_y + 130),
        start=180,
        end=360,
        fill=palette["char_cloth"] + (255,),
    )
    # Neck & face
    draw.rectangle((cx - 16, head_y + 42, cx + 16, head_y + 90), fill=(248, 224, 210, 255))
    draw.ellipse((cx - 56, head_y - 54, cx + 56, head_y + 62), fill=(252, 232, 218, 255))
    # Bangs
    draw.pieslice((cx - 64, head_y - 68, cx + 64, head_y + 24), start=185, end=355, fill=palette["char_hair"] + (255,))

    # Eyes & expression based on action
    eye_y = head_y + 6
    if action == "gentle_smile":
        draw.arc((cx - 32, eye_y - 6, cx - 10, eye_y + 10), start=180, end=360, fill=(44, 34, 56, 255), width=4)
        draw.arc((cx + 10, eye_y - 6, cx + 32, eye_y + 10), start=180, end=360, fill=(44, 34, 56, 255), width=4)
        draw.arc((cx - 12, head_y + 24, cx + 12, head_y + 38), start=0, end=180, fill=(214, 118, 126, 255), width=3)
    else:
        draw.ellipse((cx - 28, eye_y - 6, cx - 14, eye_y + 10), fill=(44, 34, 56, 255))
        draw.ellipse((cx + 14, eye_y - 6, cx + 28, eye_y + 10), fill=(44, 34, 56, 255))
        draw.ellipse((cx - 25, eye_y - 3, cx - 20, eye_y + 2), fill=(255, 255, 255, 230))
        draw.ellipse((cx + 17, eye_y - 3, cx + 22, eye_y + 2), fill=(255, 255, 255, 230))
        draw.arc((cx - 8, head_y + 28, cx + 8, head_y + 36), start=10, end=170, fill=(196, 124, 124, 255), width=2)

    # Notebook on desk
    nb_box = (cx - 110, desk_y + 16, cx + 65, desk_y + 92)
    draw.rounded_rectangle(nb_box, radius=8, fill=(244, 239, 228, 255), outline=(186, 174, 158, 255), width=3)
    draw.line([(cx - 22, desk_y + 20), (cx - 22, desk_y + 88)], fill=(195, 185, 172, 255), width=2)


def _draw_desk_items(
    draw: ImageDraw.ImageDraw,
    width: int,
    height: int,
    desk_y: int,
    items: list[str],
    palette: dict[str, tuple[int, int, int]],
) -> None:
    item_set = set(items)

    # Desk lamp (left)
    if "warm_desk_lamp" in item_set or not item_set:
        lx = int(width * 0.21)
        draw.rounded_rectangle((lx - 34, desk_y + 6, lx + 34, desk_y + 24), radius=8, fill=(176, 142, 86, 255))
        draw.line([(lx, desk_y + 6), (lx - 26, desk_y - 76), (lx + 16, desk_y - 122)], fill=(186, 152, 92, 255), width=7)
        draw.polygon(
            [(lx - 8, desk_y - 134), (lx + 46, desk_y - 104), (lx + 24, desk_y - 76), (lx - 22, desk_y - 102)],
            fill=(212, 172, 102, 255),
        )

    # Ceramic mug
    if "ceramic_mug" in item_set:
        mx = int(width * 0.36)
        my = desk_y + 4
        draw.rounded_rectangle((mx - 22, my - 36, mx + 22, my + 12), radius=8, fill=(242, 224, 214, 255))
        draw.arc((mx + 14, my - 28, mx + 34, my - 2), start=-90, end=90, fill=(242, 224, 214, 255), width=5)
        for s in (-8, 2, 11):
            draw.arc((mx + s - 5, my - 72, mx + s + 5, my - 42), start=90, end=270, fill=(255, 255, 255, 120), width=2)

    # Strawberry shortcake
    if "strawberry_shortcake" in item_set:
        kx = int(width * 0.45)
        ky = desk_y + 34
        draw.ellipse((kx - 36, ky + 6, kx + 36, ky + 22), fill=(245, 244, 248, 255))
        draw.polygon([(kx - 24, ky + 10), (kx + 24, ky + 10), (kx + 20, ky - 22), (kx - 18, ky - 14)], fill=(255, 248, 236, 255))
        draw.line([(kx - 21, ky - 2), (kx + 22, ky - 4)], fill=(230, 82, 96, 255), width=4)
        draw.ellipse((kx - 8, ky - 32, kx + 8, ky - 16), fill=(224, 52, 72, 255))

    # Seasonal flowers
    if "seasonal_flowers" in item_set:
        fx = int(width * 0.12)
        fy = desk_y + 8
        draw.rounded_rectangle((fx - 16, fy - 42, fx + 16, fy + 16), radius=8, fill=(190, 226, 240, 165))
        draw.line([(fx, fy - 32), (fx - 8, fy - 86)], fill=(96, 168, 108, 255), width=3)
        draw.line([(fx, fy - 32), (fx + 10, fy - 76)], fill=(96, 168, 108, 255), width=3)
        draw.ellipse((fx - 18, fy - 98, fx + 2, fy - 78), fill=(255, 184, 206, 240))
        draw.ellipse((fx + 2, fy - 88, fx + 20, fy - 70), fill=(255, 218, 140, 240))

    # Plush cat
    if "plush_cat" in item_set:
        px = int(width * 0.84)
        py = desk_y + 18
        draw.ellipse((px - 34, py - 24, px + 34, py + 24), fill=(242, 226, 204, 255))
        draw.polygon([(px - 26, py - 14), (px - 18, py - 34), (px - 8, py - 18)], fill=(242, 226, 204, 255))
        draw.polygon([(px + 8, py - 18), (px + 18, py - 34), (px + 26, py - 14)], fill=(242, 226, 204, 255))
        draw.arc((px - 16, py - 4, px - 4, py + 6), start=0, end=180, fill=(78, 62, 54, 255), width=2)
        draw.arc((px + 4, py - 4, px + 16, py + 6), start=0, end=180, fill=(78, 62, 54, 255), width=2)

    # Vinyl player
    if "vinyl_player" in item_set:
        vx = int(width * 0.78)
        vy = int(height * 0.56)
        draw.rounded_rectangle((vx - 46, vy - 12, vx + 46, vy + 24), radius=6, fill=(124, 82, 58, 255))
        draw.ellipse((vx - 30, vy - 26, vx + 30, vy + 2), fill=(24, 24, 30, 255))
        draw.ellipse((vx - 8, vy - 16, vx + 8, vy - 8), fill=palette["room_accent"] + (255,))

    # Star projector sparkles
    if "star_projector" in item_set:
        for i in range(10):
            ang = i * 0.65
            sx = int(width * 0.74 + math.cos(ang) * (45 + i * 11))
            sy = int(height * 0.22 + math.sin(ang) * (25 + i * 6))
            draw.ellipse((sx - 3, sy - 3, sx + 3, sy + 3), fill=(255, 244, 198, 170))


def generate_comfyui_keyframe(
    *,
    output_path: Path,
    prompt: str,
    reference_path: Path | None,
    width: int,
    height: int,
    comfyui_url: str,
    comfyui_output_dir: Path | None,
    seed: int | None = None,
    free_vram_after: bool = True,
) -> None:
    """Generate a P-H3-Image keyframe directly at the video size.

    PH3ImageConditioning scales the reference to the output area, so a 1.5x (~2.3MP) render doubled the
    DiT tokens. Native 1216x832 measured 14.6 s vs 25.8 s per keyframe (A/B 2026-11-29), with acceptable looks.
    """
    client = ComfyUIClient(base_url=comfyui_url, output_dir=comfyui_output_dir)
    target_w = max(512, (width // 32) * 32)
    target_h = max(512, (height // 32) * 32)
    w, h = target_w, target_h
    run_seed = seed if seed is not None else random.randint(1, 2**31 - 1)

    graph: dict[str, dict] = {
        "12": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": "p-h3-image_int8_convrot.safetensors",
                "weight_dtype": "default",
            },
        },
        "13": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": "p-h3-image_text_encoder_int8_convrot.safetensors",
                "type": "minimax",
                "device": "default",
            },
        },
        "14": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": "p-h3-image_vae_int8_convrot.safetensors"},
        },
        "15": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": run_seed},
        },
        "16": {
            "class_type": "MiniMaxH3SigmaShift",
            "inputs": {"model": ["12", 0], "shift_video": 12.0, "shift_audio": 3.0},
        },
        "18": {
            "class_type": "BasicGuider",
            "inputs": {"model": ["16", 0], "conditioning": ["17", 0]},
        },
        "19": {
            "class_type": "KSamplerSelect",
            "inputs": {"sampler_name": "euler"},
        },
        "20": {
            "class_type": "ManualSigmas",
            "inputs": {
                "sigmas": "1.0, 0.984753, 0.967905, 0.951688, 0.925372, 0.881923, 0.810083, 0.528718, 0.0"
            },
        },
        "21": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["15", 0],
                "guider": ["18", 0],
                "sampler": ["19", 0],
                "sigmas": ["20", 0],
                "latent_image": ["17", 1],
            },
        },
        "22": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["21", 0], "vae": ["14", 0]},
        },
        "23": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["22", 0],
                "filename_prefix": f"oshi_lofi/keyframe_{run_seed}",
            },
        },
    }

    cond_inputs: dict = {
        "clip": ["13", 0],
        "vae": ["14", 0],
        "prompt": prompt,
        "width": w,
        "height": h,
    }
    if reference_path and reference_path.exists():
        uploaded = client.upload_image(reference_path)
        graph["2"] = {"class_type": "LoadImage", "inputs": {"image": uploaded}}
        cond_inputs["images.image_1"] = ["2", 0]
        if not prompt.startswith("Edit <Picture"):
            cond_inputs["prompt"] = (
                f"Edit <Picture 1>. Place the exact anime girl from <Picture 1> "
                f"(preserving her exact face, hairstyle, eye color, and her exact appearance from <Picture 1>, "
                f"including what she wears or does not wear) into a single cohesive 16:9 anime scene: {prompt}"
            )
    graph["17"] = {"class_type": "PH3ImageConditioning", "inputs": cond_inputs}

    try:
        prompt_id = client.queue_prompt(graph)
        print(f"[gen_image] queued ComfyUI P-H3-Image prompt_id={prompt_id} ({w}x{h})", flush=True)
        entry = client.wait_for_history(prompt_id, timeout_sec=600.0)
        images = entry.get("outputs", {}).get("23", {}).get("images", [])
        if not images:
            raise RuntimeError(f"ComfyUI P-H3-Image produced no images: {entry.get('outputs')}")
        client.download_output(images[0], output_path)
    finally:
        if free_vram_after:
            client.free_vram()


def main() -> None:
    parser = argparse.ArgumentParser(description="P-H3-Image keyframe worker")
    parser.add_argument("--mode", choices=["mock", "comfyui", "command"], default="mock")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference", default="")
    parser.add_argument("--time-slot", default="night")
    parser.add_argument("--action", default="writing_notebook")
    parser.add_argument("--items", default="")
    parser.add_argument("--width", type=int, default=1216)
    parser.add_argument("--height", type=int, default=832)
    parser.add_argument("--comfyui-url", default="http://127.0.0.1:8195")
    parser.add_argument("--comfyui-output-dir", default="")
    parser.add_argument("--no-free-vram", action="store_true")
    parser.add_argument("--command-template", default="")
    args = parser.parse_args()

    output_path = Path(args.output)
    reference_path = Path(args.reference) if args.reference else None
    comfy_out = Path(args.comfyui_output_dir) if args.comfyui_output_dir else None
    items = [x.strip() for x in args.items.split(",") if x.strip()]

    try:
        if args.mode == "comfyui":
            generate_comfyui_keyframe(
                output_path=output_path,
                prompt=args.prompt,
                reference_path=reference_path,
                width=args.width,
                height=args.height,
                comfyui_url=args.comfyui_url,
                comfyui_output_dir=comfy_out,
                free_vram_after=not args.no_free_vram,
            )
        elif args.mode == "command":
            ensure_parent(output_path)
            run_command_template(
                args.command_template,
                {
                    "prompt": args.prompt,
                    "reference": args.reference,
                    "output": str(output_path),
                    "width": str(args.width),
                    "height": str(args.height),
                    "time_slot": args.time_slot,
                    "action": args.action,
                },
            )
            if not output_path.exists():
                raise FileNotFoundError(f"Expected output image not created: {output_path}")
        else:
            generate_mock_keyframe(
                output_path=output_path,
                prompt=args.prompt,
                time_slot=args.time_slot,
                action=args.action,
                items=items,
                reference_path=reference_path,
                width=args.width,
                height=args.height,
            )
        print(f"[gen_image] generated {output_path}", flush=True)
    finally:
        cleanup_memory()


if __name__ == "__main__":
    main()
