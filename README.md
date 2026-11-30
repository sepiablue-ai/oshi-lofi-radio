# Oshi Lo-Fi Radio — 推しキャラ作業用・無限チル動画生成アプリ

自分の推しキャラ（2Dイラスト1枚）を元に、作業用の Lo-Fi 動画を**完全ローカルで生成しながら無限に流し続ける**アプリです。
曲を流している裏で次のシーン（キーフレーム画像 → 3秒ループ動画 → BGM）を ComfyUI で作り、曲の区切りでクロスフェードして切り替えます。

設計の詳細は [docs/design.md](docs/design.md)、各段の生成時間の実測は [docs/generation_profile.md](docs/generation_profile.md) にあります。

## 主な機能

- **ダブルバッファリング & クロスフェード再生**: `Slot A` 再生中にバックグラウンドで `Slot B` を先読み生成し、曲終了の残り3秒でBGMをフェードアウトしつつ映像を1.5秒クロスフェード遷移させます（未完成時はフォールバック再生）。
- **直列サブプロセス生成**: `gen_image.py` (`P-H3-Image`) → `gen_video.py` (`pi-H3 / fl2va`, 開始=終了フレーム指定) → `gen_audio.py` (`YuE2`) を独立サブプロセスとして1つずつ実行し、終了ごとにメモリ・VRAMを解放します。
- **時間帯連動プロンプト**: OS現在時刻（朝 / 昼 / 夕 / 夜）または手動オーバーライドに応じて背景・ライティング・BGM傾向を切り替えます。
- **遊べる要素**:
  - お気に入りシーンのワンクリック保存 & お気に入りだけ再生
  - 机の小物・季節・天気・模様替えは `assets/prompts/*.md` からランダムに組み合わせ（md を書き換えて自由に追加・削除）
  - 作ったシーンを GPU を使わずにランダム再生するモード（電気代の節約）
  - 25分作業 / 5分休憩のポモドーロタイマー連携（休憩時は休憩モーションを優先生成）
  - 推しキャラ元絵（i2iリファレンス画像）アップロード
- **CPUモックモード（デフォルト）**: GPU やモデルがなくても、Pillow + FFmpeg + Python合成BGMで全機能の動作確認ができます。

## フォルダ構成

| パス | git 管理 | 内容 |
|---|---|---|
| `backend/` | ○ | FastAPI サーバー、生成オーケストレーター、ワーカー（画像・動画・BGM） |
| `frontend/` | ○ | React + Vite の画面（`node_modules/`・`dist/` は管理外） |
| `assets/prompts/` | ○ | シーンを組み合わせるプロンプト部品（md） |
| `assets/character/` | × | 推しキャラの元絵を置く場所（各自で用意） |
| `docs/` | ○ | 設計書と生成時間の実測記録 |
| `tests/` | ○ | CPU だけで動くテスト |
| `start_oshi_lofi.bat` / `local_settings.example.bat` | ○ | 起動バッチと PC ごとの設定の見本 |
| `local_settings.bat` | × | PC ごとの設定（見本からコピーして作る） |
| `data/` | × | 生成したシーン、お気に入り、アプリの状態 |
| `tmp/` | × | 検証用の一時ファイル置き場 |
| `.venv/` | × | Python の仮想環境 |

## 動作環境

| 項目 | 内容 |
|---|---|
| OS | Windows 10 / 11（起動バッチは Windows 用） |
| Python | 3.10 以上（3.10.6 で確認） |
| Node.js | フロントエンドのビルドに使用（Vite 6 / React 19） |
| FFmpeg | `ffmpeg` が PATH から実行できること（モック動画・音声の作成に使用） |
| GPU（実生成時） | RTX 4070 12GB で確認。ComfyUI は1枚のGPUで動かします |

## セットアップ

### 1. アプリ本体

```powershell
git clone https://github.com/sepiablue-ai/oshi-lofi-radio.git
```

```powershell
cd oshi-lofi-radio
```

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
cd frontend; npm install; npm run build; cd ..
```

ここまでで CPU モックモードは動きます（「起動方法」へ）。

### 2. 実生成用の ComfyUI（任意）

実モデルで生成するには、次のノードとモデルが入った ComfyUI が必要です。

**ノード**

| ノード | 提供元 |
|---|---|
| `MiniMaxH3SigmaShift` / `MiniMaxH3ImageToVideo` / `PH3ImageConditioning` | ComfyUI 本体（`comfy_extras/nodes_minimax_h3.py`） |
| `BlockSparseAttention` | ComfyUI 本体（`comfy_extras/nodes_sparse_attention.py`） |
| `EmptyYuE2LatentAudio` / `YuE2GenerateABC` / `YuE2GenerateMusic` | ComfyUI 本体（`comfy_extras/nodes_yue2.py`） |
| `Load LakonLab Adapter` / `pi-Flow Scheduler` | [Lakonik/ComfyUI-piFlow](https://github.com/Lakonik/ComfyUI-piFlow)（1.4.0 で確認） |

ComfyUI 本体は `dba377b9`（2026-11-10）で確認しています。

**モデル**（`ComfyUI/models/` 以下の配置）

| 用途 | ファイル | 置き場所 |
|---|---|---|
| キーフレーム画像 | `p-h3-image_int8_convrot.safetensors` | `diffusion_models` |
| | `p-h3-image_text_encoder_int8_convrot.safetensors` | `text_encoders` |
| | `p-h3-image_vae_int8_convrot.safetensors` | `vae` |
| 3秒ループ動画 | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `diffusion_models` |
| | `pi_h3_2step_adapter.safetensors` | `loras` |
| | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders` |
| | `minimax_h3_video_vae_int8_convrot.safetensors` | `vae` |
| BGM | `yue2_3b_int8_convrot.safetensors` | `checkpoints` |

### 3. PCごとの設定

`local_settings.example.bat` を `local_settings.bat` にコピーし、ComfyUI のフォルダ（`ComfyUI\main.py` がある1つ上のフォルダ）を書きます。`local_settings.bat` は git に含まれません。

```bat
set "OSHI_COMFY_DIR=C:\ComfyUI_windows_portable"
```

ComfyUI の Python は `.venv\Scripts\python.exe`、`python_embeded\python.exe`、`venv\Scripts\python.exe` の順に探します。違う場所なら `OSHI_COMFY_PYTHON` で指定してください。

| 環境変数 | 既定値 | 内容 |
|---|---|---|
| `OSHI_COMFY_DIR` | なし | ComfyUI のフォルダ（ランチャーが ComfyUI を起動するときに必要） |
| `OSHI_COMFY_PYTHON` | 自動検出 | ComfyUI を動かす `python.exe` |
| `OSHI_COMFY_PORT` | `8195` | ComfyUI のポート |
| `OSHI_GPU_INDEX` | `0` | ComfyUI に渡す `CUDA_VISIBLE_DEVICES` |
| `OSHI_COMFYUI_OUTPUT_DIR` | `OSHI_COMFY_DIR\ComfyUI\output` | 生成結果を直接コピーする出力フォルダ（なければ API 経由で取得） |
| `OSHI_REALESRGAN_SCRIPT` | なし | 「realesr-animevideov3-x2」アップスケールで使う外部スクリプト（未設定ならアップスケールしません） |

### 4. 推しキャラの元絵

元絵は同梱していません。アプリの設定ドロワーからアップロードするか、`assets/character/` に画像を置いてください。

## 使い方（始め方・終わり方）

### 始める

1. `start_oshi_lofi.bat` をダブルクリックします。黒いウィンドウが開き、ComfyUI とアプリが起動します（ComfyUI が起動済みならそれを使います）。
2. 起動が終わると、ブラウザで `http://127.0.0.1:8000` が開きます。「再生して作業をはじめる」を押します。
3. 実モデルで生成するときは、画面右上の「設定」で実行モードを `comfyui` にします（初期値は CPU モックの `mock`）。

### 再生モード（画面左上）

| モード | 内容 |
|---|---|
| 新しく生成（GPU） | 曲を流しながら、裏で次のシーンを作り続けます |
| 保存済みをランダム（GPUなし） | これまでに作ったシーンをランダムに流します。グラボは使いません |
| お気に入りだけ | ハートで保存したシーンだけを順番に流します |

生成中は画面右上に「止める」ボタンが出ます。押すと「保存済みをランダム（GPUなし）」に切り替わり、生成が止まって VRAM も空きます。

### 終わる

- 画面右下の **電源ボタン（アプリを終了）** を押します。アプリと、`start_oshi_lofi.bat` が起動した ComfyUI が終了し、黒いウィンドウも閉じます。
- 黒いウィンドウで **Ctrl+C** を押しても終了できます。
- ブラウザのタブを閉じただけではアプリは終了しません。ただし、タブがすべて閉じてから 60 秒たつと生成を止めて VRAM を空けます（タブを開き直すと再開します）。

## 起動方法（ComfyUI なし / CPUモックモード）

バックエンドだけを起動します（ビルド済みフロントエンドも同時に配信します）。

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

ブラウザで `http://127.0.0.1:8000` を開きます。

フロントエンドの開発サーバーを使う場合は、`frontend` で `npm run dev` を実行します。`http://127.0.0.1:5173` で起動し、`/api`, `/media`, `/ws` は `127.0.0.1:8000` へプロキシされます。

## 自前のコマンドで生成する（`command` モード）

設定ドロワー（または `data/user_state.json`）で実行モードを `command` にし、各ワーカーのコマンドテンプレートを設定します。

利用できるプレースホルダ:
- **画像 (`image_command`)**: `{prompt}`, `{reference}`, `{output}`, `{width}`, `{height}`, `{time_slot}`, `{action}`
- **動画 (`video_command`)**: `{first_frame}`, `{last_frame}`, `{prompt}`, `{output}`, `{duration}`, `{fps}`, `{variant}`
- **BGM (`audio_command`)**: `{prompt}`, `{output}`, `{duration}`, `{time_slot}`

## テスト（CPUのみ）

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## ライセンス

[MIT License](LICENSE)。モデルや ComfyUI・カスタムノードは、それぞれのライセンスに従ってください。
