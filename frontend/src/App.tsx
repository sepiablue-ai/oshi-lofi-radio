import { useCallback, useEffect, useState } from "react";
import {
  FileText,
  Heart,
  Loader2,
  Moon,
  Pause,
  Play,
  Settings,
  SkipForward,
  Sun,
  Sunrise,
  Sunset,
  Volume2,
  VolumeX,
  Square,
  Power,
} from "lucide-react";
import { api, createStateWebSocket } from "./api";
import { PomodoroWidget } from "./components/PomodoroWidget";
import { SideDrawer, type DrawerTab } from "./components/SideDrawer";
import { VideoStage } from "./components/VideoStage";
import { useBgmPlayer } from "./hooks/useBgmPlayer";
import { useGenerationProgress } from "./hooks/useGenerationProgress";
import {
  executionModeLabels,
  formatRemaining,
  generationLabel,
  initialLanguage,
  playbackModeLabels,
  saveLanguage,
  sceneLabel,
  translate,
  type Language,
  type MessageKey,
  type MessageParams,
  type PromptLabels,
  type ShowToast,
  type Translate,
} from "./i18n";
import type { AppStateResponse, PlaybackMode, TimeSlot } from "./types";

function TimeSlotIcon({ slot }: { slot: TimeSlot }) {
  switch (slot) {
    case "morning":
      return <Sunrise size={15} />;
    case "daytime":
      return <Sun size={15} />;
    case "evening":
      return <Sunset size={15} />;
    default:
      return <Moon size={15} />;
  }
}

function formatTime(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

export function App() {
  const [language, setLanguage] = useState(initialLanguage);
  const [promptLabels, setPromptLabels] = useState<PromptLabels>({});
  const [state, setState] = useState<AppStateResponse | null>(null);
  // when the state arrived: the progress bar adds the time since then to the stage's elapsed time
  const [stateReceivedAt, setStateReceivedAt] = useState(() => Date.now());
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("favorites");
  const [showPrompts, setShowPrompts] = useState(false);
  const [toast, setToast] = useState<{ key: MessageKey; params?: MessageParams } | null>(null);
  const [wsConnected, setWsConnected] = useState(true);
  const [hudHidden, setHudHidden] = useState(false);
  const [quitMessage, setQuitMessage] = useState<MessageKey | null>(null);

  const t: Translate = (key, params) => translate(language, key, params);

  const showToast = useCallback<ShowToast>((key, params) => {
    const msg = { key, params };
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3600);
  }, []);

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = translate(language, "appTitle");
  }, [language]);

  const changeLanguage = (next: Language) => {
    saveLanguage(next);
    setLanguage(next);
  };

  const refreshState = useCallback(async () => {
    const data = await api.getState();
    setState(data);
    setStateReceivedAt(Date.now());
  }, []);

  useEffect(() => {
    void refreshState().catch(() => setWsConnected(false));
    const dispose = createStateWebSocket(
      (nextState) => {
        setState(nextState);
        setStateReceivedAt(Date.now());
      },
      (connected) => {
        setWsConnected(connected);
      },
    );
    return dispose;
  }, [refreshState]);

  useEffect(() => {
    if (!wsConnected) return;
    void api.getPromptLabels().then(setPromptLabels).catch(console.error);
  }, [wsConnected]);

  const currentScene = state?.current_scene ?? null;
  const nextScene = state?.next_scene ?? null;
  const settings = state?.user_state.settings;

  const handleTrackEnding = useCallback(async (): Promise<boolean> => {
    const prevId = currentScene?.scene_id;
    const res = await api.advanceScene("track_end", false, prevId ?? null);
    await refreshState();
    return Boolean(res.current_scene && res.current_scene.scene_id !== prevId);
  }, [currentScene?.scene_id, refreshState]);

  const bgm = useBgmPlayer({
    scene: currentScene,
    fadeOutLeadSec: settings?.fade_out_lead_sec ?? 3.0,
    onTrackEnding: handleTrackEnding,
  });

  // Count passive work time every 60s only when Pomodoro timer is NOT running (avoid double-counting)
  useEffect(() => {
    if (!bgm.isPlaying || state?.pomodoro.is_running) return;
    const id = window.setInterval(() => {
      void api.sendWorkHeartbeat(60);
    }, 60000);
    return () => window.clearInterval(id);
  }, [bgm.isPlaying, state?.pomodoro.is_running, refreshState, showToast]);

  // Auto-fade HUD after 3s of mouse inactivity while playing
  useEffect(() => {
    if (!bgm.isPlaying || drawerOpen || showPrompts) {
      setHudHidden(false);
      return;
    }
    let timer = window.setTimeout(() => setHudHidden(true), 3200);
    const wake = () => {
      setHudHidden(false);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setHudHidden(true), 3200);
    };
    window.addEventListener("mousemove", wake);
    window.addEventListener("pointerdown", wake);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("mousemove", wake);
      window.removeEventListener("pointerdown", wake);
    };
  }, [bgm.isPlaying, drawerOpen, showPrompts]);

  const handleToggleFavorite = async () => {
    if (!currentScene) return;
    if (currentScene.is_favorite) {
      await api.deleteFavorite(currentScene.scene_id);
      showToast("favoriteRemoved");
    } else {
      await api.saveFavorite(currentScene.scene_id);
      showToast("favoriteAdded");
    }
    await refreshState();
  };

  const handleSkipNext = async () => {
    const res = await api.advanceScene("manual_skip");
    if (res.fallback_used) {
      showToast("fallbackPlaying");
    }
    await refreshState();
  };

  const openDrawer = (tab: DrawerTab) => {
    setDrawerTab(tab);
    setDrawerOpen(true);
  };

  const { progress: liveProgress, remainingSec } = useGenerationProgress(state?.generation, stateReceivedAt);

  if (quitMessage) {
    return (
      <div className="loading-screen">
        <Power size={28} />
        <p>{t(quitMessage)}</p>
      </div>
    );
  }

  if (!state) {
    return (
      <div className="loading-screen">
        <Loader2 size={28} className="spin" />
        <p>{t(wsConnected ? "loading" : "disconnected")}</p>
      </div>
    );
  }

  const currentLabel = currentScene ? sceneLabel(currentScene, promptLabels, language, t) : "";
  const generation = state.generation;
  const generationStatus = generationLabel(generation, promptLabels, language, t);
  const progress = Math.round(liveProgress * 100);
  // "Generating video (62% · about 2 min left)"
  const progressText = (status: string) =>
    remainingSec === null
      ? t("progressPercent", { status, percent: progress })
      : remainingSec < 10
        ? t("progressAlmostDone", { status, percent: progress })
        : t("progressRemaining", { status, percent: progress, time: formatRemaining(remainingSec, t) });

  return (
    <div className={`app-shell ${hudHidden ? "hud-faded" : ""}`}>
      <VideoStage
        scene={currentScene}
        crossfadeSec={settings?.crossfade_sec ?? 1.5}
        isPlaying={bgm.isPlaying}
        currentTime={bgm.currentTime}
        duration={bgm.duration}
      />

      {/* Top HUD */}
      <header className="top-hud">
        <div className="brand-cluster">
          <label className="live-badge mode-select-wrap" title={t("playbackMode")}>
            <span className={`live-dot ${bgm.isPlaying ? "on" : ""}`} />
            <select
              className="mode-select"
              aria-label={t("playbackMode")}
              value={state.playback_mode}
              onChange={async (e) => {
                const mode = e.target.value as PlaybackMode;
                await api.setPlaybackMode(mode);
                await refreshState();
                showToast("modeChanged");
              }}
            >
              {(Object.keys(playbackModeLabels) as PlaybackMode[]).map((m) => (
                <option
                  key={m}
                  value={m}
                  disabled={
                    (m === "favorites_only" && state.favorites.length === 0) ||
                    (m === "library" && state.buffer_count + state.favorites.length === 0)
                  }
                >
                  {t(playbackModeLabels[m])}
                </option>
              ))}
            </select>
          </label>
          {currentScene && (
            <div className="scene-meta-pill">
              <TimeSlotIcon slot={currentScene.time_slot} />
              <span>{t(currentScene.time_slot)}</span>
              <span className="sep">{t("detailSeparator")}</span>
              <strong>{currentLabel}</strong>
              {currentScene.is_rare && <span className="rare-tag">{t("rare")}</span>}
              {currentScene.is_break_scene && <span className="break-tag">{t("breakBadge")}</span>}
            </div>
          )}
        </div>

        <div className="right-hud-cluster">
          <PomodoroWidget hasScene={Boolean(currentScene)} onUnlockToast={showToast} t={t} />
          <div className="buffer-pill" title={wsConnected ? generationStatus : t("disconnected")}>
            {!wsConnected ? (
              <span>{t("disconnected")}</span>
            ) : generation.is_running ? (
              <>
                <Loader2 size={14} className="spin" />
                <span>
                  {progressText(t(`step_${generation.step}`))}
                </span>
                <button
                  type="button"
                  className="stop-gen-btn"
                  title={t("stopGpu")}
                  onClick={async () => {
                    // Stopping = GPU-free mode: cancels the generation, frees VRAM and keeps music playing
                    await api.setPlaybackMode("library");
                    await refreshState();
                    showToast("switchedToLibrary");
                  }}
                >
                  <Square size={11} /> {t("stop")}
                </button>
              </>
            ) : generation.step === "error" ? (
              <span>{generationStatus}</span>
            ) : state.playback_mode !== "infinite" ? (
              <span>{t("gpuOff", { count: state.buffer_count + state.favorites.length })}</span>
            ) : nextScene ? (
              <>
                <span className="ready-dot" />
                <span>{t("nextReady", { action: sceneLabel(nextScene, promptLabels, language, t) })}</span>
              </>
            ) : (
              <span>{t("nextWaiting")}</span>
            )}
          </div>
        </div>
      </header>

      {/* Center prompt inspector overlay (optional) */}
      {showPrompts && currentScene && (
        <section className="prompt-card">
          <div className="prompt-card-head">
            <strong>{t("metadata", { id: currentScene.scene_id })}</strong>
            <span className="muted small">
              {t("metadataMode", {
                mode: t(executionModeLabels[state.user_state.settings.execution_mode]),
                count: currentScene.files.videos.length,
              })}
            </span>
          </div>
          <div className="prompt-row">
            <span className="prompt-tag">P-H3-Image</span>
            <p>{currentScene.prompts.image}</p>
          </div>
          <div className="prompt-row">
            <span className="prompt-tag">pi-H3 fl2va</span>
            <p>{currentScene.prompts.video}</p>
          </div>
          <div className="prompt-row">
            <span className="prompt-tag">YuE2 BGM</span>
            <p>{currentScene.prompts.audio}</p>
          </div>
        </section>
      )}

      {/* Toast */}
      {toast && <div className="toast-banner">{t(toast.key, toast.params)}</div>}

      {/* Waiting overlay when no generated scene exists yet (no mock playback) */}
      {!currentScene ? (
        <div className="waiting-gen-card">
          <Loader2 size={26} className="spin accent" />
          <strong>{t(generation.is_running ? "firstSceneGenerating" : "firstScene")}</strong>
          <p className="muted small">
            {generation.is_running
              ? progressText(generationStatus)
              : t(generation.step === "error" ? "generation_error" : "waitingToGenerate")}
          </p>
          <div className="progress-track" style={{ width: "260px" }}>
            <div
              className="progress-fill"
              style={{ width: `${Math.max(4, progress)}%` }}
            />
          </div>
        </div>
      ) : (
        !bgm.isPlaying && (
          <button type="button" className="center-play-cta" onClick={() => void bgm.togglePlay()}>
            <Play size={28} />
            <span>{t("playAndFocus")}</span>
          </button>
        )
      )}

      {/* Bottom Player Dock */}
      <footer className="bottom-dock">
        <div className="dock-left">
          <button
            type="button"
            className="play-btn"
            onClick={() => void bgm.togglePlay()}
            aria-label={t(bgm.isPlaying ? "pause" : "play")}
          >
            {bgm.isPlaying ? <Pause size={20} /> : <Play size={20} />}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => void handleSkipNext()}
            title={t("skip")}
          >
            <SkipForward size={18} />
          </button>
          <button
            type="button"
            className={`icon-btn ${currentScene?.is_favorite ? "favorited" : ""}`}
            onClick={() => void handleToggleFavorite()}
            title={t(currentScene?.is_favorite ? "removeFavorite" : "saveFavorite")}
          >
            <Heart size={18} fill={currentScene?.is_favorite ? "currentColor" : "none"} />
          </button>
        </div>

        <div className="dock-center">
          <div className="track-meta">
            <span className="track-title">
              {currentScene ? `${t(currentScene.time_slot)} — ${currentLabel}` : t("noScene")}
            </span>
            <span className="track-time">
              {formatTime(bgm.currentTime)} / {formatTime(bgm.duration)}
            </span>
          </div>
          <input
            type="range"
            className="seek-bar"
            min={0}
            max={Math.max(1, bgm.duration)}
            step={0.5}
            value={Math.min(bgm.currentTime, bgm.duration || 1)}
            onChange={(e) => bgm.seek(Number(e.target.value))}
            aria-label={t("seek")}
          />
        </div>

        <div className="dock-right">
          <div className="volume-box">
            <button type="button" className="icon-btn sm" onClick={bgm.toggleMute} aria-label={t("mute")}>
              {bgm.isMuted || bgm.volume === 0 ? <VolumeX size={16} /> : <Volume2 size={16} />}
            </button>
            <input
              type="range"
              className="volume-slider"
              min={0}
              max={1}
              step={0.02}
              value={bgm.isMuted ? 0 : bgm.volume}
              onChange={(e) => bgm.setVolume(Number(e.target.value))}
              aria-label={t("volume")}
            />
          </div>

          <button
            type="button"
            className={`icon-btn ${showPrompts ? "active" : ""}`}
            onClick={() => setShowPrompts((v) => !v)}
            title={t("showMetadata")}
          >
            <FileText size={17} />
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => openDrawer("favorites")}
            title={t("favoritesArchive")}
          >
            <Heart size={17} />
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => openDrawer("settings")}
            title={t("openSettings")}
          >
            <Settings size={17} />
          </button>
          <button
            type="button"
            className="icon-btn quit-btn"
            title={t("quit")}
            onClick={async () => {
              if (!window.confirm(t("quitConfirm"))) return;
              if (bgm.isPlaying) await bgm.togglePlay();
              try {
                const res = await api.shutdownApp();
                setQuitMessage(
                  res.comfyui_stopped
                    ? "quitWithComfy"
                    : "quitAppOnly",
                );
              } catch {
                setQuitMessage("quitMessage");
              }
            }}
          >
            <Power size={17} />
          </button>
        </div>
      </footer>

      <SideDrawer
        open={drawerOpen}
        tab={drawerTab}
        onTabChange={setDrawerTab}
        onClose={() => setDrawerOpen(false)}
        state={state}
        onRefresh={refreshState}
        onToast={showToast}
        language={language}
        onLanguageChange={changeLanguage}
        promptLabels={promptLabels}
        t={t}
      />
    </div>
  );
}
