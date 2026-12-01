export type TimeSlot = "morning" | "daytime" | "evening" | "night";
export type TimeSlotOverride = "auto" | TimeSlot;
export type ExecutionMode = "mock" | "comfyui" | "command";
export type VocalMode = "instrumental" | "english_vocal";
export type PlaybackMode = "infinite" | "library" | "favorites_only";
export type PomodoroPhase = "idle" | "work" | "break";
export type PipelineStep = "idle" | "image" | "video" | "audio" | "finalizing" | "error";
export type GenerationMessageKey =
  | "idle" | "unwatched" | "cancelled" | "upscale" | "image" | "video"
  | "audio" | "finalizing" | "first_ready" | "next_ready" | "error";

export interface PromptSet {
  image: string;
  video: string;
  audio: string;
}

export interface SceneFiles {
  keyframe: string;
  videos: string[];
  audio: string;
}

export interface ScenePayload {
  scene_id: string;
  created_at: string;
  time_slot: TimeSlot;
  action: string;
  unlocked_items: string[];
  prompts: PromptSet;
  files: SceneFiles;
  audio_duration_sec: number;
  is_favorite: boolean;
  source: "preset" | "buffer" | "favorite";
  action_label: string;
  time_slot_label: string;
  is_break_scene: boolean;
  is_rare: boolean;
  scene_parts?: Record<string, string>;
  cut_parts?: Record<string, string>[];
  keyframe_url: string;
  video_urls: string[];
  audio_url: string;
}

export interface WorkerCommandConfig {
  image_command: string;
  video_command: string;
  audio_command: string;
}

export interface AppSettings {
  execution_mode: ExecutionMode;
  time_slot_override: TimeSlotOverride;
  video_width: number;
  video_height: number;
  video_upscale_model: string;
  vocal_mode: VocalMode;
  video_loop_variants: number;
  video_duration_sec: number;
  mock_audio_duration_sec: number;
  crossfade_sec: number;
  fade_out_lead_sec: number;
  auto_generate_next: boolean;
  selected_character: string | null;
  worker_commands: WorkerCommandConfig;
}

export interface UserState {
  total_work_seconds: number;
  playback_mode: PlaybackMode;
  settings: AppSettings;
}

export interface GenerationStatus {
  is_running: boolean;
  step: PipelineStep;
  progress: number;
  // The current stage fills the bar from `progress` to `progress_to` over about stage_expected_sec
  progress_to: number;
  stage_expected_sec: number;
  stage_elapsed_sec: number;
  remaining_after_stage_sec: number;
  message_key: GenerationMessageKey;
  message_params: Record<string, string | number>;
  target_scene_id: string | null;
  last_error: string | null;
  completed_count: number;
}

export interface PomodoroStatus {
  phase: PomodoroPhase;
  work_minutes: number;
  break_minutes: number;
  remaining_seconds: number;
  is_running: boolean;
}

export interface AppStateResponse {
  current_scene: ScenePayload | null;
  next_scene: ScenePayload | null;
  playback_mode: PlaybackMode;
  generation: GenerationStatus;
  pomodoro: PomodoroStatus;
  user_state: UserState;
  favorites: ScenePayload[];
  buffer_count: number;
  presets: ScenePayload[];
  characters: string[];
  current_time_slot: TimeSlot;
}
