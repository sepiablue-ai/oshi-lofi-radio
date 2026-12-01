from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from backend.config import DEFAULT_COMFYUI_OUTPUT_DIR

TimeSlot = Literal["morning", "daytime", "evening", "night"]
TimeSlotOverride = Literal["auto", "morning", "daytime", "evening", "night"]
ExecutionMode = Literal["mock", "comfyui", "command"]
VocalMode = Literal["instrumental", "english_vocal"]
# infinite: generate new scenes; library: random replay of saved scenes without the GPU; favorites_only: favorites
PlaybackMode = Literal["infinite", "library", "favorites_only"]
PomodoroPhase = Literal["idle", "work", "break"]
PipelineStep = Literal["idle", "image", "video", "audio", "finalizing", "error"]
GenerationMessageKey = Literal[
    "idle", "unwatched", "cancelled", "upscale", "image", "video",
    "audio", "finalizing", "first_ready", "next_ready", "error",
]


class PromptSet(BaseModel):
    image: str
    video: str
    audio: str


class SceneFiles(BaseModel):
    keyframe: str = "keyframe.png"
    videos: list[str] = Field(default_factory=lambda: ["loop_01.mp4"])
    audio: str = "bgm.flac"


class SceneMeta(BaseModel):
    scene_id: str
    created_at: str
    time_slot: TimeSlot
    action: str
    unlocked_items: list[str] = Field(default_factory=list)  # legacy (item unlocks were removed)
    prompts: PromptSet
    files: SceneFiles
    audio_duration_sec: float
    is_favorite: bool = False
    # Extended UI/runtime metadata
    source: Literal["preset", "buffer", "favorite"] = "buffer"
    action_label: str = ""
    time_slot_label: str = ""
    is_break_scene: bool = False
    is_rare: bool = False
    # Prompt parts drawn from assets/prompts/*.md: scene axes + one dict per cut (axis -> part id)
    scene_parts: dict[str, str] = Field(default_factory=dict)
    cut_parts: list[dict[str, str]] = Field(default_factory=list)
    parts_summary: str = ""
    character: str = ""


class ScenePayload(SceneMeta):
    """Scene metadata enriched with browser-accessible media URLs."""

    keyframe_url: str
    video_urls: list[str]
    audio_url: str


class WorkerCommandConfig(BaseModel):
    image_command: str = ""
    video_command: str = ""
    audio_command: str = ""


class AppSettings(BaseModel):
    execution_mode: ExecutionMode = "mock"
    time_slot_override: TimeSlotOverride = "auto"
    video_width: int = Field(default=1216, ge=512, le=2048)
    video_height: int = Field(default=832, ge=512, le=2048)
    video_upscale_model: str = "none"
    vocal_mode: VocalMode = "instrumental"
    video_loop_variants: int = Field(default=3, ge=1, le=5)
    video_duration_sec: float = Field(default=5.0, ge=2.0, le=10.0)
    mock_audio_duration_sec: float = Field(default=200.0, ge=8.0, le=300.0)
    crossfade_sec: float = Field(default=1.5, ge=0.5, le=4.0)
    fade_out_lead_sec: float = Field(default=3.0, ge=1.0, le=10.0)
    auto_generate_next: bool = True
    selected_character: str | None = None
    comfyui_url: str = "http://127.0.0.1:8195"
    comfyui_output_dir: str = DEFAULT_COMFYUI_OUTPUT_DIR
    worker_commands: WorkerCommandConfig = Field(default_factory=WorkerCommandConfig)


class UserState(BaseModel):
    total_work_seconds: int = 0
    playback_mode: PlaybackMode = "infinite"
    settings: AppSettings = Field(default_factory=AppSettings)


class GenerationStatus(BaseModel):
    is_running: bool = False
    step: PipelineStep = "idle"
    progress: float = 0.0
    # The bar is split by each stage's expected time. While a stage runs, the browser moves the bar from
    # `progress` toward `progress_to` by stage_elapsed_sec / stage_expected_sec, so it keeps moving during a
    # ~100 s video instead of sitting at one value.
    progress_to: float = 0.0
    stage_started_at: float | None = Field(default=None, exclude=True)
    stage_expected_sec: float = 0.0
    remaining_after_stage_sec: float = 0.0
    message_key: GenerationMessageKey = "idle"
    message_params: dict[str, str | int] = Field(default_factory=dict)
    target_scene_id: str | None = None
    last_error: str | None = None
    completed_count: int = 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def stage_elapsed_sec(self) -> float:
        return max(0.0, time.time() - self.stage_started_at) if self.stage_started_at is not None else 0.0

    def set_message(self, key: GenerationMessageKey, **params: str | int) -> None:
        self.message_key = key
        self.message_params = params


class PomodoroStatus(BaseModel):
    phase: PomodoroPhase = "idle"
    work_minutes: int = 25
    break_minutes: int = 5
    remaining_seconds: int = 25 * 60
    is_running: bool = False


class AppStateResponse(BaseModel):
    current_scene: ScenePayload | None
    next_scene: ScenePayload | None
    playback_mode: PlaybackMode
    generation: GenerationStatus
    pomodoro: PomodoroStatus
    user_state: UserState
    favorites: list[ScenePayload]
    buffer_count: int  # finished generated scenes; only the number is shown, so the list is not sent
    presets: list[ScenePayload]
    characters: list[str]
    current_time_slot: TimeSlot


class SettingsPatch(BaseModel):
    execution_mode: ExecutionMode | None = None
    time_slot_override: TimeSlotOverride | None = None
    video_width: int | None = Field(default=None, ge=512, le=2048)
    video_height: int | None = Field(default=None, ge=512, le=2048)
    video_upscale_model: str | None = None
    vocal_mode: VocalMode | None = None
    video_loop_variants: int | None = Field(default=None, ge=1, le=5)
    video_duration_sec: float | None = Field(default=None, ge=2.0, le=10.0)
    mock_audio_duration_sec: float | None = Field(default=None, ge=8.0, le=300.0)
    crossfade_sec: float | None = Field(default=None, ge=0.5, le=4.0)
    fade_out_lead_sec: float | None = Field(default=None, ge=1.0, le=10.0)
    auto_generate_next: bool | None = None
    selected_character: str | None = None
    comfyui_url: str | None = None
    comfyui_output_dir: str | None = None
    worker_commands: WorkerCommandConfig | None = None


class WorkHeartbeatRequest(BaseModel):
    elapsed_seconds: int = Field(ge=1, le=600)


class PlaybackModeRequest(BaseModel):
    mode: PlaybackMode


class PomodoroUpdateRequest(BaseModel):
    phase: PomodoroPhase
    is_running: bool = True
    remaining_seconds: int | None = None
    work_minutes: int | None = None
    break_minutes: int | None = None


class AdvanceRequest(BaseModel):
    reason: Literal["track_end", "manual_skip", "pomodoro_break", "mode_switch"] = "track_end"
    prefer_break: bool = False
    # the scene the caller was playing; with several tabs open only the first track end advances
    scene_id: str | None = None


class GenerateRequest(BaseModel):
    prefer_break: bool = False
    time_slot: TimeSlot | None = None
    force: bool = False
