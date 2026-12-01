from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Sequence

from backend.models import PromptSet, TimeSlot, TimeSlotOverride
from backend.prompt_parts import PARTS, PromptPart


@dataclass(frozen=True)
class TimeSlotSpec:
    slot: TimeSlot
    label: str
    image_elements: str
    lighting: str
    audio_style: str  # used when no music parts are given (legacy / tests)
    audio_mood: str  # time-of-day mood words added to the drawn music parts
    minor_chance: float  # chance of a minor-key score when the genre does not decide


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label: str
    image_pose: str
    video_motion: str
    weight: float
    is_break: bool = False
    is_rare: bool = False


TIME_SLOT_SPECS: dict[TimeSlot, TimeSlotSpec] = {
    "morning": TimeSlotSpec(
        slot="morning",
        label="朝 (Morning)",
        image_elements="early morning atmosphere, bright airy room with sheer curtains",
        lighting="warm golden morning rim light, soft pastel highlights",
        audio_style="lofi hiphop, refreshing morning acoustic guitar, soft Rhodes piano, warm clean bass, clean studio recording, crisp clear mix, 76 bpm, instrumental",
        audio_mood="fresh hopeful morning mood",
        minor_chance=0.2,
    ),
    "daytime": TimeSlotSpec(
        slot="daytime",
        label="昼 (Daytime)",
        image_elements="daytime atmosphere, bright tidy room",
        lighting="crisp natural daylight, balanced soft shadows",
        audio_style="jazzy chillhop beat, mellow grand piano chords, warm upright bass, gentle brush drums, clean studio recording, crisp clear mix, 80 bpm, instrumental",
        audio_mood="calm focused daytime mood",
        minor_chance=0.35,
    ),
    "evening": TimeSlotSpec(
        slot="evening",
        label="夕 (Evening)",
        image_elements="evening atmosphere, long warm shadows across the room, twilight outside the window",
        lighting="nostalgic golden hour orange backlight, rich warm tones",
        audio_style="chill lofi beat, warm electric piano chords, mellow jazz guitar, smooth soft drums, clean studio recording, crisp clear mix, 72 bpm, instrumental",
        audio_mood="nostalgic warm sunset mood",
        minor_chance=0.55,
    ),
    "night": TimeSlotSpec(
        slot="night",
        label="夜 (Night)",
        image_elements="cozy night room, quiet dark rooftops under the night sky outside the window",
        lighting="intimate amber lamp light, deep indigo ambient shadows",
        audio_style="late night ambient lofi, soft felt piano, warm synth pad, gentle clean bass, clean studio recording, crisp clear mix, 68 bpm, instrumental",
        audio_mood="quiet intimate late night mood",
        minor_chance=0.6,
    ),
}


# Poses live in assets/prompts/pose.md (see backend/prompt_parts.py).
ACTIONS: list[ActionSpec] = [
    ActionSpec(
        id=p.id,
        label=p.label,
        image_pose=p.image,
        video_motion=p.video,
        weight=p.weight,
        is_break=p.is_break,
        is_rare=p.is_rare,
    )
    for p in PARTS["pose"]
]


ENGLISH_CHILL_LYRICS: dict[TimeSlot, str] = {
    "morning": (
        "[Verse]\n"
        "Soft morning light across the wooden desk\n"
        "Quiet pages turning in the gentle breeze\n"
        "Warm coffee steam rising slow and bright\n"
        "Taking one calm breath to start the day\n\n"
        "[Chorus]\n"
        "Stay right here in the golden morning glow\n"
        "Step by step, let the quiet rhythm flow\n"
        "Every little line brings the dream so close\n"
        "Side by side in the soft and peaceful light\n"
    ),
    "daytime": (
        "[Verse]\n"
        "Blue sky drifting past the window glass\n"
        "Steady notes falling like an easy rain\n"
        "Shadows moving slowly on the floor\n"
        "Focused in the calm of afternoon\n\n"
        "[Chorus]\n"
        "Keep the pace, let the mellow chords stay warm\n"
        "Quiet hours turning into something bright\n"
        "No rush at all, just breathing in the sound\n"
        "Peaceful days while we work together here\n"
    ),
    "evening": (
        "[Verse]\n"
        "Amber sunset painting all the room\n"
        "Long soft shadows resting on the books\n"
        "Evening breeze whispers through the curtains\n"
        "Gentle glow fading into twilight blue\n\n"
        "[Chorus]\n"
        "Hold this quiet moment as the sun goes down\n"
        "Warm electric piano drifting soft and slow\n"
        "Everything we built today is shining here\n"
        "Calm and steady through the golden dusk\n"
    ),
    "night": (
        "[Verse]\n"
        "Warm desk lamp glowing in the midnight room\n"
        "Distant city lights shimmering outside\n"
        "Quiet pen moving through the silent night\n"
        "Soft rain tapping gently on the windowpane\n\n"
        "[Chorus]\n"
        "Under quiet stars we keep the lantern warm\n"
        "Slow and gentle beats drifting through the dark\n"
        "Nothing to hurry, just this peaceful space\n"
        "Working softly till the morning comes\n"
    ),
}


ACTIONS_BY_ID: dict[str, ActionSpec] = {action.id: action for action in ACTIONS}


def resolve_time_slot(
    now: datetime | None = None,
    override: TimeSlotOverride = "auto",
) -> TimeSlot:
    if override != "auto":
        return override
    current = now or datetime.now()
    hour = current.hour
    if 5 <= hour <= 10:
        return "morning"
    if 11 <= hour <= 16:
        return "daytime"
    if 17 <= hour <= 19:
        return "evening"
    return "night"


def select_action(
    *,
    prefer_break: bool = False,
    last_action_id: str | None = None,
    rng: random.Random | None = None,
    enabled_item_ids: Sequence[str] = (),
) -> ActionSpec:
    generator = rng or random
    item_tags = {f"item:{i}" for i in enabled_item_ids}
    pose_parts = {p.id: p for p in PARTS["pose"]}
    available = [a for a in ACTIONS if pose_parts[a.id].requires <= item_tags]
    candidates = [a for a in available if a.is_break] if prefer_break else list(available)
    if last_action_id and len(candidates) > 1:
        filtered = [a for a in candidates if a.id != last_action_id]
        if filtered:
            candidates = filtered
    weights = [a.weight for a in candidates]
    return generator.choices(candidates, weights=weights, k=1)[0]


def _join(*phrases: str) -> str:
    return ", ".join(p.strip().rstrip(",") for p in phrases if p and p.strip())


def build_scene_prompts(
    *,
    time_slot: TimeSlot,
    action: ActionSpec,
    character_name: str | None = None,
    parts: Mapping[str, PromptPart] | None = None,
    bpm: int | None = None,
) -> PromptSet:
    """Build image/video/audio prompts.

    ``parts`` maps axis -> PromptPart from backend.prompt_parts (season, weather, decor, framing, motion).
    The pose comes from ``action``. Without ``parts`` the scene uses the pose alone (legacy behaviour).
    """
    parts = parts or {}
    slot_spec = TIME_SLOT_SPECS[time_slot]
    # desk props drawn per scene from assets/prompts/props.md (keys prop1, prop2)
    item_phrases = [p.image for k, p in sorted(parts.items()) if k.startswith("prop") and p.image]
    # ``character_name`` is the reference file's stem (e.g. "00018-1672620955"): meaningless to the model,
    # so it is not put into the prompt. The parameter stays for callers.
    subject = "2D anime girl preserving the exact reference character design"

    def image_of(axis: str) -> str:
        part = parts.get(axis)
        return part.image if part else ""

    def video_of(axis: str) -> str:
        part = parts.get(axis)
        return part.video if part else ""

    framing = image_of("framing") or "candid three-quarter view"
    # where she sits (location.md); poses only say what she does "in front of her"
    location = image_of("location") or "sitting at a wooden study desk by the window"
    items_clause = f"desk props: {', '.join(item_phrases)}" if item_phrases else ""
    image_prompt = _join(
        subject,
        framing,
        location,
        action.image_pose,
        slot_spec.image_elements,
        image_of("season"),
        image_of("weather"),
        image_of("decor"),
        items_clause,
        slot_spec.lighting,
        # eyes must be open in the keyframe: a closed-eye first frame turns into broken eyes when the video
        # model opens them (user report 2026-11-30)
        "lofi study stream framing, closed-mouth smile, both eyes open",
        "high detail anime lineart, cohesive painterly background",
    )
    # Do not force a gaze direction here: the image model does not always follow the pose's gaze,
    # and a video prompt that contradicts the keyframe caused start/end jitter (A/B test 2026-11-29).
    video_prompt = _join(
        action.video_motion,
        video_of("motion"),
        video_of("weather"),
        video_of("season"),
        video_of("decor"),
        "very slow calm movement",
        # The camera is described positively in gen_video's H3 wrapper (official guide: "The camera holds a static
        # shot"). Negations such as "no zoom" name the motion and invited it (2 of 5 videos zoomed, 2026-12-01).
        "gaze, pose and framing stay exactly as in the first frame",
        "keep character identity and background strictly stable",
        "first frame matches last frame seamlessly",
        f"gentle ambient lighting ({slot_spec.slot})",
    )
    break_mood = "extra cozy relaxing break vibe, " if action.is_break else ""
    music = [parts[a].audio for a in ("music_genre", "music_lead", "music_backing", "music_rhythm") if a in parts]
    if music:
        audio_prompt = _join(
            break_mood + music[0],
            *music[1:],
            slot_spec.audio_mood,
            "clean studio recording, crisp clear mix",
            f"{bpm} bpm" if bpm else "",
            "instrumental",
        )
    else:
        audio_prompt = f"{break_mood}{slot_spec.audio_style}"

    return PromptSet(image=image_prompt, video=video_prompt, audio=audio_prompt)
