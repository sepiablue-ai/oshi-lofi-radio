"""Combinatorial prompt parts loaded from assets/prompts/*.md.

Each axis file lists parts as ``## part_id`` sections with ``- key: value`` lines.
Scene-level axes (the "world": season, weather) are kept while a room rolls on; everything else, including
where she sits, the decor and the props, is drawn per cut so the three cuts on screen look different.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "assets" / "prompts"

SCENE_AXES: tuple[str, ...] = ("season", "weather")
CUT_SETTING_AXES: tuple[str, ...] = ("location", "decor")  # drawn per cut before the props
CUT_AXES: tuple[str, ...] = ("pose", "framing", "motion")  # drawn per cut after the props
PROP_AXIS = "props"  # table props: 1-2 drawn per cut, stored as prop1, prop2
PROPS_PER_SCENE: tuple[int, ...] = (1, 2)
# Music is drawn per song (not per room): genre, lead instrument, rhythm section
MUSIC_AXES: tuple[str, ...] = ("music_genre", "music_lead", "music_backing", "music_rhythm")
ALL_AXES: tuple[str, ...] = SCENE_AXES + CUT_SETTING_AXES + (PROP_AXIS,) + CUT_AXES + MUSIC_AXES


@dataclass(frozen=True)
class PromptPart:
    axis: str
    id: str
    label: str
    image: str = ""
    video: str = ""
    audio: str = ""
    bpm: str = ""  # music_genre only: tempo range "70-86"
    weight: float = 1.0
    tags: frozenset[str] = field(default_factory=frozenset)
    requires: frozenset[str] = field(default_factory=frozenset)
    excludes: frozenset[str] = field(default_factory=frozenset)
    is_break: bool = False
    is_rare: bool = False
    label_en: str = ""

    @property
    def key(self) -> str:
        return f"{self.axis}:{self.id}"

    @property
    def provided_tags(self) -> frozenset[str]:
        return self.tags | {self.key}


def _split_list(value: str) -> frozenset[str]:
    return frozenset(v.strip() for v in value.split(",") if v.strip())


def parse_axis_markdown(axis: str, text: str) -> list[PromptPart]:
    parts: list[PromptPart] = []
    current_id: str | None = None
    fields: dict[str, str] = {}

    def flush() -> None:
        if current_id is None:
            return
        parts.append(
            PromptPart(
                axis=axis,
                id=current_id,
                label=fields.get("label", current_id),
                label_en=fields.get("label_en", ""),
                image=fields.get("image", ""),
                video=fields.get("video", ""),
                audio=fields.get("audio", ""),
                bpm=fields.get("bpm", ""),
                weight=float(fields.get("weight", "1") or 1),
                tags=_split_list(fields.get("tags", "")),
                requires=_split_list(fields.get("requires", "")),
                excludes=_split_list(fields.get("excludes", "")),
                is_break=fields.get("break", "").lower() == "true",
                is_rare=fields.get("rare", "").lower() == "true",
            )
        )

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            flush()
            current_id = line[3:].strip()
            fields = {}
        elif current_id is not None and line.startswith("- ") and ":" in line:
            key, value = line[2:].split(":", 1)
            fields[key.strip().lower()] = value.strip()
    flush()
    return parts


def load_parts(prompts_dir: Path = PROMPTS_DIR) -> dict[str, list[PromptPart]]:
    loaded: dict[str, list[PromptPart]] = {}
    for axis in ALL_AXES:
        path = prompts_dir / f"{axis}.md"
        loaded[axis] = parse_axis_markdown(axis, path.read_text(encoding="utf-8")) if path.exists() else []
    if not loaded["pose"]:
        raise RuntimeError(f"No pose parts found in {prompts_dir / 'pose.md'}")
    return loaded


PARTS: dict[str, list[PromptPart]] = load_parts()


@dataclass
class DrawContext:
    """Tags available to ``requires`` and tags blocked by already chosen parts' ``excludes``."""

    tags: set[str] = field(default_factory=set)
    blocked: set[str] = field(default_factory=set)

    @classmethod
    def base(cls, time_slot: str) -> "DrawContext":
        return cls(tags={f"time:{time_slot}"})

    def copy(self) -> "DrawContext":
        return DrawContext(tags=set(self.tags), blocked=set(self.blocked))

    def allows(self, part: PromptPart) -> bool:
        if not part.requires <= self.tags:
            return False
        if part.excludes & self.tags:
            return False
        return not (part.provided_tags & self.blocked)

    def add(self, part: PromptPart) -> None:
        self.tags |= part.provided_tags
        self.blocked |= part.excludes


def _weighted_choice(cands: Sequence[PromptPart], rng: random.Random) -> PromptPart:
    return rng.choices(list(cands), weights=[max(p.weight, 0.0001) for p in cands], k=1)[0]


def draw_part(
    axis: str,
    ctx: DrawContext,
    rng: random.Random,
    *,
    avoid_ids: Iterable[str] = (),
    only_break: bool = False,
    parts: Mapping[str, list[PromptPart]] | None = None,
) -> PromptPart | None:
    pool = (parts or PARTS).get(axis, [])
    cands = [p for p in pool if ctx.allows(p)]
    if only_break:
        cands = [p for p in cands if p.is_break] or cands
    avoid = set(avoid_ids)
    fresh = [p for p in cands if p.id not in avoid]
    cands = fresh or cands
    if not cands:
        return None
    part = _weighted_choice(cands, rng)
    ctx.add(part)
    return part


def draw_scene_parts(
    time_slot: str,
    rng: random.Random | None = None,
    *,
    avoid: Mapping[str, str] | None = None,
) -> tuple[dict[str, PromptPart], DrawContext]:
    """Draw the world shared by the cuts of a room (season, weather).

    ``avoid`` maps axis -> part id to avoid repeating (e.g. the previous room).
    """
    rng = rng or random.Random()
    ctx = DrawContext.base(time_slot)
    chosen: dict[str, PromptPart] = {}
    for axis in SCENE_AXES:
        avoid_ids = [avoid[axis]] if avoid and axis in avoid else []
        part = draw_part(axis, ctx, rng, avoid_ids=avoid_ids)
        if part:
            chosen[axis] = part
    return chosen, ctx


def rebuild_scene_parts(
    time_slot: str,
    part_ids: Mapping[str, str],
) -> tuple[dict[str, PromptPart], DrawContext] | None:
    """Rebuild the world of an earlier scene from its part ids, or None if any part no longer applies.

    Only the scene axes are rebuilt: older scenes also stored location / decor / props here, which are now
    drawn per cut.
    """
    ctx = DrawContext.base(time_slot)
    chosen: dict[str, PromptPart] = {}
    for key in (a for a in SCENE_AXES if a in part_ids):
        part = next((p for p in PARTS.get(key, []) if p.id == part_ids[key]), None)
        if part is None or not ctx.allows(part):
            return None
        ctx.add(part)
        chosen[key] = part
    return chosen, ctx


def draw_cut_parts(
    scene_ctx: DrawContext,
    rng: random.Random | None = None,
    *,
    prefer_break: bool = False,
    avoid_pose_ids: Iterable[str] = (),
    avoid: Mapping[str, Iterable[str]] | None = None,
) -> dict[str, PromptPart]:
    """Draw one cut: where she sits, decor, 1-2 props (prop1, prop2), pose, framing and motion.

    ``avoid`` maps axis -> part ids used by the other cuts on screen (e.g. their locations and framings), so
    the cuts in the pool differ; it only narrows the choice while other candidates remain.
    """
    rng = rng or random.Random()
    ctx = scene_ctx.copy()
    avoid = avoid or {}
    chosen: dict[str, PromptPart] = {}
    for axis in CUT_SETTING_AXES:
        part = draw_part(axis, ctx, rng, avoid_ids=avoid.get(axis, ()))
        if part:
            chosen[axis] = part
    avoid_props = set(avoid.get(PROP_AXIS, ()))
    for i in range(rng.choice(PROPS_PER_SCENE)):
        taken = {p.id for k, p in chosen.items() if k.startswith("prop")}
        pool = [p for p in PARTS.get(PROP_AXIS, []) if p.id not in taken]
        part = draw_part(PROP_AXIS, ctx, rng, avoid_ids=avoid_props, parts={PROP_AXIS: pool})
        if part:
            chosen[f"prop{i + 1}"] = part
    for axis in CUT_AXES:
        avoid_ids = list(avoid_pose_ids) if axis == "pose" else list(avoid.get(axis, ()))
        part = draw_part(axis, ctx, rng, avoid_ids=avoid_ids, only_break=prefer_break and axis == "pose")
        if part:
            chosen[axis] = part
    return chosen


def draw_music_parts(
    time_slot: str,
    rng: random.Random | None = None,
    *,
    avoid: Mapping[str, str] | None = None,
) -> dict[str, PromptPart]:
    """Draw one part per music axis for a song, avoiding the previous song's parts where possible."""
    rng = rng or random.Random()
    ctx = DrawContext.base(time_slot)
    chosen: dict[str, PromptPart] = {}
    for axis in MUSIC_AXES:
        avoid_ids = [avoid[axis]] if avoid and axis in avoid else []
        part = draw_part(axis, ctx, rng, avoid_ids=avoid_ids)
        if part:
            chosen[axis] = part
    return chosen


def pick_bpm(genre: PromptPart | None, rng: random.Random, default: tuple[int, int] = (70, 86)) -> int:
    lo, hi = default
    if genre is not None and "-" in genre.bpm:
        a, b = genre.bpm.split("-", 1)
        lo, hi = int(a), int(b)
    return rng.randint(min(lo, hi), max(lo, hi))


def count_music_combinations() -> int:
    total = 1
    for axis in MUSIC_AXES:
        total *= max(1, len(PARTS.get(axis, [])))
    return total


def count_combinations(time_slots: int = 4) -> int:
    """Upper bound of distinct one-cut prompts (ignores requires/excludes filtering)."""
    total = time_slots
    for axis in SCENE_AXES + CUT_SETTING_AXES + CUT_AXES:
        total *= max(1, len(PARTS.get(axis, [])))
    n = len(PARTS.get(PROP_AXIS, []))
    return total * max(1, n + n * (n - 1) // 2)  # 1 or 2 distinct props
