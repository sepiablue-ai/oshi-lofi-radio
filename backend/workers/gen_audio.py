from __future__ import annotations

import argparse
import array
import hashlib
import math
import random
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from backend.workers.comfyui_client import ComfyUIClient
from backend.workers.common import cleanup_memory, ensure_parent, run_command_template

# Soft Lo-Fi chord progressions (Hz) per time slot
CHORD_PROGRESSIONS: dict[str, list[tuple[float, ...]]] = {
    "morning": [
        (261.63, 329.63, 392.00, 493.88),  # Cmaj7
        (220.00, 261.63, 329.63, 392.00),  # Am7
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (196.00, 246.94, 293.66, 392.00),  # G6
    ],
    "daytime": [
        (293.66, 349.23, 440.00, 523.25),  # Dm7
        (196.00, 246.94, 293.66, 349.23),  # G7
        (261.63, 329.63, 392.00, 493.88),  # Cmaj7
        (220.00, 261.63, 329.63, 392.00),  # Am7
    ],
    "evening": [
        (220.00, 261.63, 329.63, 392.00),  # Am7
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (261.63, 329.63, 392.00, 493.88),  # Cmaj7
        (164.81, 196.00, 246.94, 293.66),  # Em7
    ],
    "night": [
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (164.81, 196.00, 246.94, 293.66),  # Em7
        (146.83, 174.61, 220.00, 261.63),  # Dm7
        (130.81, 164.81, 196.00, 246.94),  # Cmaj7 low
    ],
}


def generate_mock_lofi_wav(
    *,
    output_path: Path,
    prompt: str,
    time_slot: str,
    duration_sec: float,
    sample_rate: int = 22050,
) -> None:
    """Synthesize a calm Lo-Fi chill electric-piano + rain/vinyl texture WAV on CPU."""
    ensure_parent(output_path)
    seed = int(hashlib.sha256(f"{prompt}:{time_slot}".encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    chords = CHORD_PROGRESSIONS.get(time_slot, CHORD_PROGRESSIONS["night"])
    chord_sec = 4.0
    total_samples = int(round(duration_sec * sample_rate))
    fade_samples = min(int(sample_rate * 2.0), total_samples // 4)

    # Pre-generate gentle melody offsets per chord
    melody_notes = [rng.choice(ch) * 2.0 for ch in chords]

    buf = array.array("h")
    two_pi = 2.0 * math.pi
    noise_lp = 0.0

    for i in range(total_samples):
        t = i / sample_rate
        chord_idx = int(t // chord_sec) % len(chords)
        local_t = t % chord_sec
        chord = chords[chord_idx]

        # Soft electric-piano attack/decay envelope
        attack = min(1.0, local_t / 0.12)
        release = math.exp(-local_t * 0.45)
        env = attack * (0.45 + 0.55 * release)

        # Warm chord sum
        sample_l = 0.0
        sample_r = 0.0
        for idx_n, freq in enumerate(chord):
            wobble = 1.0 + 0.0012 * math.sin(two_pi * 0.35 * t + idx_n)
            ph = two_pi * freq * wobble * t
            tone = math.sin(ph) + 0.22 * math.sin(2.0 * ph)
            pan = 0.35 + 0.1 * idx_n
            sample_l += tone * (1.0 - pan) * 0.16
            sample_r += tone * pan * 0.16

        # Warm sub bass
        bass = math.sin(two_pi * (chord[0] * 0.5) * t) * 0.18
        sample_l = sample_l * env + bass * attack
        sample_r = sample_r * env + bass * attack

        # Occasional gentle bell/rhodes top note
        mel_t = (local_t - 1.25)
        if mel_t > 0.0:
            mel_env = min(1.0, mel_t / 0.06) * math.exp(-mel_t * 1.3)
            mel = math.sin(two_pi * melody_notes[chord_idx] * t) * mel_env * 0.10
            sample_l += mel * 0.55
            sample_r += mel * 0.75

        # Subtle low-passed vinyl / rain texture
        white = rng.uniform(-1.0, 1.0)
        noise_lp = noise_lp * 0.92 + white * 0.08
        tex_gain = 0.045 if time_slot == "night" else 0.025
        sample_l += noise_lp * tex_gain
        sample_r += noise_lp * tex_gain

        # Master fade in/out
        master = 1.0
        if i < fade_samples:
            master = i / max(1, fade_samples)
        elif i > total_samples - fade_samples:
            master = (total_samples - i) / max(1, fade_samples)

        val_l = max(-0.92, min(0.92, sample_l * master * 0.75))
        val_r = max(-0.92, min(0.92, sample_r * master * 0.75))
        buf.append(int(val_l * 32767))
        buf.append(int(val_r * 32767))

    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(buf.tobytes())


def _build_instrumental_lofi_abc(time_slot: str, duration_sec: float, seed: int) -> str:
    """Build a vocal-muted (all-rest V: Vocal) ABC score with chill instrumental melody (~target duration)."""
    rng = random.Random(seed)
    slot_presets: dict[str, tuple[int, str, list[list[str]], list[str]]] = {
        "morning": (
            80,
            "C",
            [
                ["Cmaj7", "Am7", "Fmaj7", "G6"],
                ["Dm7", "G7", "Cmaj7", "Am7"],
            ],
            ["C", "D", "E", "G", "A", "c", "d", "e"],
        ),
        "daytime": (
            80,
            "C",
            [
                ["Dm7", "G7", "Cmaj7", "Am7"],
                ["Fmaj7", "Em7", "Dm7", "G6"],
            ],
            ["D", "E", "G", "A", "c", "d", "e", "g"],
        ),
        "evening": (
            76,
            "Am",
            [
                ["Am7", "Fmaj7", "Cmaj7", "Em7"],
                ["Dm7", "Am7", "Fmaj7", "E7"],
            ],
            ["A", "B", "c", "d", "e", "g", "a"],
        ),
        "night": (
            72,
            "Am",
            [
                ["Fmaj7", "Em7", "Dm7", "Am7"],
                ["Am7", "Dm7", "G7", "Cmaj7"],
            ],
            ["E", "G", "A", "B", "c", "d", "e"],
        ),
    }
    bpm, key_sig, progressions, scale = slot_presets.get(time_slot, slot_presets["daytime"])
    # 4/4 time: 1 bar = 4 * 60 / bpm seconds
    bar_sec = 240.0 / bpm
    total_bars = max(16, int(round(duration_sec / bar_sec)))
    # Round to multiple of 4 bars
    total_bars = max(16, (total_bars // 4) * 4)

    lines = [
        "X:1",
        "T:",
        "M:4/4",
        "L:1/16",
        f"Q:1/4={bpm}",
        'V: Vocal clef=treble name="Vocal Melody" snm="Vocal"',
        'V: Ins clef=treble name="Ins Melody" snm="Inst."',
        f"K:{key_sig}",
    ]

    section_names = ["intro", "verse", "chorus", "bridge", "verse", "chorus", "outro"]
    bars_written = 0
    sec_idx = 0
    while bars_written < total_bars:
        sec_bars = min(8, total_bars - bars_written)
        sec_name = section_names[min(sec_idx, len(section_names) - 1)]
        if bars_written + sec_bars >= total_bars:
            sec_name = "outro"
        lines.append(f"% {sec_name}")

        prog = progressions[sec_idx % len(progressions)]
        vocal_bars: list[str] = []
        ins_bars: list[str] = []
        for b in range(sec_bars):
            chord = prog[b % len(prog)]
            # Vocal track is strictly silent rests across the entire song
            vocal_bars.append(f'"{chord}"z16')

            # Calm, sparse lofi melody for the instrumental track (16 sixteenth-units per bar)
            if sec_name == "outro" and b == sec_bars - 1:
                ins_bars.append(f"{scale[0]}8z8")
            else:
                n1, n2, n3 = rng.choice(scale), rng.choice(scale), rng.choice(scale)
                pattern = rng.choice([
                    f"{n1}4{n2}4{n3}4z4",
                    f"z4{n1}4{n2}4{n3}4",
                    f"{n1}6{n2}2{n3}4z4",
                    f"{n1}8{n2}4z4",
                ])
                ins_bars.append(pattern)

        lines.append("V: Vocal")
        lines.append("|".join(vocal_bars) + "|")
        lines.append("V: Ins")
        lines.append("|".join(ins_bars) + "|")
        bars_written += sec_bars
        sec_idx += 1

    return "\n".join(lines) + "\n"


def generate_comfyui_yue2_audio(
    *,
    output_path: Path,
    prompt: str,
    duration_sec: float,
    time_slot: str = "daytime",
    comfyui_url: str,
    comfyui_output_dir: Path | None,
    vocal_mode: str = "instrumental",
    lyrics: str = "",
    acoustic_steps: int = 32,
) -> None:
    """Generate chill BGM via native ComfyUI YuE2 INT8 ConvRot + 32-step KSampler (dpm_2 / sgm_uniform / CFG 1.0)."""
    client = ComfyUIClient(base_url=comfyui_url, output_dir=comfyui_output_dir)
    run_seed = random.randint(1, 2**31 - 1)
    max_dur = max(12.0, min(360.0, float(round(duration_sec + 30.0))))
    prefix = f"audio/oshi_lofi/yue2_int8_{run_seed}"

    if vocal_mode == "english_vocal":
        style_text = f"English, soft warm breathy female vocal, calm chill lofi pop, {prompt}"
        lyrics_text = lyrics.strip()
        cfg_scale = 1.0
    else:
        # Purely positive instrumental tags (no negative vocal words that can accidentally trigger singing)
        style_text = f"Instrumental, purely instrumental background music, {prompt}"
        lyrics_text = ""
        cfg_scale = 1.0

    graph: dict[str, dict] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "yue2_3b_int8_convrot.safetensors"},
        },
        "4": {
            "class_type": "EmptyYuE2LatentAudio",
            "inputs": {
                "seconds": ["3", 1],
                "batch_size": 1,
            },
        },
        "5": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["3", 0]},
        },
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["3", 0],
                "negative": ["5", 0],
                "latent_image": ["4", 0],
                "seed": run_seed,
                "steps": acoustic_steps,
                "cfg": 1.0,
                "sampler_name": "dpm_2",
                "scheduler": "sgm_uniform",
                "denoise": 1.0,
            },
        },
        "7": {
            "class_type": "VAEDecodeAudio",
            "inputs": {
                "samples": ["6", 0],
                "vae": ["1", 2],
            },
        },
        "8": {
            "class_type": "SaveAudio",
            "inputs": {
                "audio": ["7", 0],
                "filename_prefix": prefix,
            },
        },
    }

    if vocal_mode == "english_vocal":
        graph["2"] = {
            "class_type": "YuE2GenerateABC",
            "inputs": {
                "clip": ["1", 1],
                "style": style_text,
                "lyrics": lyrics_text,
                "seed": run_seed,
                "mode": "full",
                "max_abc_tokens": 4096,
                "temperature": 0.7,
                "top_p": 0.9,
                "top_k": 30,
                "repetition_penalty": 1.005,
                "penalty_window": 100,
            },
        }
        abc_input: str | list = ["2", 0]
    else:
        abc_input = _build_instrumental_lofi_abc(time_slot, duration_sec, run_seed)

    graph["3"] = {
        "class_type": "YuE2GenerateMusic",
        "inputs": {
            "clip": ["1", 1],
            "style": style_text,
            "lyrics": lyrics_text,
            "abc": abc_input,
            "seed": run_seed,
            "mode": "full",
            "max_duration": max_dur,
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 100,
            "repetition_penalty": 1.2,
            "cfg_scale": cfg_scale,
        },
    }

    try:
        prompt_id = client.queue_prompt(graph)
        print(
            f"[gen_audio] queued native ComfyUI YuE2 INT8 ConvRot (steps={acoustic_steps}, dpmpp_2m/sgm_uniform) prompt_id={prompt_id} (max_duration={max_dur}s)",
            flush=True,
        )
        entry = client.wait_for_history(prompt_id, timeout_sec=600.0)
        audio_files = entry.get("outputs", {}).get("8", {}).get("audio", [])
        if not audio_files:
            raise RuntimeError(f"ComfyUI native YuE2 produced no audio output: {entry.get('outputs')}")

        ensure_parent(output_path)
        with tempfile.TemporaryDirectory() as tmp_dir:
            raw_path = Path(tmp_dir) / audio_files[0]["filename"]
            client.download_output(audio_files[0], raw_path)
            # SaveAudio writes FLAC: keep the model output as is (lossless, about 40% of a WAV)
            if raw_path.suffix.lower() == output_path.suffix.lower():
                shutil.copyfile(raw_path, output_path)
            else:
                _convert_audio(raw_path, output_path)
    finally:
        client.free_vram()


def _convert_audio(src: Path, dst: Path) -> None:
    """Re-container audio with FFmpeg; the codec follows dst's extension (e.g. .flac = lossless)."""
    res = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), str(dst)], check=False)
    if res.returncode != 0 or not dst.exists():
        raise RuntimeError(f"FFmpeg audio conversion failed (code {res.returncode})")


def main() -> None:
    parser = argparse.ArgumentParser(description="YuE2 chill BGM worker")
    parser.add_argument("--mode", choices=["mock", "comfyui", "command"], default="mock")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--duration", type=float, default=180.0)
    parser.add_argument("--time-slot", default="night")
    parser.add_argument("--vocal-mode", choices=["instrumental", "english_vocal"], default="instrumental")
    parser.add_argument("--lyrics", default="")
    parser.add_argument("--comfyui-url", default="http://127.0.0.1:8195")
    parser.add_argument("--comfyui-output-dir", default="")
    parser.add_argument("--command-template", default="")
    args = parser.parse_args()

    output_path = Path(args.output)
    comfy_out = Path(args.comfyui_output_dir) if args.comfyui_output_dir else None

    try:
        if args.mode == "comfyui":
            generate_comfyui_yue2_audio(
                output_path=output_path,
                prompt=args.prompt,
                duration_sec=args.duration,
                time_slot=args.time_slot,
                comfyui_url=args.comfyui_url,
                comfyui_output_dir=comfy_out,
                vocal_mode=args.vocal_mode,
                lyrics=args.lyrics,
            )
        elif args.mode == "command":
            ensure_parent(output_path)
            run_command_template(
                args.command_template,
                {
                    "prompt": args.prompt,
                    "output": str(output_path),
                    "duration": str(args.duration),
                    "time_slot": args.time_slot,
                },
            )
            if not output_path.exists():
                raise FileNotFoundError(f"Expected output audio not created: {output_path}")
        else:
            ensure_parent(output_path)
            with tempfile.TemporaryDirectory() as tmp_dir:
                mock_wav = Path(tmp_dir) / "mock.wav"
                generate_mock_lofi_wav(
                    output_path=mock_wav,
                    prompt=args.prompt,
                    time_slot=args.time_slot,
                    duration_sec=args.duration,
                )
                if output_path.suffix.lower() == ".wav":
                    shutil.copyfile(mock_wav, output_path)
                else:
                    _convert_audio(mock_wav, output_path)
        print(f"[gen_audio] generated {output_path}", flush=True)
    finally:
        cleanup_memory()


if __name__ == "__main__":
    main()
