from __future__ import annotations

import argparse
import atexit
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Set OSHI_COMFY_DIR (e.g. in local_settings.bat) to the folder that contains ComfyUI\main.py
DEFAULT_COMFY_DIR = os.environ.get("OSHI_COMFY_DIR", "").strip()


def _find_comfy_python(comfy_dir: Path) -> Path | None:
    override = os.environ.get("OSHI_COMFY_PYTHON", "").strip()
    candidates = [Path(override)] if override else []
    candidates += [
        comfy_dir / ".venv" / "Scripts" / "python.exe",  # venv layout
        comfy_dir / "python_embeded" / "python.exe",  # ComfyUI Windows portable
        comfy_dir / "venv" / "Scripts" / "python.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _http_ready(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _terminate_tree(proc: subprocess.Popen | None, name: str) -> None:
    if proc is None or proc.poll() is not None:
        return
    print(f"[launcher] {name} (PID={proc.pid}) を停止しています...", flush=True)
    try:
        proc.terminate()
        proc.wait(timeout=8)
    except Exception:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            try:
                proc.kill()
            except Exception:
                pass
    print(f"[launcher] {name} を停止しました。", flush=True)


def _lan_addresses() -> list[str]:
    """IPv4 address other PCs on the LAN can reach (best effort, no network traffic).

    The default-route interface comes first; the host's other addresses (WSL / Hyper-V virtual
    adapters such as 172.x) are only a fallback because the LAN usually cannot reach them.
    """
    try:
        # UDP connect sends nothing; it only picks the interface of the default route
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            addr = s.getsockname()[0]
        if not addr.startswith(("127.", "169.254.", "0.")):
            return [addr]
    except OSError:
        pass
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return sorted({i[4][0] for i in infos if not i[4][0].startswith(("127.", "169.254."))})


def main() -> int:
    parser = argparse.ArgumentParser(description="Oshi Lo-Fi Radio + ComfyUI 統合ランチャー")
    parser.add_argument("--comfy-dir", default=DEFAULT_COMFY_DIR)
    parser.add_argument("--comfy-port", type=int, default=int(os.environ.get("OSHI_COMFY_PORT", "8195")))
    parser.add_argument("--gpu-index", default=os.environ.get("OSHI_GPU_INDEX", "0"))
    parser.add_argument("--app-host", default=os.environ.get("OSHI_APP_HOST", "127.0.0.1"))
    parser.add_argument("--app-port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--comfy-wait-sec", type=int, default=120)
    args = parser.parse_args()

    comfy_dir = Path(args.comfy_dir) if args.comfy_dir else None
    comfy_python = _find_comfy_python(comfy_dir) if comfy_dir else None
    comfy_main = comfy_dir / "ComfyUI" / "main.py" if comfy_dir else None
    comfy_url = f"http://127.0.0.1:{args.comfy_port}"
    # 0.0.0.0 / :: listen on every interface but cannot be opened as a URL; this PC uses loopback
    listen_all = args.app_host in ("0.0.0.0", "::")
    local_host = "127.0.0.1" if listen_all else args.app_host
    app_url = f"http://{local_host}:{args.app_port}"

    comfy_proc: subprocess.Popen | None = None
    app_proc: subprocess.Popen | None = None
    started_comfy_here = False
    cleaned_up = False

    def cleanup() -> None:
        nonlocal cleaned_up
        if cleaned_up:
            return
        cleaned_up = True
        _terminate_tree(app_proc, "Oshi Lo-Fi App")
        if started_comfy_here:
            _terminate_tree(comfy_proc, "ComfyUI")
        else:
            print("[launcher] 既存のComfyUIプロセスは維持しました。", flush=True)

    atexit.register(cleanup)

    def handle_signal(_signum: int, _frame: object) -> None:
        print("\n[launcher] 終了シグナルを受信しました。停止処理を開始します...", flush=True)
        cleanup()
        raise SystemExit(0)

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handle_signal)

    try:
        # 1. Start ComfyUI if not already running on target port
        if _http_ready(f"{comfy_url}/system_stats"):
            print(f"[launcher] 既に起動中の ComfyUI ({comfy_url}) を再利用します。", flush=True)
        else:
            if comfy_dir is None:
                print(
                    "[launcher] エラー: ComfyUI の場所が未設定です。local_settings.example.bat を "
                    "local_settings.bat にコピーして OSHI_COMFY_DIR を設定するか、--comfy-dir を指定してください。",
                    flush=True,
                )
                return 1
            if comfy_python is None or not comfy_main.exists():
                print(f"[launcher] エラー: ComfyUI が見つかりません: {comfy_dir}", flush=True)
                print("[launcher] ComfyUI\\main.py と python（.venv / python_embeded）があるフォルダを指定してください。", flush=True)
                return 1

            comfy_env = os.environ.copy()
            # Match run_comfyui.bat invariants
            comfy_env["CUDA_VISIBLE_DEVICES"] = str(args.gpu_index)
            comfy_env["PYTHONIOENCODING"] = "utf-8"

            comfy_cmd = [
                str(comfy_python),
                "-X",
                "utf8",
                "-s",
                str(comfy_main),
                "--listen",
                "127.0.0.1",
                "--port",
                str(args.comfy_port),
                "--disable-pinned-memory",
            ]
            print(
                f"[launcher] ComfyUI を GPU {args.gpu_index} / port {args.comfy_port} で起動しています...",
                flush=True,
            )
            comfy_proc = subprocess.Popen(
                comfy_cmd,
                cwd=str(comfy_dir),
                env=comfy_env,
            )
            started_comfy_here = True

            deadline = time.monotonic() + args.comfy_wait_sec
            while time.monotonic() < deadline:
                if comfy_proc.poll() is not None:
                    print(
                        f"[launcher] エラー: ComfyUI が起動中に終了しました (exit={comfy_proc.returncode})",
                        flush=True,
                    )
                    return 1
                if _http_ready(f"{comfy_url}/system_stats"):
                    print(f"[launcher] ComfyUI 起動完了 ({comfy_url})", flush=True)
                    break
                time.sleep(1.5)
            else:
                print(f"[launcher] エラー: ComfyUI の起動待機がタイムアウトしました ({args.comfy_wait_sec}s)", flush=True)
                return 1

        # 2. Start Oshi Lo-Fi Radio FastAPI server
        app_cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            args.app_host,
            "--port",
            str(args.app_port),
        ]
        print(f"[launcher] Oshi Lo-Fi Radio アプリを起動しています ({app_url})...", flush=True)
        app_env = os.environ.copy()
        app_env["OSHI_EXECUTION_MODE"] = "comfyui"
        # lets the in-app "quit" tell the user whether ComfyUI goes down with the app
        app_env["OSHI_LAUNCHER_STARTED_COMFY"] = "1" if started_comfy_here else "0"
        app_proc = subprocess.Popen(app_cmd, cwd=str(BASE_DIR), env=app_env)

        for _ in range(40):
            if app_proc.poll() is not None:
                print(f"[launcher] エラー: アプリが起動中に終了しました (exit={app_proc.returncode})", flush=True)
                return 1
            if _http_ready(f"{app_url}/api/health"):
                print(f"[launcher] アプリ起動完了: {app_url}", flush=True)
                if listen_all:
                    lan = _lan_addresses()
                    for addr in lan:
                        print(f"[launcher] 同じLANの別の端末からは: http://{addr}:{args.app_port}", flush=True)
                    if not lan:
                        print("[launcher] LAN の IP アドレスを取得できませんでした。ipconfig で確認してください。", flush=True)
                print("[launcher] 終了するときは、画面右下の電源ボタン（アプリを終了）を押すか、", flush=True)
                print("[launcher] このウィンドウで Ctrl+C を押してください。", flush=True)
                if not args.no_browser:
                    webbrowser.open(app_url)
                break
            time.sleep(0.5)

        # Wait until the app exits (or user presses Ctrl+C / closes window)
        return app_proc.wait()
    finally:
        cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
