import { useState } from "react";
import {
  Heart,
  ImagePlus,
  Play,
  RefreshCw,
  Settings,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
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
  onToast: (msg: string) => void;
}

export function SideDrawer({
  open,
  tab,
  onTabChange,
  onClose,
  state,
  onRefresh,
  onToast,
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
      onToast(`推しキャラ画像「${res.filename}」を登録しました！次回生成から反映されます。`);
      await onRefresh();
    } catch (err) {
      onToast(`アップロード失敗: ${String(err)}`);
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
      onToast("ワーカーコマンド設定を保存しました。");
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
            <Heart size={15} /> お気に入り ({state.favorites.length})
          </button>
          <button
            type="button"
            className={tab === "settings" ? "active" : ""}
            onClick={() => onTabChange("settings")}
          >
            <Settings size={15} /> 設定
          </button>
        </div>
        <button type="button" className="icon-btn sm" onClick={onClose} aria-label="閉じる">
          <X size={16} />
        </button>
      </div>

      <div className="drawer-body">
        {tab === "favorites" && (
          <div className="drawer-section">
            <div className="setting-label">再生モード（保存済み {state.buffer_scenes.length} シーン）</div>
            <div className="mode-options">
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "infinite" ? "active" : ""}`}
                disabled={busy || false}
                onClick={async () => {
                  await api.setPlaybackMode("infinite");
                  await onRefresh();
                  onToast("新しく生成し続けるに切り替えました");
                }}
              >
                <strong>新しく生成し続ける</strong>
                <span className="muted small">GPU で新しいシーンと曲を作りながら流します。</span>
              </button>
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "library" ? "active" : ""}`}
                disabled={busy || (state.buffer_scenes.length + state.favorites.length === 0)}
                onClick={async () => {
                  await api.setPlaybackMode("library");
                  await onRefresh();
                  onToast("保存済みをランダム再生に切り替えました");
                }}
              >
                <strong>保存済みをランダム再生</strong>
                <span className="muted small">これまでに作ったシーンを、GPU を使わずにランダムで流します。</span>
              </button>
              <button
                type="button"
                className={`mode-option ${state.playback_mode === "favorites_only" ? "active" : ""}`}
                disabled={busy || (state.favorites.length === 0)}
                onClick={async () => {
                  await api.setPlaybackMode("favorites_only");
                  await onRefresh();
                  onToast("お気に入りだけ再生に切り替えました");
                }}
              >
                <strong>お気に入りだけ再生</strong>
                <span className="muted small">ハートで保存したシーンだけを順番に流します。</span>
              </button>
            </div>

            {state.favorites.length === 0 ? (
              <p className="empty-note">
                まだお気に入りシーンがありません。下のハートボタンで今のシーンを永久保存できます。
              </p>
            ) : (
              <div className="scene-list">
                {state.favorites.map((fav) => (
                  <div key={fav.scene_id} className="scene-card">
                    <img src={fav.keyframe_url} alt={fav.action_label} className="scene-thumb" />
                    <div className="scene-card-info">
                      <div className="scene-card-title">{fav.action_label || fav.action}</div>
                      <div className="muted small">
                        {fav.time_slot_label || fav.time_slot} ・ {Math.round(fav.audio_duration_sec)}秒
                      </div>
                    </div>
                    <div className="scene-card-actions">
                      <button
                        type="button"
                        className="icon-btn sm"
                        title="このシーンを今すぐ再生"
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
                        title="お気に入り解除"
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
              <label className="setting-label">推しキャラ元絵 (i2iリファレンス)</label>
              <div className="upload-row">
                <label className="pill-btn">
                  <ImagePlus size={14} /> 画像を選択
                  <input type="file" accept=".png,.jpg,.jpeg,.webp" hidden onChange={handleUploadCharacter} />
                </label>
                <span className="muted small">
                  {state.user_state.settings.selected_character ?? "未設定（デフォルトイラスト）"}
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
                  <option value="">デフォルト</option>
                  {state.characters.map((ch) => (
                    <option key={ch} value={ch}>
                      {ch}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="setting-group">
              <label className="setting-label">時間帯連動オーバーライド</label>
              <select
                className="select-input"
                value={state.user_state.settings.time_slot_override}
                onChange={async (e) => {
                  await api.patchSettings({ time_slot_override: e.target.value as TimeSlotOverride });
                  await onRefresh();
                }}
              >
                <option value="auto">自動（OS現在時刻に連動）</option>
                <option value="morning">朝 (Morning)</option>
                <option value="daytime">昼 (Daytime)</option>
                <option value="evening">夕 (Evening)</option>
                <option value="night">夜 (Night)</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">生成エンジンモード</label>
              <select
                className="select-input"
                value={state.user_state.settings.execution_mode}
                onChange={async (e) => {
                  await api.patchSettings({ execution_mode: e.target.value as ExecutionMode });
                  await onRefresh();
                }}
              >
                <option value="mock">CPUモック生成（GPU不使用・即動作確認）</option>
                <option value="comfyui">ローカルComfyUI GPU生成（P-H3-Image / pi-H3 fl2va / YuE2）</option>
                <option value="command">外部モデルCLI実行（カスタムコマンド）</option>
              </select>
              <p className="muted small">
                ※現在はGPUを使わない安全なCPUモックモードがデフォルトです。GPUが空いたら下のコマンドを設定して切り替えられます。
              </p>
            </div>

            <div className="setting-group">
              <label className="setting-label">動画生成解像度（32px倍数・pi-H3 2step）</label>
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
                  aria-label="幅"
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
                  aria-label="高さ"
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
                    onToast(`生成解像度を ${w}×${h} に変更しました。`);
                  }}
                >
                  適用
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
                      onToast(`生成解像度を ${pw}×${ph} に変更しました。`);
                    }}
                  >
                    {pw}×{ph}
                  </button>
                ))}
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label">BGM ボーカル設定（YuE2）</label>
              <select
                className="select-input"
                value={state.user_state.settings.vocal_mode ?? "instrumental"}
                onChange={async (e) => {
                  const mode = e.target.value as VocalMode;
                  await api.patchSettings({ vocal_mode: mode });
                  await onRefresh();
                  onToast(mode === "english_vocal" ? "歌あり（英語ボーカル）に設定しました。" : "歌なし（純インストゥルメンタル）に設定しました。");
                }}
              >
                <option value="instrumental">歌なし（純インストゥルメンタル・作業向け）</option>
                <option value="english_vocal">歌あり（英語ボーカル・チルポップ）</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">1パートの構成（曲の長さ / カット数）</label>
              <div className="button-row">
                <select
                  className="select-input"
                  style={{ width: "48%" }}
                  value={Math.round(state.user_state.settings.mock_audio_duration_sec ?? 200)}
                  onChange={async (e) => {
                    const sec = Number(e.target.value);
                    await api.patchSettings({ mock_audio_duration_sec: sec });
                    await onRefresh();
                    onToast(`1パートBGM長を ${sec}秒 に変更しました。`);
                  }}
                >
                  <option value={90}>90秒（1.5分）</option>
                  <option value={180}>180秒（3分）</option>
                  <option value={200}>200秒（約3分20秒・標準）</option>
                  <option value={240}>240秒（4分）</option>
                </select>
                <select
                  className="select-input"
                  style={{ width: "48%" }}
                  value={state.user_state.settings.video_loop_variants ?? 3}
                  onChange={async (e) => {
                    const n = Number(e.target.value);
                    await api.patchSettings({ video_loop_variants: n });
                    await onRefresh();
                    onToast(`1パート内のシーン数を ${n}カット に変更しました。`);
                  }}
                >
                  <option value={1}>1シーン / パート</option>
                  <option value={2}>2シーン / パート</option>
                  <option value={3}>3シーン / パート（標準）</option>
                </select>
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label">動画アップスケーラ（軽量アニメ向け）</label>
              <select
                className="select-input"
                value={state.user_state.settings.video_upscale_model ?? "realesr-animevideov3-x2"}
                onChange={async (e) => {
                  await api.patchSettings({ video_upscale_model: e.target.value });
                  await onRefresh();
                  onToast(`アップスケーラを「${e.target.value}」に変更しました。`);
                }}
              >
                <option value="realesr-animevideov3-x2">realesr-animevideov3（2倍・超軽量アニメ・推奨）</option>
                <option value="none">なし（生成解像度のまま・最速）</option>
                <option value="RealESRGAN_x2plus.pth">RealESRGAN_x2plus.pth（ComfyUI内2倍・高精細/低速）</option>
              </select>
            </div>

            <div className="setting-group">
              <label className="setting-label">外部ワーカーコマンド設定 (commandモード用)</label>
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
                コマンド設定を保存
              </button>
            </div>

            <div className="setting-group">
              <label className="setting-label">自動先読み生成 (無限サイクル)</label>
              <div className="mode-card">
                <div>
                  <strong>次シーンを自動で生成し続ける</strong>
                  <p className="muted small">再生中に裏で次シーンを先読みし、曲の区切りで切替えます。</p>
                </div>
                <button
                  type="button"
                  className={`pill-btn ${state.user_state.settings.auto_generate_next ? "primary" : ""}`}
                  disabled={busy}
                  onClick={async () => {
                    const nextVal = !state.user_state.settings.auto_generate_next;
                    await api.patchSettings({ auto_generate_next: nextVal });
                    await onRefresh();
                    onToast(nextVal ? "自動先読み生成をONにしました。" : "自動先読み生成をOFFにしました。");
                  }}
                >
                  {state.user_state.settings.auto_generate_next ? "ON" : "OFF"}
                </button>
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label">手動コントロール</label>
              <div className="button-row">
                <button
                  type="button"
                  className="pill-btn primary"
                  disabled={state.generation.is_running}
                  onClick={async () => {
                    await api.triggerGeneration({ force: false });
                    onToast("次シーンのバックグラウンド生成を開始しました。");
                  }}
                >
                  <RefreshCw size={14} /> 次シーンを今すぐ先読み生成
                </button>
                <button
                  type="button"
                  className="pill-btn"
                  disabled={!state.generation.is_running}
                  onClick={async () => {
                    await api.cancelGeneration();
                    await onRefresh();
                    onToast("生成を止めました。");
                  }}
                >
                  <Square size={14} /> 生成を止める
                </button>
              </div>
            </div>

            <div className="setting-group">
              <label className="setting-label">保存しておく生成シーンの数（ランダム再生用）</label>
              <select
                className="select-input"
                value={state.user_state.settings.buffer_limit}
                onChange={async (e) => {
                  const n = Number(e.target.value);
                  await api.patchSettings({ buffer_limit: n });
                  await onRefresh();
                  onToast(`保存数を ${n} シーンにしました（1シーン約40MB）。`);
                }}
              >
                {[20, 40, 100, 200].map((n) => (
                  <option key={n} value={n}>{n} シーン（約{Math.round((n * 40) / 1000 * 10) / 10}GB）</option>
                ))}
              </select>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
