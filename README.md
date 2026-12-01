# Oshi Lo-Fi Radio — 推しキャラ作業用・無限チル動画生成アプリ

日本語 | [English](README.en.md)

自分の推しキャラ（2Dイラスト1枚）を元に、作業用の Lo-Fi 動画を**完全ローカルで生成しながら流し続ける**アプリです。
曲を流している裏で、次の曲（BGM）と新しいカット（キーフレーム画像 → 5秒ループ動画）を ComfyUI で作り、できたものから画面に入れていきます。

設計と動作の詳細は [docs/design.md](docs/design.md)、各段の生成時間の実測は [docs/generation_profile.md](docs/generation_profile.md) にあります。

## 紹介動画

https://github.com/user-attachments/assets/1c2f3b95-67ee-4695-9913-a065ec23e22c

## 導入手順（Windows・ComfyUI GPU生成）

### 動作環境

| 項目 | 内容 |
|---|---|
| OS | Windows 10 / 11（起動バッチは Windows 用） |
| Git | リポジトリの取得と ComfyUI-piFlow の導入に使用 |
| Python | 3.10 以上（3.10.6 で確認） |
| Node.js | フロントエンドのビルドに使用（Node.js 24 / Vite 6 / React 19 で確認） |
| FFmpeg | `ffmpeg` と `ffprobe` が PATH から実行できること（BGM の変換、音声の長さの取得に使用） |
| GPU（実生成時） | RTX 4070 12GB で確認。ComfyUI は1枚の GPU で動かします |

### 1. ComfyUI とモデルを用意する

ComfyUI をまだ入れていない場合は、GPU に合う Windows Portable 版を展開します。既存の ComfyUI も使えます。 [ComfyUI 公式の導入手順](https://docs.comfy.org/installation/comfyui_portable_windows)

`ComfyUI/custom_nodes/` に ComfyUI-piFlow をインストールし、下の表のノードとモデルを揃えます。ComfyUI-piFlow の導入は配布元の手順を参照してください。 [ComfyUI-piFlow の導入手順](https://github.com/Lakonik/ComfyUI-piFlow#installation)

**ノード**

| ノード | 提供元 |
|---|---|
| `MiniMaxH3SigmaShift` / `MiniMaxH3ImageToVideo` / `PH3ImageConditioning` | ComfyUI 本体（`comfy_extras/nodes_minimax_h3.py`） |
| `BlockSparseAttention` | ComfyUI 本体（`comfy_extras/nodes_sparse_attention.py`） |
| `EmptyYuE2LatentAudio` / `YuE2GenerateABC` / `YuE2GenerateMusic` | ComfyUI 本体（`comfy_extras/nodes_yue2.py`） |
| `Load LakonLab Adapter` / `pi-Flow Scheduler` | [Lakonik/ComfyUI-piFlow](https://github.com/Lakonik/ComfyUI-piFlow)（1.4.0 で確認） |

ComfyUI 本体はコミット `dba377b9`（2026-11-10）で確認しています。 [確認済みのコミット](https://github.com/Comfy-Org/ComfyUI/commit/dba377b9)

**モデル**

必須モデルは表のリンクから入手し、各ファイルを `ComfyUI/models/` 以下の指定フォルダに置きます。

| 用途 | 保存するファイル名 | 置き場所 |
|---|---|---|
| キーフレーム画像 | [`p-h3-image_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/diffusion_models/p-h3-image_int8_convrot.safetensors) | `diffusion_models` |
| | [`p-h3-image_text_encoder_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/text_encoders/p-h3-image_text_encoder_int8_convrot.safetensors) | `text_encoders` |
| | [`p-h3-image_vae_int8_convrot.safetensors`](https://huggingface.co/PrunaAI/P-Image-OSS-Comfy/blob/main/vae/p-h3-image_vae_int8_convrot.safetensors) | `vae` |
| 5秒ループ動画 | [`minimax_h3_fl2va_pruned_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors) | `diffusion_models` |
| | [`pi_h3_2step_adapter.safetensors`](https://huggingface.co/Lakonik/pi-H3/tree/main/pi_h3_2step_adapter) | `loras` |
| | [`qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors) | `text_encoders` |
| | [`minimax_h3_video_vae_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_int8_convrot.safetensors) | `vae` |
| BGM | [`yue2_3b_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/YuE2/blob/main/checkpoints/yue2_3b_int8_convrot.safetensors) | `checkpoints` |
| 動画アップスケール（任意） | `RealESRGAN_x2plus.pth` | `upscale_models` |

pi-H3 の2ステップアダプターは、配布元の `diffusion_pytorch_model.safetensors` を `pi_h3_2step_adapter.safetensors` に変更して置きます。

動画は初期設定では 1216×832・約5秒（124フレーム・24fps）で作ります。H3 の学習範囲（約124〜362フレーム）より短い73フレームでは、室内を葉や光の粒が舞うことがあったため、124フレーム未満にはしません。アップスケールは初期設定ではオフです。

### 2. アプリ本体をセットアップする

PowerShell で次のコマンドを実行します。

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
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

### 3. ComfyUI の場所を設定する

エクスプローラーで `oshi-lofi-radio` フォルダを開き、`local_settings.example.bat` を同じフォルダにコピーして `local_settings.bat` に名前を変えます。すでに `local_settings.bat` があれば、そのファイルを使います。

末尾の `.bat` が表示されていない場合は、エクスプローラーの「ファイル名拡張子」を表示してから名前を変えます。

`local_settings.bat` をメモ帳で開き、`OSHI_COMFY_DIR` の行を編集して保存します。たとえば `C:\ComfyUI_windows_portable\ComfyUI\main.py` がある場合は、次のように書きます。

```bat
set "OSHI_COMFY_DIR=C:\ComfyUI_windows_portable"
```

### 4. 推しキャラの元絵を置く

最初の生成に使う推しキャラの画像（PNG / JPG / WebP）を `assets/character/` に置きます。起動後は画面右下の歯車メニューから画像を追加・選択できます。

### 5. 起動して最初のシーンを再生する

1. `start_oshi_lofi.bat` をダブルクリックします。ランチャーが ComfyUI とアプリを起動します。指定のポートで ComfyUI が起動済みなら、そのまま使います。
2. ブラウザで `http://127.0.0.1:8000` が開きます。初回は GPU 生成が選ばれます。以前に別のモードを設定した場合は、右下の歯車から「ローカルComfyUI GPU生成」を選びます。
3. 初回は最初のカットと BGM ができるまで待ち、「再生して作業をはじめる」を押します。保存済みのシーンがある場合は、今の時間帯の最新シーンから続きを作ります。

## 使い方

### 再生モード（画面左上）

| モード | 内容 |
|---|---|
| 新しく生成（GPU） | 曲を流しながら、裏で次の曲と新しいカットを作り続けます |
| 保存済みをランダム（GPUなし） | これまでに作ったシーンをランダムに流します。グラボは使いません |
| お気に入りだけ | ハートで保存したシーンだけを順番に流します。グラボは使いません |

生成中は画面右上に「止める」ボタンが出ます。押すと「保存済みをランダム（GPUなし）」に切り替わり、生成が止まって VRAM も空きます。再開するときは、左上で「新しく生成（GPU）」を選びます。

### 設定ドロワー（画面右下の歯車）

推しキャラ元絵、時間帯の指定（自動 / 朝 / 昼 / 夕 / 夜）、生成エンジンモード、動画の解像度、BGM のボーカル（歌なし / 英語ボーカル）、曲の長さ（90 / 180 / 200 / 240 秒、標準 200 秒）と画面のカット数（1〜3、標準 3）、動画アップスケーラ、自動先読み生成のオン・オフ、手動での生成開始・停止を変えられます。設定は `data/user_state.json` に保存されます。

表示言語は日本語と英語から選べます。初回はブラウザの優先言語が日本語なら日本語、それ以外なら英語を表示します。設定ドロワーで切り替えた言語はブラウザに保存されます。

YuE2 の曲は指定した長さぴったりにはならず、曲ごとにばらつきます（200 秒指定で、およそ 160〜210 秒）。

### 終わる

- 画面右下の **電源ボタン（アプリを終了）** を押します。アプリと、`start_oshi_lofi.bat` が起動した ComfyUI が終了し、黒いウィンドウも閉じます。ComfyUI が最初から起動していた場合は、ComfyUI は止めずに VRAM だけ空けます。
- 黒いウィンドウで **Ctrl+C** を押しても終了できます。
- ブラウザのタブを閉じただけではアプリは終了しません。ただし、タブがすべて閉じてから 60 秒たつと生成を止めます（タブを開き直すと再開します）。

### ランチャーの設定

ComfyUI の Python は `.venv\Scripts\python.exe`、`python_embeded\python.exe`、`venv\Scripts\python.exe` の順に探します。違う場所なら `OSHI_COMFY_PYTHON` で指定してください。

| 環境変数 | 既定値 | 内容 |
|---|---|---|
| `OSHI_COMFY_DIR` | なし | ComfyUI のフォルダ（ランチャーが ComfyUI を起動するときに必要） |
| `OSHI_COMFY_PYTHON` | 自動検出 | ComfyUI を動かす `python.exe` |
| `OSHI_COMFY_PORT` | `8195` | ComfyUI のポート |
| `OSHI_GPU_INDEX` | `0` | ComfyUI に渡す `CUDA_VISIBLE_DEVICES` |
| `OSHI_COMFYUI_OUTPUT_DIR` | `OSHI_COMFY_DIR\ComfyUI\output` | 生成結果を直接移動する ComfyUI の出力フォルダ（なければ API 経由で取得） |
| `OSHI_REALESRGAN_SCRIPT` | なし | 「realesr-animevideov3（2倍）」アップスケールで使う外部スクリプト（未設定ならアップスケールしません） |
| `OSHI_APP_HOST` | `127.0.0.1` | アプリが待ち受けるアドレス（`0.0.0.0` で同じLANの別の端末からも開ける） |

`OSHI_COMFY_PORT` や `--comfy-port` で `8195` 以外を使う場合は、`data/user_state.json` の `settings.comfyui_url` も `http://127.0.0.1:<ポート番号>` に合わせてください。起動済みの ComfyUI を使うときも同じです。

`start_oshi_lofi.bat` の起動オプションは `--no-browser`、`--comfy-dir <フォルダ>`、`--comfy-port <番号>`、`--gpu-index <番号>`、`--app-host <アドレス>`、`--app-port <番号>`、`--comfy-wait-sec <秒>`。ランチャーは ComfyUI を `--disable-pinned-memory` 付きで起動します。

### 同じLANの別の端末で見る

`start_oshi_lofi.bat` の代わりに **`start_oshi_lofi_lan.bat`** で起動します（中身は `--app-host 0.0.0.0` を付けて `start_oshi_lofi.bat` を呼ぶだけです）。起動すると黒いウィンドウに `同じLANの別の端末からは: http://192.168.x.x:8000` と出るので、スマホや別のPCのブラウザでそのアドレスを開きます。

- アプリにはログインがありません。同じLANにいる人は誰でも操作でき、電源ボタンでアプリを終了することもできます。家の中など信頼できるネットワークだけで使ってください。
- ComfyUI は今までどおり `127.0.0.1` のままで、LAN には公開しません。
- 別の端末から開けないときは、Windows ファイアウォールが Python（`.venv` の元になっている `python.exe`）の受信を許可しているか、ポート 8000 が許可されているかを確認してください。
- 別の端末でタブを開いている間も「見ている人がいる」とみなして生成を続けます。

## 主な機能

- **映像プール**: 画面には5秒ループ動画が3カット（設定で1〜3）あり、30秒ごとに1.5秒のクロスフェードで次のカットへ切り替わります。新しいカットができると、いちばん古いカットとすぐに入れ替わります（曲の途中でも入れ替わります）。
- **曲ごとの先読み生成**: 曲を流している裏で、次の曲のBGM（`YuE2`）を作り、そのあと新しいカット1本を作ります。引き継げるカットがあれば、BGMができた時点で次の曲を再生できるようにします。初回やカット数を1に設定した場合は、新しいカットができるまで待ちます。曲の残り3秒でBGMをフェードアウトし、次の曲へ移ります。
- **1曲ごとに動画1本**: 1曲のあいだに作るのは、次の曲（BGM）と動画1本だけです。季節・天気・曲・ポーズなどは毎曲引き直します。
- **操作UIの自動非表示**: BGM再生中、ドロワーとプロンプト表示を閉じているときは、マウス操作が3.2秒途切れると上下の操作UIが完全に透過します。マウスを動かすか画面を押すと再表示されます。
- **間に合わないとき**: 曲が終わるまでに次の曲ができていなければ、保存済みシーンの曲をランダムに流します（映像は最新のカットのまま）。保存済みのシーンがなければ同じ曲を繰り返します。
- **直列サブプロセス生成**: `gen_image.py`（`P-H3-Image`）・`gen_video.py`（`pi-H3 / fl2va`、開始＝終了フレーム指定）・`gen_audio.py`（`YuE2`）を独立したサブプロセスとして1つずつ実行し、VRAM の取り合いを避けます。
- **時間帯連動**: OS の現在時刻（朝 5〜10時 / 昼 11〜16時 / 夕 17〜19時 / 夜 20〜4時）または手動の指定に合わせて、光と雰囲気、曲の長調・短調の傾向を切り替えます。
- **組み合わせで変わるシーン**: 場所・模様替え・小物・ポーズ・構図・動き・曲のジャンルや楽器を `assets/prompts/*.md` から引いて組み合わせます。md を書き換えるだけで部品を足したり消したりできます（[assets/prompts/README.md](assets/prompts/README.md)）。
- **遊べる要素**:
  - お気に入りシーンのワンクリック保存と、お気に入りだけの再生
  - 作ったシーンを GPU を使わずにランダム再生するモード（電気代の節約）
  - ポモドーロタイマー（作業 10 / 25 / 50 分・休憩 5 分）。休憩に入ると休憩ポーズのシーンを優先して作ります
  - 推しキャラ元絵（i2i リファレンス画像）のアップロード

## フォルダ構成

| パス | git 管理 | 内容 |
|---|---|---|
| `backend/` | ○ | FastAPI サーバー、生成オーケストレーター、ワーカー（画像・動画・BGM） |
| `frontend/` | ○ | React + Vite の画面（`node_modules/`・`dist/` は管理外） |
| `assets/prompts/` | ○ | シーンと曲を組み合わせるプロンプト部品（md） |
| `assets/character/` | × | 推しキャラの元絵を置く場所（各自で用意） |
| `assets/presets/` | × | 任意のプリセットシーン置き場（起動時に自動では作りません） |
| `docs/` | ○ | 設計書と生成時間の実測記録 |
| `tests/` | ○ | CPU だけで動くテスト |
| `start_oshi_lofi.bat` / `start_oshi_lofi_lan.bat` / `local_settings.example.bat` | ○ | 通常・LAN向けの起動バッチと PC ごとの設定の見本 |
| `local_settings.bat` | × | PC ごとの設定（見本からコピーして作る） |
| `data/` | × | 生成したシーン（`buffer/`）、お気に入り（`favorites/`）、アプリの状態（`user_state.json`） |
| `tmp/` | × | 検証用の一時ファイル置き場 |
| `.venv/` | × | Python の仮想環境 |

生成したシーンは `data/buffer/` に自動では消されずに残ります（「保存済みをランダム」で使うため）。容量が気になるときは、不要なシーンのフォルダを消してください。

## テスト（CPUのみ）

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests
```

フロントエンドの開発サーバーを使う場合は、`frontend` で `npm.cmd run dev` を実行します。`http://127.0.0.1:5173` で起動し、`/api`, `/media`, `/ws` は `127.0.0.1:8000` へプロキシされます。

## ライセンス

[MIT License](LICENSE)。モデルや ComfyUI・カスタムノードは、それぞれのライセンスに従ってください。
