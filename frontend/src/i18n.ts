import type { GenerationStatus, ScenePayload } from "./types";

export const LANGUAGES = { ja: "日本語", en: "English" } as const;
export type Language = keyof typeof LANGUAGES;
export type MessageParams = Record<string, string | number>;
export type PromptLabels = Record<string, Record<Language, string>>;

const messages = {
  appTitle: { ja: "Oshi Lo-Fi Radio — 推しキャラと作業用チル動画", en: "Oshi Lo-Fi Radio — Lo-fi scenes for focus" },
  loading: { ja: "Oshi Lo-Fi Radio を起動しています…", en: "Starting Oshi Lo-Fi Radio…" },
  language: { ja: "表示言語", en: "Display language" },
  playbackMode: { ja: "再生モード", en: "Playback mode" },
  modeInfinite: { ja: "新しく生成（GPU）", en: "Generate live (GPU)" },
  modeLibrary: { ja: "保存済みをランダム（GPUなし）", en: "Shuffle saved scenes (no GPU)" },
  modeFavorites: { ja: "お気に入りだけ", en: "Favorites only" },
  modeChanged: { ja: "再生モードを切り替えました。", en: "Playback mode updated." },
  morning: { ja: "朝", en: "Morning" },
  daytime: { ja: "昼", en: "Daytime" },
  evening: { ja: "夕", en: "Evening" },
  night: { ja: "夜", en: "Night" },
  automaticTime: { ja: "自動（サーバーの時刻に連動）", en: "Auto (server time)" },
  scene: { ja: "シーン", en: "Scene" },
  sceneDescription: { ja: "{action}（{details}）", en: "{action} ({details})" },
  detailSeparator: { ja: "・", en: " · " },
  rare: { ja: "レア", en: "Rare" },
  breakBadge: { ja: "休憩", en: "Break" },
  favoriteAdded: { ja: "今のシーンをお気に入りに保存しました。", en: "Scene saved to favorites." },
  favoriteRemoved: { ja: "お気に入りから外しました。", en: "Removed from favorites." },
  fallbackPlaying: { ja: "次のシーンを生成中のため、保存済みのシーンを再生しています。", en: "Playing a saved scene while the next one is being generated." },
  disconnected: { ja: "サーバー未接続（再接続待機中）", en: "Disconnected. Reconnecting…" },
  progressPercent: { ja: "{status}（{percent}%）", en: "{status} ({percent}%)" },
  progressRemaining: { ja: "{status}（{percent}%・残り約{time}）", en: "{status} ({percent}% · about {time} left)" },
  progressAlmostDone: { ja: "{status}（{percent}%・まもなく完了）", en: "{status} ({percent}% · almost done)" },
  stopGpu: { ja: "GPUでの生成を止める", en: "Stop GPU generation" },
  stop: { ja: "止める", en: "Stop" },
  switchedToLibrary: { ja: "生成を止めて保存済みのランダム再生に切り替えました。再開するには、左上の再生モードから「新しく生成（GPU）」を選びます。", en: "Generation stopped. To resume, select Generate live (GPU) in the playback menu." },
  gpuOff: { ja: "GPU 停止中（保存済み {count} シーン）", en: "GPU off · Saved scenes: {count}" },
  nextReady: { ja: "次のシーン準備完了（{action}）", en: "Up next: {action}" },
  nextWaiting: { ja: "次のシーンを待機中", en: "Waiting for the next scene" },
  metadata: { ja: "シーン情報 — {id}", en: "Scene details — {id}" },
  metadataMode: { ja: "モード: {mode} / ループ数: {count}", en: "Mode: {mode} / Loops: {count}" },
  firstScene: { ja: "最初のシーン", en: "First scene" },
  firstSceneGenerating: { ja: "最初のシーンを生成しています…", en: "Generating the first scene…" },
  waitingToGenerate: { ja: "生成の開始を待っています", en: "Waiting for generation to start" },
  noScene: { ja: "シーン未選択", en: "No scene selected" },
  playAndFocus: { ja: "再生して作業をはじめる", en: "Play & Focus" },
  play: { ja: "再生", en: "Play" },
  pause: { ja: "一時停止", en: "Pause" },
  skip: { ja: "次のシーンへ", en: "Skip to the next scene" },
  saveFavorite: { ja: "現在のシーンをお気に入りに保存", en: "Save the current scene to favorites" },
  seek: { ja: "BGMの再生位置", en: "Playback position" },
  mute: { ja: "ミュート切替", en: "Toggle mute" },
  volume: { ja: "音量", en: "Volume" },
  showMetadata: { ja: "プロンプト・シーン情報", en: "Prompts and scene details" },
  favoritesArchive: { ja: "お気に入り一覧", en: "Open favorites" },
  openSettings: { ja: "設定を開く", en: "Open settings" },
  quit: { ja: "アプリを終了", en: "Quit the app" },
  quitConfirm: { ja: "アプリを終了しますか？（生成も止まります）", en: "Quit the app? Any active generation will stop." },
  quitWithComfy: { ja: "アプリと ComfyUI を終了しました。このタブは閉じて大丈夫です。", en: "The app and ComfyUI have shut down. You can close this tab." },
  quitAppOnly: { ja: "アプリを終了しました。別に起動した ComfyUI は動作中です。このタブは閉じて大丈夫です。", en: "The app has shut down. Your separate ComfyUI session is still running. You can close this tab." },
  quitMessage: { ja: "アプリを終了しました。このタブは閉じて大丈夫です。", en: "The app has shut down. You can close this tab." },
  work: { ja: "作業", en: "Focus" },
  rest: { ja: "休憩", en: "Break" },
  workMode: { ja: "{count}分の作業モード", en: "{count}-minute focus session" },
  restMode: { ja: "5分休憩モード（休憩シーン優先）", en: "5-minute break with relaxed scenes" },
  timerDuration: { ja: "作業タイマーの長さ", en: "Focus timer duration" },
  minutes: { ja: "{count}分", en: "{count} min" },
  seconds: { ja: "{count}秒", en: "{count} sec" },
  timerWait: { ja: "最初のシーン生成完了後に開始できます", en: "The timer is available once the first scene is ready" },
  timerStart: { ja: "タイマー開始", en: "Start timer" },
  timerReset: { ja: "タイマーをリセット", en: "Reset timer" },
  breakStarted: { ja: "お疲れさまでした！休憩タイムです。休憩シーンを優先します。", en: "Time for a break! Relaxed scenes will play first." },
  workStarted: { ja: "作業タイム再開！一緒に頑張りましょう。", en: "Back to focus time. Let's get to work!" },
  favoritesCount: { ja: "お気に入り（{count}）", en: "Favorites ({count})" },
  settings: { ja: "設定", en: "Settings" },
  close: { ja: "閉じる", en: "Close" },
  savedCount: { ja: "再生モード（保存済み {count} シーン）", en: "Playback mode · Saved scenes: {count}" },
  generateContinuously: { ja: "新しく生成し続ける", en: "Generate live" },
  generateContinuouslyDescription: { ja: "GPU で新しいシーンと曲を作りながら流します。", en: "Use your GPU to create new scenes and music while you listen." },
  shuffleSaved: { ja: "保存済みをランダム再生", en: "Shuffle saved scenes" },
  shuffleSavedDescription: { ja: "これまでに作ったシーンを、GPU を使わずにランダムで流します。", en: "Shuffle previously generated scenes without using your GPU." },
  favoritesOnly: { ja: "お気に入りだけ再生", en: "Play favorites only" },
  favoritesOnlyDescription: { ja: "ハートで保存したシーンだけを順番に流します。", en: "Play your favorite scenes in order." },
  noFavorites: { ja: "お気に入りはまだありません。ハートボタンで今のシーンを保存できます。", en: "No favorites yet. Select the heart to save the current scene." },
  playFavorite: { ja: "このシーンを今すぐ再生", en: "Play this scene now" },
  removeFavorite: { ja: "お気に入り解除", en: "Remove from favorites" },
  referenceImage: { ja: "推しキャラの参照画像", en: "Character reference image" },
  chooseImage: { ja: "画像を選択", en: "Choose image" },
  defaultImage: { ja: "未設定（デフォルトイラスト）", en: "Default illustration" },
  defaultOption: { ja: "デフォルト", en: "Default" },
  uploadedImage: { ja: "「{filename}」を登録しました。次回生成から反映されます。", en: "Added “{filename}”. It will be used for the next scene you generate." },
  uploadFailed: { ja: "画像をアップロードできませんでした。", en: "Couldn't upload the image." },
  unsupportedImage: { ja: "PNG、JPEG、WebP の画像を選んでください。", en: "Choose a PNG, JPEG, or WebP image." },
  timeOverride: { ja: "シーンの時間帯", en: "Scene time of day" },
  generationEngine: { ja: "生成エンジン", en: "Generation engine" },
  engineMock: { ja: "CPUモック生成（動作確認用）", en: "CPU mock (for testing)" },
  engineComfy: { ja: "ローカルComfyUI GPU生成（P-H3-Image / pi-H3 fl2va / YuE2）", en: "Local ComfyUI GPU (P-H3-Image / pi-H3 fl2va / YuE2)" },
  engineCommand: { ja: "外部モデルCLI（カスタムコマンド）", en: "External model CLI (custom commands)" },
  videoResolution: { ja: "動画生成解像度（32pxの倍数・pi-H3 2step）", en: "Video resolution (multiples of 32 px, pi-H3 2-step)" },
  width: { ja: "幅", en: "Width" },
  height: { ja: "高さ", en: "Height" },
  apply: { ja: "適用", en: "Apply" },
  resolutionChanged: { ja: "生成解像度を {width}×{height} に変更しました。", en: "Video resolution set to {width} × {height}." },
  vocals: { ja: "BGMのボーカル（YuE2）", en: "Music vocals (YuE2)" },
  instrumental: { ja: "歌なし", en: "Instrumental" },
  englishVocal: { ja: "英語ボーカル", en: "English vocals" },
  vocalInstrumental: { ja: "歌なし（作業向け）", en: "Instrumental (for focus)" },
  vocalEnglish: { ja: "英語ボーカル（チルポップ）", en: "English vocals (chill pop)" },
  vocalsChanged: { ja: "BGMのボーカル設定を変更しました。", en: "Vocal setting updated." },
  trackStructure: { ja: "曲の長さと画面のカット数", en: "Track length and cuts on screen" },
  trackLength: { ja: "曲の長さ", en: "Track length" },
  cutsPerTrack: { ja: "画面のカット数（1曲ごとに1つ入れ替え）", en: "Cuts on screen (one is replaced per track)" },
  durationChanged: { ja: "曲の長さを {count} 秒に変更しました。", en: "Track length set to {count} seconds." },
  optionDefault: { ja: "{option}（標準）", en: "{option} (default)" },
  cutsChanged: { ja: "画面のカット数を {count} にしました。", en: "Cuts on screen set to {count}." },
  oneCut: { ja: "1カット", en: "1 cut" },
  multipleCuts: { ja: "{count}カット", en: "{count} cuts" },
  upscaler: { ja: "動画アップスケーラ", en: "Video upscaler" },
  upscalerChanged: { ja: "動画アップスケーラを変更しました。", en: "Video upscaler updated." },
  upscaleAnime: { ja: "realesr-animevideov3（2倍・軽量アニメ向け）", en: "realesr-animevideov3 (2×, lightweight anime)" },
  upscaleNone: { ja: "なし（生成解像度のまま）", en: "Off (native resolution)" },
  upscaleComfy: { ja: "RealESRGAN_x2plus.pth（ComfyUI内2倍・高精細）", en: "RealESRGAN_x2plus.pth (2× in ComfyUI, higher detail)" },
  workerCommands: { ja: "外部ワーカーコマンド設定", en: "External worker commands" },
  saveCommands: { ja: "コマンド設定を保存", en: "Save commands" },
  commandsSaved: { ja: "ワーカーコマンド設定を保存しました。", en: "Worker commands saved." },
  automaticGeneration: { ja: "自動先読み生成", en: "Automatic generation" },
  generateAhead: { ja: "次のシーンを先に生成", en: "Generate the next scene in advance" },
  generateAheadDescription: { ja: "再生中に次のシーンを生成し、曲の区切りで切り替えます。", en: "Build the next scene in the background and switch to it when the track ends." },
  autoEnabled: { ja: "自動先読み生成をオンにしました。", en: "Automatic generation enabled." },
  autoDisabled: { ja: "自動先読み生成をオフにしました。", en: "Automatic generation disabled." },
  on: { ja: "オン", en: "On" },
  off: { ja: "オフ", en: "Off" },
  manualControls: { ja: "手動コントロール", en: "Manual controls" },
  generateNext: { ja: "次のシーンを今すぐ生成", en: "Generate next scene now" },
  generationStarted: { ja: "次のシーンの生成を開始しました。", en: "Started generating the next scene." },
  stopGeneration: { ja: "生成を止める", en: "Stop generation" },
  generation_idle: { ja: "待機中", en: "Idle" },
  generation_unwatched: { ja: "ブラウザが閉じられたので生成を止めました。", en: "Generation stopped because the app was closed." },
  generation_cancelled: { ja: "生成を止めました。", en: "Generation stopped." },
  generation_upscale: { ja: "2倍アップスケール中（realesr-animevideov3）", en: "Upscaling to 2× (realesr-animevideov3)" },
  generation_image: { ja: "次の曲の基準絵を生成中（{action}）", en: "Generating the next keyframe ({action})" },
  generation_video: { ja: "次の曲の動画を生成中（{action}）", en: "Generating the next video ({action})" },
  generation_audio: { ja: "BGMを生成中（{vocal} / YuE2）", en: "Generating music ({vocal} / YuE2)" },
  generation_finalizing: { ja: "シーンを保存中", en: "Saving scene" },
  generation_first_ready: { ja: "最初のシーンの再生準備完了（{action}）", en: "First scene ready to play ({action})" },
  generation_next_ready: { ja: "次のシーンの準備完了（{action}）", en: "Next scene ready ({action})" },
  generation_error: { ja: "生成に失敗しました。", en: "Generation failed." },
  step_idle: { ja: "生成中", en: "Generating" },
  step_image: { ja: "基準絵を生成中", en: "Generating keyframe" },
  step_video: { ja: "動画を生成中", en: "Generating video" },
  step_audio: { ja: "BGMを生成中", en: "Generating music" },
  step_finalizing: { ja: "シーンを保存中", en: "Saving scene" },
  step_error: { ja: "生成に失敗しました。", en: "Generation failed." },
} satisfies Record<string, Record<Language, string>>;

export type MessageKey = keyof typeof messages;
export type Translate = (key: MessageKey, params?: MessageParams) => string;
export type ShowToast = (key: MessageKey, params?: MessageParams) => void;

export const playbackModeLabels = {
  infinite: "modeInfinite",
  library: "modeLibrary",
  favorites_only: "modeFavorites",
} as const;

export const executionModeLabels = {
  mock: "engineMock",
  comfyui: "engineComfy",
  command: "engineCommand",
} as const;

const languageKey = "oshi-lofi.language";

export function initialLanguage(): Language {
  try {
    const stored = localStorage.getItem(languageKey);
    if (stored === "ja" || stored === "en") return stored;
  } catch {
    // The browser may block storage. Language selection still works in this tab.
  }
  const preferred = navigator.languages?.[0] ?? navigator.language ?? "";
  return preferred.toLowerCase().startsWith("ja") ? "ja" : "en";
}

export function saveLanguage(language: Language) {
  try {
    localStorage.setItem(languageKey, language);
  } catch {
    // Keep the selection for this session even when storage is unavailable.
  }
}

export function translate(language: Language, key: MessageKey, params: MessageParams = {}): string {
  return messages[key][language].replace(/\{(\w+)\}/g, (token, name: string) => String(params[name] ?? token));
}

export function sceneLabel(scene: ScenePayload, labels: PromptLabels, language: Language, t: Translate): string {
  const action = labels[`pose:${scene.action}`]?.[language] || t("scene");
  const details = [
    labels[`season:${scene.scene_parts?.season}`]?.[language],
    labels[`weather:${scene.scene_parts?.weather}`]?.[language],
    labels[`location:${scene.cut_parts?.[0]?.location}`]?.[language],
  ].filter(Boolean);
  return details.length ? t("sceneDescription", { action, details: details.join(t("detailSeparator")) }) : action;
}

export function generationLabel(status: GenerationStatus, labels: PromptLabels, language: Language, t: Translate): string {
  const params = { ...status.message_params };
  if (params.action) params.action = labels[`pose:${params.action}`]?.[language] || t("scene");
  if (params.vocal) params.vocal = t(params.vocal === "english_vocal" ? "englishVocal" : "instrumental");
  const text = t(`generation_${status.message_key}`, params);
  return status.message_key === "error" && status.last_error ? `${text} ${status.last_error}` : text;
}

/** "about 2 min" / "about 40 sec" for the time left of a generation. */
export function formatRemaining(sec: number, t: Translate): string {
  if (sec < 60) return t("seconds", { count: Math.max(10, Math.round(sec / 10) * 10) });
  return t("minutes", { count: Math.ceil(sec / 60) });
}
