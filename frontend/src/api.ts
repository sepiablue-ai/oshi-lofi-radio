import type {
  AppSettings,
  AppStateResponse,
  PlaybackMode,
  PomodoroPhase,
  ScenePayload,
  TimeSlot,
} from "./types";
import type { PromptLabels } from "./i18n";

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
  }
}

async function jsonResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text();
    throw new ApiError(res.status, text || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  return jsonResponse<T>(res);
}

export const api = {
  getState: () => jsonFetch<AppStateResponse>("/api/state"),
  getPromptLabels: () => jsonFetch<PromptLabels>("/api/prompt-labels"),

  advanceScene: (
    reason: "track_end" | "manual_skip" | "pomodoro_break" = "track_end",
    preferBreak = false,
    sceneId: string | null = null,
  ) =>
    jsonFetch<{
      current_scene: ScenePayload | null;
      next_scene: ScenePayload | null;
      fallback_used: boolean;
      fallback_reason: string;
    }>("/api/player/advance", {
      method: "POST",
      body: JSON.stringify({ reason, prefer_break: preferBreak, scene_id: sceneId }),
    }),

  selectScene: (sceneId: string) =>
    jsonFetch<{ current_scene: ScenePayload }>(`/api/player/select/${encodeURIComponent(sceneId)}`, {
      method: "POST",
    }),

  setPlaybackMode: (mode: PlaybackMode) =>
    jsonFetch<AppStateResponse>("/api/player/mode", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  triggerGeneration: (opts?: { prefer_break?: boolean; time_slot?: TimeSlot; force?: boolean }) =>
    jsonFetch<{ started: boolean }>("/api/generation/trigger", {
      method: "POST",
      body: JSON.stringify(opts ?? {}),
    }),

  shutdownApp: () =>
    jsonFetch<{ shutting_down: boolean; comfyui_stopped: boolean }>("/api/app/shutdown", { method: "POST" }),

  cancelGeneration: () =>
    jsonFetch("/api/generation/cancel", { method: "POST" }),

  saveFavorite: (sceneId: string) =>
    jsonFetch<{ favorite: ScenePayload }>(`/api/favorites/${encodeURIComponent(sceneId)}`, {
      method: "POST",
    }),

  deleteFavorite: (sceneId: string) =>
    jsonFetch<{ deleted: boolean }>(`/api/favorites/${encodeURIComponent(sceneId)}`, {
      method: "DELETE",
    }),

  sendWorkHeartbeat: (elapsedSeconds: number) =>
    jsonFetch("/api/work/heartbeat", {
      method: "POST",
      body: JSON.stringify({ elapsed_seconds: elapsedSeconds }),
    }),

  updatePomodoro: (payload: {
    phase: PomodoroPhase;
    is_running: boolean;
    remaining_seconds?: number;
  }) =>
    jsonFetch("/api/pomodoro/state", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  patchSettings: (patch: Partial<AppSettings>) =>
    jsonFetch<{ settings: AppSettings }>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  uploadCharacter: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch("/api/character/upload", { method: "POST", body: form });
    return jsonResponse<{ filename: string; characters: string[] }>(res);
  },
};

export function createStateWebSocket(
  onState: (state: AppStateResponse, event?: string, extra?: Record<string, unknown>) => void,
  onConnectionChange?: (connected: boolean) => void,
): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let retryTimer: number | undefined;

  const connect = () => {
    if (closed) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/ws`;
    ws = new WebSocket(url);
    ws.onopen = () => onConnectionChange?.(true);
    ws.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data);
        if (parsed.state) {
          onState(parsed.state as AppStateResponse, parsed.event, parsed.extra);
        } else if (parsed.user_state) {
          onState(parsed as AppStateResponse, "initial");
        }
      } catch {
        // Ignore malformed packets
      }
    };
    ws.onclose = () => {
      onConnectionChange?.(false);
      if (!closed) {
        retryTimer = window.setTimeout(connect, 2000);
      }
    };
  };

  connect();
  return () => {
    closed = true;
    if (retryTimer) window.clearTimeout(retryTimer);
    ws?.close();
  };
}
