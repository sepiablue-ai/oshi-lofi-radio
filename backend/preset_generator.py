from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from backend.models import SceneFiles, SceneMeta, ScenePayload
from backend.prompt_builder import ACTIONS_BY_ID, TIME_SLOT_SPECS, build_scene_prompts
from backend.storage import StorageManager
from backend.workers.gen_audio import generate_mock_lofi_wav
from backend.workers.gen_image import generate_mock_keyframe
from backend.workers.gen_video import generate_mock_loop_video


def ensure_default_preset(
    storage: StorageManager,
    *,
    duration_sec: float = 32.0,
    video_duration_sec: float = 4.0,
) -> ScenePayload:
    """Ensure at least one ready-to-play preset scene exists (100% CPU)."""
    existing = storage.list_scenes("preset")
    if existing:
        return existing[0]

    scene_id = "preset_night_study"
    scene_dir = storage.presets_dir / scene_id
    scene_dir.mkdir(parents=True, exist_ok=True)

    action = ACTIONS_BY_ID["writing_notebook"]
    time_slot = "night"
    items = ["warm_desk_lamp"]
    prompts = build_scene_prompts(
        time_slot=time_slot,
        action=action,
    )

    keyframe_path = scene_dir / "keyframe.png"
    loop_path = scene_dir / "loop_01.mp4"
    audio_path = scene_dir / "bgm.wav"

    generate_mock_keyframe(
        output_path=keyframe_path,
        prompt=prompts.image,
        time_slot=time_slot,
        action=action.id,
        items=items,
        reference_path=None,
        width=1280,
        height=720,
    )
    generate_mock_loop_video(
        first_frame=keyframe_path,
        last_frame=keyframe_path,
        output_path=loop_path,
        duration=video_duration_sec,
        fps=12,
        variant=0,
    )
    generate_mock_lofi_wav(
        output_path=audio_path,
        prompt=prompts.audio,
        time_slot=time_slot,
        duration_sec=duration_sec,
    )

    meta = SceneMeta(
        scene_id=scene_id,
        created_at=datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        time_slot=time_slot,
        action=action.id,
        unlocked_items=items,
        prompts=prompts,
        files=SceneFiles(keyframe="keyframe.png", videos=["loop_01.mp4"], audio="bgm.wav"),
        audio_duration_sec=duration_sec,
        is_favorite=False,
        source="preset",
        action_label=action.label,
        time_slot_label=TIME_SLOT_SPECS[time_slot].label,
        is_break_scene=action.is_break,
        is_rare=action.is_rare,
    )
    return storage.save_scene_meta(scene_dir, meta)
