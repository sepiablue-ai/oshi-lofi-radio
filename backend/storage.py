from __future__ import annotations

import json
import shutil
from pathlib import Path

from backend.config import (
    BUFFER_DIR,
    CHARACTER_DIR,
    DEFAULT_EXECUTION_MODE,
    FAVORITES_DIR,
    PRESETS_DIR,
    USER_STATE_PATH,
    ensure_directories,
)
from backend.models import SceneMeta, ScenePayload, UserState

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class StorageManager:
    """Manages user_state.json, buffer/favorite/preset scenes, and character assets."""

    def __init__(
        self,
        *,
        presets_dir: Path = PRESETS_DIR,
        buffer_dir: Path = BUFFER_DIR,
        favorites_dir: Path = FAVORITES_DIR,
        character_dir: Path = CHARACTER_DIR,
        user_state_path: Path = USER_STATE_PATH,
    ) -> None:
        self.presets_dir = presets_dir
        self.buffer_dir = buffer_dir
        self.favorites_dir = favorites_dir
        self.character_dir = character_dir
        self.user_state_path = user_state_path
        ensure_directories()
        for path in (self.presets_dir, self.buffer_dir, self.favorites_dir, self.character_dir):
            path.mkdir(parents=True, exist_ok=True)
        self.user_state_path.parent.mkdir(parents=True, exist_ok=True)

    # --- User State ---
    def load_user_state(self) -> UserState:
        if not self.user_state_path.exists():
            state = UserState()
            if DEFAULT_EXECUTION_MODE == "comfyui":
                state.settings.execution_mode = "comfyui"
            self.save_user_state(state)
            return state
        try:
            raw = json.loads(self.user_state_path.read_text(encoding="utf-8"))
            state = UserState.model_validate(raw)
        except Exception:
            state = UserState()
        return state

    def save_user_state(self, state: UserState) -> None:
        self.user_state_path.write_text(
            state.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def add_work_seconds(self, elapsed_seconds: int) -> UserState:
        state = self.load_user_state()
        state.total_work_seconds += elapsed_seconds
        self.save_user_state(state)
        return state

    def list_characters(self) -> list[str]:
        if not self.character_dir.exists():
            return []
        files = [
            p.name
            for p in sorted(self.character_dir.iterdir())
            if p.is_file() and p.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS
        ]
        return files

    def get_character_path(self, filename: str | None) -> Path | None:
        if not filename:
            chars = self.list_characters()
            if not chars:
                return None
            filename = chars[0]
        candidate = (self.character_dir / Path(filename).name).resolve()
        if candidate.parent == self.character_dir.resolve() and candidate.exists():
            return candidate
        return None

    # --- Scene Metadata & Media URLs ---
    def _root_for_source(self, source: str) -> Path:
        if source == "preset":
            return self.presets_dir
        if source == "favorite":
            return self.favorites_dir
        return self.buffer_dir

    def _url_prefix_for_source(self, source: str) -> str:
        if source == "preset":
            return "/media/presets"
        if source == "favorite":
            return "/media/favorites"
        return "/media/buffer"

    def to_payload(self, meta: SceneMeta) -> ScenePayload:
        prefix = f"{self._url_prefix_for_source(meta.source)}/{meta.scene_id}"
        return ScenePayload(
            **meta.model_dump(),
            keyframe_url=f"{prefix}/{meta.files.keyframe}",
            video_urls=[f"{prefix}/{v}" for v in meta.files.videos],
            audio_url=f"{prefix}/{meta.files.audio}",
        )

    def read_scene_dir(self, scene_dir: Path, source: str) -> ScenePayload | None:
        meta_path = scene_dir / "scene_meta.json"
        if not meta_path.exists():
            return None
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            raw["source"] = source
            if source == "favorite":
                raw["is_favorite"] = True
            meta = SceneMeta.model_validate(raw)
        except Exception:
            return None

        # Verify core media files exist
        if not (scene_dir / meta.files.audio).exists():
            return None
        existing_videos = [v for v in meta.files.videos if (scene_dir / v).exists()]
        if not existing_videos:
            return None
        meta.files.videos = existing_videos
        return self.to_payload(meta)

    def list_scenes(self, source: str) -> list[ScenePayload]:
        root = self._root_for_source(source)
        if not root.exists():
            return []
        scenes: list[ScenePayload] = []
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            scene = self.read_scene_dir(entry, source)
            if scene is not None:
                scenes.append(scene)
        scenes.sort(key=lambda s: s.created_at, reverse=True)
        return scenes

    def count_scenes(self, source: str) -> int:
        """Number of finished scenes (folders with scene_meta.json) without reading every meta file."""
        root = self._root_for_source(source)
        if not root.exists():
            return 0
        return sum(1 for entry in root.iterdir() if (entry / "scene_meta.json").is_file())

    def find_scene(self, scene_id: str) -> tuple[ScenePayload, Path] | None:
        for source in ("favorite", "buffer", "preset"):
            candidate = self._root_for_source(source) / scene_id
            if candidate.is_dir():
                payload = self.read_scene_dir(candidate, source)
                if payload is not None:
                    return payload, candidate
        return None

    def save_scene_meta(self, scene_dir: Path, meta: SceneMeta) -> ScenePayload:
        scene_dir.mkdir(parents=True, exist_ok=True)
        meta_path = scene_dir / "scene_meta.json"
        meta_path.write_text(meta.model_dump_json(indent=2), encoding="utf-8")
        return self.to_payload(meta)

    def copy_to_favorites(self, scene_id: str) -> ScenePayload | None:
        found = self.find_scene(scene_id)
        if found is None:
            return None
        scene, src_dir = found
        dst_dir = self.favorites_dir / scene.scene_id
        if src_dir.resolve() != dst_dir.resolve():
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            shutil.copytree(src_dir, dst_dir)

        updated = SceneMeta.model_validate(
            {
                **scene.model_dump(exclude={"keyframe_url", "video_urls", "audio_url"}),
                "is_favorite": True,
                "source": "favorite",
            }
        )
        # Also mark original buffer copy as favorite if present
        buf_meta_path = self.buffer_dir / scene.scene_id / "scene_meta.json"
        if buf_meta_path.exists():
            try:
                buf_raw = json.loads(buf_meta_path.read_text(encoding="utf-8"))
                buf_raw["is_favorite"] = True
                buf_meta_path.write_text(json.dumps(buf_raw, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return self.save_scene_meta(dst_dir, updated)

    def remove_favorite(self, scene_id: str) -> bool:
        target = self.favorites_dir / scene_id
        if not target.exists():
            return False
        shutil.rmtree(target)
        buf_meta_path = self.buffer_dir / scene_id / "scene_meta.json"
        if buf_meta_path.exists():
            try:
                buf_raw = json.loads(buf_meta_path.read_text(encoding="utf-8"))
                buf_raw["is_favorite"] = False
                buf_meta_path.write_text(json.dumps(buf_raw, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return True

    def remove_incomplete_scenes(self) -> list[str]:
        """Delete buffer folders of generations that stopped before finishing.

        A scene is written to `scene_meta.json` only once its first cut and BGM are done, so a folder without it
        can never be played or listed. Call this only while no generation is running.
        """
        removed: list[str] = []
        if not self.buffer_dir.exists():
            return removed
        for entry in self.buffer_dir.iterdir():
            if entry.is_dir() and not (entry / "scene_meta.json").exists():
                shutil.rmtree(entry, ignore_errors=True)
                removed.append(entry.name)
        return removed
