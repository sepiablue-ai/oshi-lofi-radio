import { useState } from "react";
import {
  Globe,
  Heart,
  ImagePlus,
  Play,
  RefreshCw,
  Settings,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { api, ApiError } from "../api";
import {
  LANGUAGES,
  executionModeLabels,
  sceneLabel,
  type Language,
  type PromptLabels,
  type ShowToast,
  type Translate,
} from "../i18n";
import type {
  AppStateResponse,
  ExecutionMode,
  TimeSlotOverride,
  VocalMode,
} from "../types";

export type DrawerTab = "favorites" | "settings";

interface SideDrawerProps {
  open: boolean;
  tab: DrawerTab;
  onTabChange: (tab: DrawerTab) => void;
  onClose: () => void;
  state: AppStateResponse;
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
  language: Language;
  onLanguageChange: (language: Language) => void;
  promptLabels: PromptLabels;
  t: Translate;
}

export function SideDrawer({
  open,
  tab,
  onTabChange,
  onClose,
  state,
  onRefresh,
  onToast,
  language,
  onLanguageChange,
  promptLabels,
  t,
}: SideDrawerProps) {
  const [busy, setBusy] = useState(false);
  const [vidWidth, setVidWidth] = useState(state.user_state.settings.video_width ?? 1216);
  const [vidHeight, setVidHeight] = useState(state.user_state.settings.video_height ?? 832);
  const [imgCmd, setImgCmd] = useState(state.user_state.settings.worker_commands.image_command);
  const [vidCmd, setVidCmd] = useState(state.user_state.settings.worker_commands.video_command);
  const [audCmd, setAudCmd] = useState(state.user_state.settings.worker_commands.audio_command);

  if (!open) return null;


  const handleUploadCharacter = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const res = await api.uploadCharacter(file);
      onToast("uploadedImage", { filename: res.filename });
      await onRefresh();
    } catch (err) {
      onToast(err instanceof ApiError && err.status === 400 ? "unsupportedImage" : "uploadFailed");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCommands = async () => {
    setBusy(true);
    try {
      await api.patchSettings({
        worker_commands: {
          image_command: imgCmd,
          video_command: vidCmd,
          audio_command: audCmd,
        },
      });
      onToast("commandsSaved");
      await onRefresh();
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="side-drawer">
      <div className="drawer-header">
        <div className="drawer-tabs">
          <button
            type="button"
            className={tab === "favorites" ? "active" : ""}
            onClick={() => onTabChange("favorites")}
          >
            <Heart size={15} /> {t("favoritesCount", { count: state.favorites.length })}
          </button>
          <button
            type="button"
            className={tab === "settings" ? "active" : ""}
            onClick={() => onTabChange("settings")}
          >
            <Settings size={15} /> {t("settings")}
          </button>
        </div>
        <button type="button" className="icon-btn sm" onClick={onClose} aria-label={t("close")}>
          <X size={16} />
        </button>
      </div>

      <div className="drawer-body">
        {tab === "favorites" && (
          <div className="drawer-section">
            <div className="setting-label">{t("savedCount", { count: state.buffer_count })}</div>
            <div className="mode-options">
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "infinite" ? "active" : ""}`}
                disabled={busy || false}
                onClick={async () => {
                  await api.setPlaybackMode("infinite");
                  await onRefresh();
                  onToast("modeChanged");
                }}
              >
                <strong>{t("generateContinuously")}</strong>
                <span className="muted small">{t("generateContinuouslyDescription")}</span>
              </button>
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "library" ? "active" : ""}`}
                disabled={busy || (state.buffer_count + state.favorites.length === 0)}
                onClick={async () => {
                  await api.setPlaybackMode("library");
                  await onRefresh();
                  onToast("modeChanged");
                }}
              >
                <strong>{t("shuffleSaved")}</strong>
                <span className="muted small">{t("shuffleSavedDescription")}</span>
              </button>
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "favorites_only" ? "active" : ""}`}
                disabled={busy || (state.favorites.length === 0)}
                onClick={async () => {
                  await api.setPlaybackMode("favorites_only");
                  await onRefresh();
                  onToast("modeChanged");
                }}
              >
                <strong>{t("favoritesOnly")}</strong>
                <span className="muted small">{t("favoritesOnlyDescription")}</span>
              </button>
            </div>

            {state.favorites.length === 0 ? (
              <p className="empty-note">
                {t("noFavorites")}
              </p>
            ) : (
              <div className="scene-list">
                {state.favorites.map((fav) => (
                  <div key={fav.scene_id} className="scene-card">
                    <img src={fav.keyframe_url} alt="" className="scene-thumb" />
                    <div className="scene-card-info">
                      <div className="scene-card-title">{sceneLabel(fav, promptLabels, language, t)}</div>
                      <div className="muted small">
                        {t(fav.time_slot)}{t("detailSeparator")}{t("seconds", { count: Math.round(fav.audio_duration_sec) })}
                      </div>
                    </div>
                    <div className="scene-card-actions">
                      <button
                        type="button"
                        className="icon-btn sm"
                        title={t("playFavorite")}
                        onClick={async () => {
                          await api.selectScene(fav.scene_id);
                          await onRefresh();
                        }}
                      >
                        <Play size={14} />
                      </button>
                      <button
                        type="button"
                        className="icon-btn sm danger"
                        title={t("removeFavorite")}
                        onClick={async () => {
                          await api.deleteFavorite(fav.scene_id);
                          await onRefresh();
                        }}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "settings" && (
          <div className="drawer-section">
            <div className="setting-group">
              <label className="setting-label language-setting-label" htmlFor="display-language">
                <Globe size={14} aria-hidden="true" /> {t("language")}
              </label>
              <select
                id="display-language"
                className="select-input"
                value={language}
                onChange={(e) => onLanguageChange(e.target.value as Language)}
              >
                <option value="ja" lang="ja">{LANGUAGES.ja}</option>
                <option value="en" lang="en">{LANGUAGES.en}</option>
              </select>
            </div>
            <div className="setting-group">
              <label className="setting-label">{t("referenceImage")}</label>
              <div className="upload-row">
                <label className="pill-btn">
                  <ImagePlus size={14} /> {t("chooseImage")}
                  <input type="file" accept=".png,.jpg,.jpeg,.webp" hidden onChange={handleUploadCharacter} />
                </label>
                <span className="muted small">
                  {state.user_state.settings.selected_character ?? t("defaultImage")}
                </span>
              </div>
              {state.characters.length > 0 && (
                <select
                  className="select-input"
                  value={state.user_state.settings.selected_character ?? ""}
                  onChange={async (e) => {
                    await api.patchSettings({ selected_character: e.target.value || null });
                    await onRefresh();
                  }}
                >
                  <option value="">{t("defaultOption")}</option>
                  {state.characters.map((ch) => (
                    <option key={ch} value={ch}>
                      {ch}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="setting-group">
              <label className="setting-label" htmlFor="scene-time">{t("timeOverride")}</label>
              <select
                id="scene-time"
                className="select-input"
                value={state.user_state.settings.time_slot_override}
                onChange={async (e) => {
                  await api.patchSettings({ time_slot_override: e.target.value as TimeSlotOverride });
                  await onRefresh();
                }}
              >
                <option value="auto">{t("automaticTime")}</option>
                <option value="morning">{t("morning")}</option>
                <option value="daytime">{t("daytime")}</option>
                <option value="evening">{t("evening")}</option>
                <option value="night">{t("night")}</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label" htmlFor="generation-engine">{t("generationEngine")}</label>
              <select
                id="generation-engine"
                className="select-input"
                value={state.user_state.settings.execution_mode}
                onChange={async (e) => {
                  await api.patchSettings({ execution_mode: e.target.value as ExecutionMode });
                  await onRefresh();
                }}
              >
                {(Object.keys(executionModeLabels) as ExecutionMode[]).map((mode) => (
                  <option key={mode} value={mode}>{t(executionModeLabels[mode])}</option>
                ))}
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">{t("videoResolution")}</label>
              <div className="button-row">
                <input
                  type="number"
                  className="text-input"
                  style={{ width: "105px" }}
                  min={512}
                  max={2048}
                  step={32}
                  value={vidWidth}
                  onChange={(e) => setVidWidth(Number(e.target.value))}
                  aria-label={t("width")}
                />
                <span>×</span>
                <input
                  type="number"
                  className="text-input"
                  style={{ width: "105px" }}
                  min={512}
                  max={2048}
                  step={32}
                  value={vidHeight}
                  onChange={(e) => setVidHeight(Number(e.target.value))}
                  aria-label={t("height")}
                />
                <button
                  type="button"
                  className="pill-btn primary"
                  disabled={busy}
                  onClick={async () => {
                    const w = Math.max(512, Math.min(2048, Math.round(vidWidth / 32) * 32));
                    const h = Math.max(512, Math.min(2048, Math.round(vidHeight / 32) * 32));
                    setVidWidth(w);
                    setVidHeight(h);
                    await api.patchSettings({ video_width: w, video_height: h });
                    await onRefresh();
                    onToast("resolutionChanged", { width: w, height: h });
                  }}
                >
                  {t("apply")}
                </button>
              </div>
              <div className="button-row">
                {[
                  [1216, 832],
                  [1280, 704],
                  [1024, 576],
                ].map(([pw, ph]) => (
                  <button
                    key={`${pw}x${ph}`}
                    type="button"
                    className="pill-btn"
                    onClick={async () => {
                      setVidWidth(pw);
                      setVidHeight(ph);
                      await api.patchSettings({ video_width: pw, video_height: ph });
                      await onRefresh();
                      onToast("resolutionChanged", { width: pw, height: ph });
                    }}
                  >
                    {pw}×{ph}
                  </button>
                ))}
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label" htmlFor="music-vocals">{t("vocals")}</label>
              <select
                id="music-vocals"
                className="select-input"
                value={state.user_state.settings.vocal_mode ?? "instrumental"}
                onChange={async (e) => {
                  const mode = e.target.value as VocalMode;
                  await api.patchSettings({ vocal_mode: mode });
                  await onRefresh();
                  onToast("vocalsChanged");
                }}
              >
                <option value="instrumental">{t("vocalInstrumental")}</option>
                <option value="english_vocal">{t("vocalEnglish")}</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">{t("trackStructure")}</label>
              <div className="button-row">
                <select
                  className="select-input"
                  aria-label={t("trackLength")}
                  style={{ width: "48%" }}
                  value={Math.round(state.user_state.settings.mock_audio_duration_sec ?? 200)}
                  onChange={async (e) => {
                    const sec = Number(e.target.value);
                    await api.patchSettings({ mock_audio_duration_sec: sec });
                    await onRefresh();
                    onToast("durationChanged", { count: sec });
                  }}
                >
                  <option value={90}>{t("seconds", { count: 90 })}</option>
                  <option value={180}>{t("seconds", { count: 180 })}</option>
                  <option value={200}>{t("optionDefault", { option: t("seconds", { count: 200 }) })}</option>
                  <option value={240}>{t("seconds", { count: 240 })}</option>
                </select>
                <select
                  className="select-input"
                  aria-label={t("cutsPerTrack")}
                  style={{ width: "48%" }}
                  value={state.user_state.settings.video_loop_variants ?? 3}
                  onChange={async (e) => {
                    const n = Number(e.target.value);
                    await api.patchSettings({ video_loop_variants: n });
                    await onRefresh();
                    onToast("cutsChanged", { count: n });
                  }}
                >
                  <option value={1}>{t("oneCut")}</option>
                  <option value={2}>{t("multipleCuts", { count: 2 })}</option>
                  <option value={3}>{t("optionDefault", { option: t("multipleCuts", { count: 3 }) })}</option>
                </select>
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label" htmlFor="video-upscaler">{t("upscaler")}</label>
              <select
                id="video-upscaler"
                className="select-input"
                value={state.user_state.settings.video_upscale_model ?? "realesr-animevideov3-x2"}
                onChange={async (e) => {
                  await api.patchSettings({ video_upscale_model: e.target.value });
                  await onRefresh();
                  onToast("upscalerChanged");
                }}
              >
                <option value="realesr-animevideov3-x2">{t("upscaleAnime")}</option>
                <option value="none">{t("upscaleNone")}</option>
                <option value="RealESRGAN_x2plus.pth">{t("upscaleComfy")}</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">{t("workerCommands")}</label>
              <input
                className="text-input"
                placeholder="P-H3-Image: python run_ph3.py --prompt &quot;{prompt}&quot; --ref &quot;{reference}&quot; --out &quot;{output}&quot;"
                value={imgCmd}
                onChange={(e) => setImgCmd(e.target.value)}
              />
              <input
                className="text-input"
                placeholder="pi-H3 (fl2va): python run_pih3.py --first &quot;{first_frame}&quot; --last &quot;{last_frame}&quot; --out &quot;{output}&quot;"
                value={vidCmd}
                onChange={(e) => setVidCmd(e.target.value)}
              />
              <input
                className="text-input"
                placeholder="YuE2: python run_yue2.py --prompt &quot;{prompt}&quot; --out &quot;{output}&quot;"
                value={audCmd}
                onChange={(e) => setAudCmd(e.target.value)}
              />
              <button type="button" className="pill-btn" disabled={busy} onClick={handleSaveCommands}>
                {t("saveCommands")}
              </button>
            </div>

            <div className="setting-group">
              <label className="setting-label">{t("automaticGeneration")}</label>
              <div className="mode-card">
                <div>
                  <strong>{t("generateAhead")}</strong>
                  <p className="muted small">{t("generateAheadDescription")}</p>
                </div>
                <button
                  type="button"
                  className={`pill-btn ${state.user_state.settings.auto_generate_next ? "primary" : ""}`}
                  disabled={busy}
                  onClick={async () => {
                    const nextVal = !state.user_state.settings.auto_generate_next;
                    await api.patchSettings({ auto_generate_next: nextVal });
                    await onRefresh();
                    onToast(nextVal ? "autoEnabled" : "autoDisabled");
                  }}
                >
                  {t(state.user_state.settings.auto_generate_next ? "on" : "off")}
                </button>
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label">{t("manualControls")}</label>
              <div className="button-row">
                <button
                  type="button"
                  className="pill-btn primary"
                  disabled={state.generation.is_running}
                  onClick={async () => {
                    await api.triggerGeneration({ force: false });
                    onToast("generationStarted");
                  }}
                >
                  <RefreshCw size={14} /> {t("generateNext")}
                </button>
                <button
                  type="button"
                  className="pill-btn"
                  disabled={!state.generation.is_running}
                  onClick={async () => {
                    await api.cancelGeneration();
                    await onRefresh();
                    onToast("generation_cancelled");
                  }}
                >
                  <Square size={14} /> {t("stopGeneration")}
                </button>
              </div>
            </div>

          </div>
        )}
      </div>
    </aside>
  );
}
