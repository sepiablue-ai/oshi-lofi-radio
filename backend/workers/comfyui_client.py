from __future__ import annotations

import json
import mimetypes
import shutil
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

# Every output this app asks ComfyUI to save goes under this subfolder (oshi_lofi/..., audio/oshi_lofi/...)
APP_SUBFOLDER = "oshi_lofi"


class ComfyUIClient:
    """Minimal stdlib HTTP client for local ComfyUI API with explicit VRAM unloading."""

    def __init__(self, base_url: str = "http://127.0.0.1:8195", output_dir: Path | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.output_dir = output_dir

    def check_ready(self, timeout: float = 5.0) -> dict[str, Any]:
        with urllib.request.urlopen(f"{self.base_url}/system_stats", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def free_vram(self) -> None:
        """Unload all models and free CUDA cache on ComfyUI server."""
        body = json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/free",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()
        except Exception as exc:
            print(f"[comfyui] warning: /free failed: {exc}", flush=True)

    def upload_image(self, image_path: Path, subfolder: str = "oshi_lofi") -> str:
        """Upload an image to ComfyUI input/ and return the name usable in LoadImage."""
        boundary = f"----OshiLofiBoundary{uuid.uuid4().hex}"
        mime_type = mimetypes.guess_type(str(image_path))[0] or "application/octet-stream"
        filename = image_path.name
        file_bytes = image_path.read_bytes()

        parts = [
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
            file_bytes,
            b"\r\n",
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="subfolder"\r\n\r\n'
            f"{subfolder}\r\n".encode("utf-8"),
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
            f"true\r\n".encode("utf-8"),
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
        payload = b"".join(parts)
        req = urllib.request.Request(
            f"{self.base_url}/upload/image",
            data=payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        sub = data.get("subfolder") or ""
        name = data["name"]
        return f"{sub}/{name}" if sub else name

    def queue_prompt(self, prompt: dict[str, Any]) -> str:
        payload = json.dumps({"prompt": prompt, "client_id": f"oshi-lofi-{uuid.uuid4().hex[:8]}"}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/prompt",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"ComfyUI /prompt rejected ({exc.code}): {detail}") from exc
        if "prompt_id" not in data:
            raise RuntimeError(f"ComfyUI /prompt returned unexpected response: {data}")
        return str(data["prompt_id"])

    def wait_for_history(self, prompt_id: str, *, poll_interval: float = 1.5, timeout_sec: float = 900.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            with urllib.request.urlopen(f"{self.base_url}/history/{prompt_id}", timeout=15) as resp:
                history = json.loads(resp.read().decode("utf-8"))
            if prompt_id in history:
                entry = history[prompt_id]
                status = entry.get("status", {})
                status_str = status.get("status_str")
                if status_str == "error":
                    msgs = status.get("messages", [])
                    raise RuntimeError(f"ComfyUI prompt {prompt_id} failed: {msgs}")
                if status.get("completed") or status_str == "success":
                    return entry
            time.sleep(poll_interval)
        raise TimeoutError(f"ComfyUI prompt {prompt_id} timed out after {timeout_sec}s")

    def download_output(self, file_info: dict[str, Any], dest_path: Path) -> Path:
        """Download an output file via /view (or copy directly if local output_dir matches)."""
        filename = file_info["filename"]
        subfolder = file_info.get("subfolder", "")
        file_type = file_info.get("type", "output")
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        if self.output_dir and file_type == "output":
            local_src = self.output_dir / subfolder / filename if subfolder else self.output_dir / filename
            if local_src.exists():
                if APP_SUBFOLDER in Path(subfolder).parts:
                    # the app keeps its own copy in data/; leaving one in ComfyUI/output too only fills the disk
                    shutil.move(str(local_src), str(dest_path))
                else:
                    shutil.copy2(local_src, dest_path)
                return dest_path

        qs = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": file_type})
        with urllib.request.urlopen(f"{self.base_url}/view?{qs}", timeout=60) as resp:
            dest_path.write_bytes(resp.read())
        return dest_path
