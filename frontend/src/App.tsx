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
import type { AppStateResponse, PlaybackMode, TimeSlot } from "./types";

const PLAYBACK_MODE_LABELS: Record<PlaybackMode, string> = {
  infinite: "新しく生成（GPU）",
  library: "保存済みをランダム（GPUなし）",
  favorites_only: "お気に入りだけ",
};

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
  const [state, setState] = useState<AppStateResponse | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("favorites");
  const [showPrompts, setShowPrompts] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(true);
  const [hudHidden, setHudHidden] = useState(false);
  const [quitMessage, setQuitMessage] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3600);
  }, []);

  const refreshState = useCallback(async () => {
    const data = await api.getState();
    setState(data);
  }, []);

  useEffect(() => {
    void refreshState();
    const dispose = createStateWebSocket(
      (nextState) => {
        setState(nextState);
      },
      (connected) => {
        setWsConnected(connected);
      },
    );
    return dispose;
  }, [refreshState]);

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
      showToast("お気に入りから外しました。");
    } else {
      await api.saveFavorite(currentScene.scene_id);
      showToast("今のシーンをお気に入りに永久保存しました！");
    }
    await refreshState();
  };

  const handleSkipNext = async () => {
    const res = await api.advanceScene("manual_skip");
    if (res.fallback_used) {
      showToast("次シーン生成中のためフォールバック再生中です。");
    }
    await refreshState();
  };

  const openDrawer = (tab: DrawerTab) => {
    setDrawerTab(tab);
    setDrawerOpen(true);
  };

  if (quitMessage) {
    return (
      <div className="loading-screen">
        <Power size={28} />
        <p>{quitMessage}</p>
      </div>
    );
  }

  if (!state) {
    return (
      <div className="loading-screen">
        <Loader2 size={28} className="spin" />
        <p>Oshi Lo-Fi Radio を起動しています...</p>
      </div>
    );
  }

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
          <label className="live-badge mode-select-wrap" title="再生モード">
            <span className={`live-dot ${bgm.isPlaying ? "on" : ""}`} />
            <select
              className="mode-select"
              aria-label="再生モード"
              value={state.playback_mode}
              onChange={async (e) => {
                const mode = e.target.value as PlaybackMode;
                await api.setPlaybackMode(mode);
                await refreshState();
                showToast(PLAYBACK_MODE_LABELS[mode] + " に切り替えました");
              }}
            >
              {(Object.keys(PLAYBACK_MODE_LABELS) as PlaybackMode[]).map((m) => (
                <option
                  key={m}
                  value={m}
                  disabled={
                    (m === "favorites_only" && state.favorites.length === 0) ||
                    (m === "library" && state.buffer_count + state.favorites.length === 0)
                  }
                >
                  {PLAYBACK_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </label>
          {currentScene && (
            <div className="scene-meta-pill">
              <TimeSlotIcon slot={currentScene.time_slot} />
              <span>{currentScene.time_slot_label || currentScene.time_slot}</span>
              <span className="sep">・</span>
              <strong>{currentScene.action_label || currentScene.action}</strong>
              {currentScene.is_rare && <span className="rare-tag">RARE</span>}
              {currentScene.is_break_scene && <span className="break-tag">BREAK</span>}
            </div>
          )}
        </div>

        <div className="right-hud-cluster">
          <PomodoroWidget hasScene={Boolean(currentScene)} onUnlockToast={showToast} />
          <div className="buffer-pill" title={wsConnected ? state.generation.message : "バックエンドサーバーと切断されています"}>
            {!wsConnected ? (
              <span>サーバー未接続（再接続待機中）</span>
            ) : state.generation.is_running ? (
              <>
                <Loader2 size={14} className="spin" />
                <span>
                  裏生成: {state.generation.step.toUpperCase()} ({Math.round(state.generation.progress * 100)}%)
                </span>
                <button
                  type="button"
                  className="stop-gen-btn"
                  title="GPUでの生成を止める"
                  onClick={async () => {
                    // Stopping = GPU-free mode: cancels the generation, frees VRAM and keeps music playing
                    await api.setPlaybackMode("library");
                    await refreshState();
                    showToast("生成を止めて「保存済みをランダム（GPUなし）」にしました。再開は左上で「新しく生成（GPU）」を選びます。");
                  }}
                >
                  <Square size={11} /> 止める
                </button>
              </>
            ) : state.playback_mode !== "infinite" ? (
              <span>GPU 停止中（保存済み {state.buffer_count + state.favorites.length} シーン）</span>
            ) : nextScene ? (
              <>
                <span className="ready-dot" />
                <span>次シーン準備OK ({nextScene.action_label || nextScene.action})</span>
              </>
            ) : (
              <span>Slot B 待機中</span>
            )}
          </div>
        </div>
      </header>

      {/* Center prompt inspector overlay (optional) */}
      {showPrompts && currentScene && (
        <section className="prompt-card">
          <div className="prompt-card-head">
            <strong>Scene Metadata — {currentScene.scene_id}</strong>
            <span className="muted small">
              mode: {settings?.execution_mode.toUpperCase()} / loops: {currentScene.files.videos.length}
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
      {toast && <div className="toast-banner">{toast}</div>}

      {/* Waiting overlay when no generated scene exists yet (no mock playback) */}
      {!currentScene ? (
        <div className="waiting-gen-card">
          <Loader2 size={26} className="spin accent" />
          <strong>最初のシーンを生成しています...</strong>
          <p className="muted small">
            {state.generation.is_running
              ? `${state.generation.message} (${Math.round(state.generation.progress * 100)}%)`
              : "生成の開始を待っています"}
          </p>
          <div className="progress-track" style={{ width: "260px" }}>
            <div
              className="progress-fill"
              style={{ width: `${Math.max(4, Math.round(state.generation.progress * 100))}%` }}
            />
          </div>
        </div>
      ) : (
        !bgm.isPlaying && (
          <button type="button" className="center-play-cta" onClick={() => void bgm.togglePlay()}>
            <Play size={28} />
            <span>再生して作業をはじめる</span>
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
            aria-label={bgm.isPlaying ? "一時停止" : "再生"}
          >
            {bgm.isPlaying ? <Pause size={20} /> : <Play size={20} />}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => void handleSkipNext()}
            title="次のシーンへクロスフェード遷移"
          >
            <SkipForward size={18} />
          </button>
          <button
            type="button"
            className={`icon-btn ${currentScene?.is_favorite ? "favorited" : ""}`}
            onClick={() => void handleToggleFavorite()}
            title="現在のシーンをお気に入り保存"
          >
            <Heart size={18} fill={currentScene?.is_favorite ? "currentColor" : "none"} />
          </button>
        </div>

        <div className="dock-center">
          <div className="track-meta">
            <span className="track-title">
              {currentScene ? `${currentScene.time_slot_label} — ${currentScene.action_label}` : "No Scene"}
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
            aria-label="BGMシークバー"
          />
        </div>

        <div className="dock-right">
          <div className="volume-box">
            <button type="button" className="icon-btn sm" onClick={bgm.toggleMute} aria-label="ミュート切替">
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
              aria-label="音量"
            />
          </div>

          <button
            type="button"
            className={`icon-btn ${showPrompts ? "active" : ""}`}
            onClick={() => setShowPrompts((v) => !v)}
            title="プロンプト・メタデータ表示"
          >
            <FileText size={17} />
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => openDrawer("favorites")}
            title="お気に入りアーカイブ"
          >
            <Heart size={17} />
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => openDrawer("settings")}
            title="設定・推しキャラ画像"
          >
            <Settings size={17} />
          </button>
          <button
            type="button"
            className="icon-btn quit-btn"
            title="アプリを終了"
            onClick={async () => {
              if (!window.confirm("アプリを終了しますか？（生成も止まります）")) return;
              if (bgm.isPlaying) await bgm.togglePlay();
              try {
                const res = await api.shutdownApp();
                setQuitMessage(
                  res.comfyui_stopped
                    ? "アプリと ComfyUI を終了しました。このタブは閉じて大丈夫です。"
                    : "アプリを終了しました（ComfyUI は別に起動していたので残しています）。このタブは閉じて大丈夫です。",
                );
              } catch {
                setQuitMessage("アプリを終了しました。このタブは閉じて大丈夫です。");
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
      />
    </div>
  );
}
