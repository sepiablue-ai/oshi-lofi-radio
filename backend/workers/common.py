from __future__ import annotations

import gc
import subprocess
import sys
from pathlib import Path


def run_command_template(template: str, variables: dict[str, str]) -> None:
    """Execute a user-configured external model CLI command template."""
    if not template.strip():
        raise ValueError("command mode requires a non-empty command template in settings.")
    command = template.format(**variables)
    print(f"[worker] executing command: {command}", flush=True)
    completed = subprocess.run(command, shell=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"External worker command failed with exit code {completed.returncode}")


def cleanup_memory() -> None:
    """Release Python memory and (when explicitly using CUDA in real mode) empty cache."""
    gc.collect()
    # Never import torch in mock mode so GPU/CUDA is not even initialized.
    if "torch" in sys.modules:
        torch_mod = sys.modules["torch"]
        cuda = getattr(torch_mod, "cuda", None)
        if cuda is not None and callable(getattr(cuda, "is_available", None)):
            if cuda.is_available():
                cuda.empty_cache()


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
