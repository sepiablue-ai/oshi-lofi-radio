from __future__ import annotations

import asyncio
import filecmp
import random
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from backend.config import BASE_DIR, REALESRGAN_VIDEO_SCRIPT
from backend.models import (
    AppSettings,
    AppStateResponse,
    GenerationStatus,
    PlaybackMode,
    PomodoroStatus,
    SceneFiles,
    SceneMeta,
    ScenePayload,
    TimeSlot,
)
from backend.preset_generator import ensure_default_preset
from backend.prompt_parts import (
    PARTS,
    PROP_AXIS,
    DrawContext,
    PromptPart,
    draw_cut_parts,
    draw_music_parts,
    pick_bpm,
    draw_scene_parts,
    rebuild_scene_parts,
)
from backend.prompt_builder import (
    ACTIONS_BY_ID,
    ENGLISH_CHILL_LYRICS,
    TIME_SLOT_SPECS,
    build_scene_prompts,
    resolve_time_slot,
)
from backend.storage import StorageManager


def _keyframe_name(slot: int) -> str:
    """Keyframe file of cut ``slot`` (cut 0's keyframe is the scene poster)."""
    return "keyframe.png" if slot == 0 else f"keyframe_{slot + 1:02d}.png"


def _placeholder_slots(scene_dir: Path, videos: list[str]) -> list[int]:
    """Cuts whose video is still a byte-identical copy of an earlier cut of the same scene.

    A new room plays its first cut in every slot until the other cuts are made; a generation stopped in
    between (app shutdown, error) leaves those copies in the saved scene (user report 2026-11-30).
    """
    out: list[int] = []
    paths = [scene_dir / v for v in videos]
    for i, path in enumerate(paths):
        if not path.is_file():
            continue
        size = path.stat().st_size
        for earlier in paths[:i]:
            if earlier.is_file() and earlier.stat().st_size == size and filecmp.cmp(earlier, path, shallow=False):
                out.append(i)
                break
    return out


def _cut_video_prompt(scene: SceneMeta, slot: int) -> str | None:
    """Rebuild the video prompt of cut ``slot`` from the part ids the scene recorded (None if it cannot)."""
    if slot >= len(scene.cut_parts):
        return None
    ids = {**scene.scene_parts, **scene.cut_parts[slot]}
    parts: dict[str, PromptPart] = {}
    for key, part_id in ids.items():
        axis = PROP_AXIS if key.startswith("prop") else key
        part = next((p for p in PARTS.get(axis, []) if p.id == part_id), None)
        if part is not None:
            parts[key] = part
    action = ACTIONS_BY_ID.get(ids.get("pose", ""))
    if action is None:
        return None
    return build_scene_prompts(time_slot=scene.time_slot, action=action, parts=parts).video


def _link_or_copy(src: Path, dst: Path) -> None:
    """Reuse an unchanged cut without a second copy on disk (hard link); copy when linking is not possible.

    Only for files that are never rewritten in place: writing into a hard link would change both scenes.
    """
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def probe_audio_duration(audio_path: Path, fallback: float) -> float:
    """Measure audio duration via stdlib wave or ffprobe."""
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return round(frames / rate, 2)
        except Exception:
            pass
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if out:
            return round(float(out), 2)
    except Exception:
        pass
    return round(fallback, 2)


class SceneOrchestrator:
    """Manages Slot A/B double buffering and strictly serial subprocess generation."""

    def __init__(self, storage: StorageManager) -> None:
        self.storage = storage
        self.current_scene: ScenePayload | None = None
        self.next_scene: ScenePayload | None = None
        self.generation = GenerationStatus()
        self.pomodoro = PomodoroStatus()
        self._vram_lock = asyncio.Lock()
        self._gen_task: asyncio.Task[None] | None = None
        self._active_proc: asyncio.subprocess.Process | None = None
        self._clients: set[WebSocket] = set()
        self._favorite_cursor: int = 0
        self._played_scene_ids: set[str] = set()
        # newest generated scene: base of the rolling cuts (current_scene may be a replayed library scene)
        self._last_generated: ScenePayload | None = None
        # Video pool = the cuts on screen (current_scene.video_urls). Every newly generated cut replaces the
        # oldest one right away, whatever the song; a generated next scene inherits the pool when its song starts.
        self._pool_ages: list[float] = []
        # Generation runs only while a browser tab is open (closing the tab must not leave the GPU working)
        self.require_viewer = True
        self._unwatched_task: asyncio.Task[None] | None = None

    async def startup(self, *, auto_trigger: bool = True) -> None:
        """Initialize Slot A from existing real scenes (no mock preset); wait cleanly until first scene is ready."""
        user_state = self.storage.load_user_state()
        # Nothing is generating yet: every folder without scene_meta.json is a generation that was stopped midway
        self.storage.remove_incomplete_scenes()

        if user_state.playback_mode == "favorites_only":
            favs = self.storage.list_scenes("favorite")
            self._set_current(favs[0] if favs else None)
        else:
            buffered = self.storage.list_scenes("buffer")
            # Start from the newest scene of the current time slot: its room can keep rolling (one new cut, swapped
            # in within the first song) instead of building a whole new room (three cuts) before anything changes.
            slot = resolve_time_slot(override=user_state.settings.time_slot_override)
            same_slot = [s for s in buffered if s.time_slot == slot]
            start = same_slot[0] if same_slot else (buffered[0] if buffered else None)
            self._last_generated = start
            if user_state.playback_mode == "library":
                self._set_current(self._pick_library_scene())
            else:
                self._set_current(start)

        if (
            auto_trigger
            and user_state.playback_mode == "infinite"
            and user_state.settings.auto_generate_next
            and (self.current_scene is None or self.next_scene is None)
        ):
            self.schedule_next_generation()

    async def shutdown(self) -> None:
        await self.cancel_generation()

    # --- WebSocket broadcast ---
    UNWATCHED_GRACE_SEC = 60.0  # a reload briefly drops the socket; only a closed tab stays away this long

    async def register_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)
        if self._unwatched_task and not self._unwatched_task.done():
            self._unwatched_task.cancel()
        await ws.send_text(self.get_state().model_dump_json())
        # Resume generation paused while nobody was watching
        user_state = self.storage.load_user_state()
        if (
            user_state.playback_mode == "infinite"
            and user_state.settings.auto_generate_next
            and self.next_scene is None
            and not self.generation.is_running
        ):
            self.schedule_next_generation()

    def unregister_ws(self, ws: WebSocket) -> None:
        self._clients.discard(ws)
        if not self._clients and self.require_viewer:
            if self._unwatched_task and not self._unwatched_task.done():
                self._unwatched_task.cancel()
            self._unwatched_task = asyncio.create_task(self._stop_when_unwatched())

    async def _stop_when_unwatched(self) -> None:
        await asyncio.sleep(self.UNWATCHED_GRACE_SEC)
        if self._clients:
            return
        if self.generation.is_running:
            await self.cancel_generation()
            self.generation.message = "ブラウザが閉じられたので生成を止めました"
        settings = self.storage.load_user_state().settings
        if settings.execution_mode == "comfyui":
            await asyncio.to_thread(self._free_comfyui_vram, settings.comfyui_url)

    async def broadcast_state(self, event: str = "state_update", extra: dict[str, Any] | None = None) -> None:
        if not self._clients:
            return
        payload = json.dumps(
            {
                "event": event,
                "state": self.get_state().model_dump(),
                "extra": extra or {},
            },
            ensure_ascii=False,
        )
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    def get_state(self) -> AppStateResponse:
        user_state = self.storage.load_user_state()
        current_slot = resolve_time_slot(override=user_state.settings.time_slot_override)
        return AppStateResponse(
            current_scene=self.current_scene,
            next_scene=self.next_scene,
            playback_mode=user_state.playback_mode,
            generation=self.generation,
            pomodoro=self.pomodoro,
            user_state=user_state,
            favorites=self.storage.list_scenes("favorite"),
            buffer_count=self.storage.count_scenes("buffer"),
            presets=self.storage.list_scenes("preset"),
            characters=self.storage.list_characters(),
            current_time_slot=current_slot,
        )

    # --- Playback & Double Buffering ---
    async def set_playback_mode(self, mode: PlaybackMode) -> AppStateResponse:
        user_state = self.storage.load_user_state()
        user_state.playback_mode = mode
        self.storage.save_user_state(user_state)

        if mode == "favorites_only":
            favs = self.storage.list_scenes("favorite")
            if favs:
                self._favorite_cursor = 0
                self._set_current(favs[0])
                self.next_scene = favs[1 % len(favs)] if len(favs) > 1 else favs[0]
        elif mode == "library":
            self.next_scene = None
        elif self.next_scene is None and user_state.settings.auto_generate_next:
            self.schedule_next_generation()

        if mode != "infinite":
            # Saving power: stop any running generation and release the models from VRAM
            await self.cancel_generation()
            await asyncio.to_thread(self._free_comfyui_vram, user_state.settings.comfyui_url)

        await self.broadcast_state("mode_changed")
        return self.get_state()

    @staticmethod
    def _comfyui_post(comfyui_url: str, path: str, body: dict[str, Any]) -> None:
        try:
            req = urllib.request.Request(
                f"{comfyui_url.rstrip('/')}{path}",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass  # ComfyUI not running: nothing to stop or free

    @classmethod
    def _stop_comfyui_work(cls, comfyui_url: str) -> None:
        """Drop queued prompts and interrupt the running one (killing the worker does not stop ComfyUI)."""
        cls._comfyui_post(comfyui_url, "/queue", {"clear": True})
        cls._comfyui_post(comfyui_url, "/interrupt", {})

    @classmethod
    def _free_comfyui_vram(cls, comfyui_url: str) -> None:
        cls._comfyui_post(comfyui_url, "/free", {"unload_models": True, "free_memory": True})

    async def select_scene_now(self, scene_id: str) -> ScenePayload | None:
        found = self.storage.find_scene(scene_id)
        if found is None:
            return None
        scene, _ = found
        self._set_current(scene)
        await self.broadcast_state("scene_selected")
        return scene

    async def advance_scene(
        self, *, prefer_break: bool = False, expected_scene_id: str | None = None
    ) -> dict[str, Any]:
        """Transition Slot A -> Slot B on track end or manual skip.

        When the next generated scene is not ready (e.g. a new room needs all cuts), play a random saved scene
        instead of repeating the current song.
        """
        if (
            expected_scene_id is not None
            and self.current_scene is not None
            and self.current_scene.scene_id != expected_scene_id
        ):
            # another tab already moved on from that song: just report the scene now playing
            return {
                "current_scene": self.current_scene,
                "next_scene": self.next_scene,
                "fallback_used": False,
                "fallback_reason": "already_advanced",
            }
        user_state = self.storage.load_user_state()
        fallback_used = False
        fallback_reason = ""
        if self.current_scene is not None:
            self._played_scene_ids.add(self.current_scene.scene_id)
        current_id = self.current_scene.scene_id if self.current_scene else None

        if user_state.playback_mode == "favorites_only":
            favs = self.storage.list_scenes("favorite")
            if favs:
                self._favorite_cursor = (self._favorite_cursor + 1) % len(favs)
                self._set_current(favs[self._favorite_cursor])
                self.next_scene = favs[(self._favorite_cursor + 1) % len(favs)]
            else:
                fallback_used = True
                fallback_reason = "no_favorites_saved"
        elif user_state.playback_mode == "library":
            picked = self._pick_library_scene(exclude={current_id} if current_id else None)
            if picked is not None:
                self._set_current(picked)
            else:
                fallback_used = True
                fallback_reason = "repeat_current_scene"
        else:
            if self.next_scene is not None:
                # new song, same pool: the newest cuts keep playing (they were swapped in as they were made)
                self._set_current(self.next_scene, keep_pool=True)
                self.next_scene = None
                if user_state.settings.auto_generate_next:
                    self.schedule_next_generation(prefer_break=prefer_break or self.pomodoro.phase == "break")
            else:
                fallback_used = True
                picked = self._pick_library_scene(exclude={current_id} if current_id else None)
                if picked is not None:
                    # only the song comes from the saved scene: the pool keeps the newest generated cuts
                    self._set_current(picked, keep_pool=True)
                    fallback_reason = "switched_to_library_scene"
                else:
                    fallback_reason = "repeat_current_scene"
                if user_state.settings.auto_generate_next and not self.generation.is_running:
                    self.schedule_next_generation(prefer_break=prefer_break or self.pomodoro.phase == "break")

        await self.broadcast_state(
            "scene_advanced",
            {"fallback_used": fallback_used, "fallback_reason": fallback_reason},
        )
        return {
            "current_scene": self.current_scene,
            "next_scene": self.next_scene,
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
        }

    # --- Serial Subprocess Generation Pipeline ---
    def schedule_next_generation(
        self,
        *,
        prefer_break: bool = False,
        time_slot: TimeSlot | None = None,
        force: bool = False,
    ) -> bool:
        if self.storage.load_user_state().playback_mode != "infinite":
            return False  # library / favorites modes keep the GPU idle
        if self.require_viewer and not self._clients:
            return False  # nobody is watching; resumes when a browser tab connects
        if self._gen_task and not self._gen_task.done():
            if not force:
                return False
        self._gen_task = asyncio.create_task(
            self._run_pipeline(prefer_break=prefer_break, forced_time_slot=time_slot)
        )
        return True

    def _continue_generation(self, *, prefer_break: bool = False) -> None:
        """After a generation: build the next song's scene if Slot B is empty.

        Once it is ready the GPU waits for the song to end. Making extra cuts in that gap delayed the next
        song's scene past the end of the song (2026-11-30), and the next song must always be on time.
        """
        user_state = self.storage.load_user_state()
        if user_state.playback_mode != "infinite" or not user_state.settings.auto_generate_next:
            return
        if self.next_scene is None:
            self.schedule_next_generation(
                prefer_break=prefer_break or self.pomodoro.phase == "break", force=True
            )

    async def cancel_generation(self) -> None:
        if self._active_proc and self._active_proc.returncode is None:
            try:
                self._active_proc.terminate()
                await asyncio.wait_for(self._active_proc.wait(), timeout=3.0)
            except Exception:
                try:
                    self._active_proc.kill()
                except Exception:
                    pass
        if self._gen_task and not self._gen_task.done():
            self._gen_task.cancel()
            try:
                await self._gen_task
            except asyncio.CancelledError:
                pass
        settings = self.storage.load_user_state().settings
        if settings.execution_mode == "comfyui":
            await asyncio.to_thread(self._stop_comfyui_work, settings.comfyui_url)
        # the stopped generation's folder can never be played (no scene_meta.json yet)
        await asyncio.to_thread(self.storage.remove_incomplete_scenes)
        self.generation.is_running = False
        self.generation.step = "idle"
        self.generation.progress = 0.0
        self.generation.message = "生成をキャンセルしました"
        await self.broadcast_state("generation_cancelled")

    def _rolling_base(
        self,
        time_slot: str,
        character: str,
        variants: int,
    ) -> tuple[ScenePayload, Path, dict[str, PromptPart], DrawContext] | None:
        """The newest generated scene to roll from, if its room still applies and all its cuts are on disk.

        After every cut of a room has been replaced once (roll_count == variants), the room changes.
        """
        base = self._last_generated
        if base is None or base.time_slot != time_slot or base.character != character:
            return None
        if base.roll_count >= variants or not base.scene_parts:
            return None
        if len(base.cut_parts) != variants or any("pose" not in c for c in base.cut_parts):
            return None
        base_dir = self.storage._root_for_source(base.source) / base.scene_id
        if len(base.files.videos) != variants or not all((base_dir / v).exists() for v in base.files.videos):
            return None
        rebuilt = rebuild_scene_parts(time_slot, base.scene_parts)
        if rebuilt is None:
            return None
        return base, base_dir, rebuilt[0], rebuilt[1]

    def _library_scenes(self) -> list[ScenePayload]:
        """Saved scenes with media: generated (buffer) and favorites."""
        seen: set[str] = set()
        out: list[ScenePayload] = []
        for scene in self.storage.list_scenes("buffer") + self.storage.list_scenes("favorite"):
            if scene.scene_id not in seen and scene.video_urls:
                seen.add(scene.scene_id)
                out.append(scene)
        return out

    def _pick_library_scene(self, exclude: set[str] | None = None) -> ScenePayload | None:
        """A random saved scene, preferring ones not played yet in this session."""
        exclude = exclude or set()
        pool = [s for s in self._library_scenes() if s.scene_id not in exclude]
        if not pool:
            return None
        fresh = [s for s in pool if s.scene_id not in self._played_scene_ids]
        if not fresh:
            self._played_scene_ids.clear()
            fresh = pool
        return random.choice(fresh)

    async def _run_worker(self, module_name: str, args: list[str]) -> None:
        """Spawn an isolated Python subprocess so VRAM/RAM is released on exit."""
        cmd = [sys.executable, "-m", module_name, *args]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(BASE_DIR),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._active_proc = proc
        try:
            stdout, stderr = await proc.communicate()
            if proc.returncode != 0:
                err_text = (stderr or stdout or b"").decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"{module_name} failed (code {proc.returncode}): {err_text[-400:]}")
        finally:
            self._active_proc = None

    def _set_current(self, scene: ScenePayload | None, *, keep_pool: bool = False) -> None:
        """Make `scene` the one on screen. keep_pool: show the current pool (newest cuts) with the new song."""
        if (
            keep_pool
            and scene is not None
            and self.current_scene is not None
            and len(self.current_scene.video_urls) == len(scene.video_urls)
        ):
            scene = scene.model_copy(update={"video_urls": list(self.current_scene.video_urls)})
        else:
            self._pool_ages = [0.0] * (len(scene.video_urls) if scene else 0)
        self.current_scene = scene

    def _update_scene(self, payload: ScenePayload) -> None:
        """A scene's metadata changed on disk: refresh the copies held in memory (the pool keeps its videos)."""
        if self._last_generated and self._last_generated.scene_id == payload.scene_id:
            self._last_generated = payload
        if self.next_scene and self.next_scene.scene_id == payload.scene_id:
            self.next_scene = payload
        if self.current_scene and self.current_scene.scene_id == payload.scene_id:
            self.current_scene = payload.model_copy(update={"video_urls": list(self.current_scene.video_urls)})

    def _push_cut(self, scene_dir: Path, video_name: str) -> int | None:
        """Replace the oldest cut on screen with a freshly generated video; returns the replaced slot.

        Only the in-memory payload changes; the query string makes the browser fetch the new file even when a
        placeholder with the same name was shown before.
        """
        scene = self.current_scene
        if scene is None or not scene.video_urls:
            return None
        if len(self._pool_ages) != len(scene.video_urls):
            self._pool_ages = [0.0] * len(scene.video_urls)
        slot = min(range(len(self._pool_ages)), key=lambda i: self._pool_ages[i])
        urls = list(scene.video_urls)
        urls[slot] = f"/media/buffer/{scene_dir.name}/{video_name}?v={time.time_ns()}"
        self.current_scene = scene.model_copy(update={"video_urls": urls})
        self._pool_ages[slot] = time.time()
        return slot

    async def _show_new_cut(self, scene_dir: Path, video_name: str) -> None:
        slot = self._push_cut(scene_dir, video_name)
        if slot is not None:
            await self.broadcast_state("cut_swapped", {"slot": slot})

    async def _upscale_video(self, upscale_script: Path, vid_path: Path) -> None:
        """Lightweight realesr-animevideov3 2x upscale (external script, run after ComfyUI freed its VRAM)."""
        raw_tmp = vid_path.with_suffix(".raw.mp4")
        vid_path.replace(raw_tmp)
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-X",
            "utf8",
            str(upscale_script),
            str(raw_tmp),
            "--scale",
            "2",
            "--output",
            str(vid_path),
            "--overwrite",
            cwd=str(BASE_DIR),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._active_proc = proc
        try:
            out_b, err_b = await proc.communicate()
            if proc.returncode != 0 or not vid_path.exists():
                raw_tmp.replace(vid_path)
                err_txt = (err_b or out_b or b"").decode("utf-8", errors="replace")[-300:]
                raise RuntimeError(f"upscale_video failed: {err_txt}")
            raw_tmp.unlink(missing_ok=True)
        finally:
            self._active_proc = None

    @staticmethod
    def _upscale_plan(settings: AppSettings) -> tuple[Path | None, str]:
        """(external upscale script or None, upscale model name passed to ComfyUI)."""
        script: Path | None = None
        if settings.execution_mode == "comfyui" and settings.video_upscale_model == "realesr-animevideov3-x2":
            script = Path(REALESRGAN_VIDEO_SCRIPT) if REALESRGAN_VIDEO_SCRIPT else None
            if script is None or not script.exists():
                print(
                    "[orchestrator] realesr-animevideov3-x2 selected but OSHI_REALESRGAN_SCRIPT "
                    "is not set or missing; skipping upscale",
                    flush=True,
                )
                script = None
        comfy = "none" if settings.video_upscale_model == "realesr-animevideov3-x2" else settings.video_upscale_model
        return script, comfy

    async def _gen_keyframe(
        self,
        settings: AppSettings,
        *,
        prompt: str,
        out: Path,
        time_slot: str,
        action_id: str,
        prop_ids: list[str],
        char_path: Path | None,
        keep_loaded: bool,
    ) -> None:
        args = [
            "--mode",
            settings.execution_mode,
            "--prompt",
            prompt,
            "--output",
            str(out),
            "--time-slot",
            time_slot,
            "--action",
            action_id,
            "--items",
            ",".join(prop_ids),
            "--width",
            str(settings.video_width),
            "--height",
            str(settings.video_height),
            "--comfyui-url",
            settings.comfyui_url,
            "--comfyui-output-dir",
            settings.comfyui_output_dir,
            "--command-template",
            settings.worker_commands.image_command,
        ]
        if char_path is not None:
            args.extend(["--reference", str(char_path)])
        if keep_loaded:
            args.append("--no-free-vram")
        await self._run_worker("backend.workers.gen_image", args)

    async def _gen_video(
        self,
        settings: AppSettings,
        *,
        keyframe: Path,
        prompt: str,
        out: Path,
        slot: int,
        keep_loaded: bool,
        upscale: tuple[Path | None, str],
    ) -> None:
        """3 s first=last frame loop video (+ optional external 2x upscale). Caller sets generation.message."""
        upscale_script, comfy_upscale = upscale
        self.generation.step = "video"
        await self.broadcast_state("generation_progress")
        args = [
            "--mode",
            settings.execution_mode,
            "--first-frame",
            str(keyframe),
            "--last-frame",
            str(keyframe),
            "--prompt",
            prompt,
            "--output",
            str(out),
            "--duration",
            str(settings.video_duration_sec),
            "--variant",
            str(slot),
            "--width",
            str(settings.video_width),
            "--height",
            str(settings.video_height),
            "--upscale-model",
            comfy_upscale,
            "--comfyui-url",
            settings.comfyui_url,
            "--comfyui-output-dir",
            settings.comfyui_output_dir,
            "--command-template",
            settings.worker_commands.video_command,
        ]
        # the external upscaler needs the VRAM, so ComfyUI frees it after every video in that case
        if keep_loaded and upscale_script is None:
            args.append("--no-free-vram")
        await self._run_worker("backend.workers.gen_video", args)
        if upscale_script is not None:
            self.generation.message = "2倍アップスケール中 (realesr-animevideov3)"
            await self.broadcast_state("generation_progress")
            await self._upscale_video(upscale_script, out)

    async def _repair_placeholder_cuts(self, settings: AppSettings) -> None:
        """Generate the cuts that a stopped generation left as copies of the first cut (see _placeholder_slots).

        Runs before the next scene is made. Each video is written to a temporary file and then moved over the
        copy, so a later scene that hard-linked the copy keeps its own file (it is repaired on its own).
        """
        jobs: list[tuple[str, Path, str, int, str]] = []
        for source in ("buffer", "favorite"):
            root = self.storage._root_for_source(source)
            for scene in self.storage.list_scenes(source):
                scene_dir = root / scene.scene_id
                for slot in await asyncio.to_thread(_placeholder_slots, scene_dir, scene.files.videos):
                    prompt = _cut_video_prompt(scene, slot)
                    if prompt and (scene_dir / _keyframe_name(slot)).exists():
                        jobs.append((source, scene_dir, scene.files.videos[slot], slot, prompt))
        if not jobs:
            return
        upscale = self._upscale_plan(settings)
        self.generation.is_running = True
        self.generation.last_error = None
        for n, (source, scene_dir, video_name, slot, prompt) in enumerate(jobs):
            self.generation.progress = 0.05 * n / len(jobs)
            self.generation.message = f"途中で止まったカットを作り直し中 {n + 1}/{len(jobs)}"
            out = scene_dir / video_name
            tmp = out.with_name(f"{out.stem}.repair{out.suffix}")
            try:
                await self._gen_video(
                    settings,
                    keyframe=scene_dir / _keyframe_name(slot),
                    prompt=prompt,
                    out=tmp,
                    slot=slot,
                    keep_loaded=n < len(jobs) - 1,
                    upscale=upscale,
                )
                await asyncio.to_thread(os.replace, tmp, out)
            finally:
                await asyncio.to_thread(tmp.unlink, missing_ok=True)
            await self._show_repaired_cut(source, scene_dir.name, video_name)

    async def _show_repaired_cut(self, source: str, scene_id: str, video_name: str) -> None:
        """Make the browser reload a repaired cut that is on screen (same file name, new content)."""
        scene = self.current_scene
        if scene is None:
            return
        prefix = f"{self.storage._url_prefix_for_source(source)}/{scene_id}/{video_name}"
        urls = list(scene.video_urls)
        hit = [i for i, u in enumerate(urls) if u.split("?", 1)[0] == prefix]
        if not hit:
            return
        for i in hit:
            urls[i] = f"{prefix}?v={time.time_ns()}"
        self.current_scene = scene.model_copy(update={"video_urls": urls})
        await self.broadcast_state("cut_swapped", {"slot": hit[0]})

    async def _run_pipeline(
        self,
        *,
        prefer_break: bool = False,
        forced_time_slot: TimeSlot | None = None,
    ) -> None:
        async with self._vram_lock:
            user_state = self.storage.load_user_state()
            settings = user_state.settings
            try:
                await self._repair_placeholder_cuts(settings)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # the copies stay playable; the repair is tried again before the next scene
                print(f"[orchestrator] repairing placeholder cuts failed: {exc}", flush=True)
            time_slot = forced_time_slot or resolve_time_slot(override=settings.time_slot_override)
            rng = random.Random()
            variants = max(1, settings.video_loop_variants)
            char_path = self.storage.get_character_path(settings.selected_character)
            char_name = char_path.stem if char_path else None

            # Rolling cuts: while the room (time slot, items, character) stays the same, keep the previous
            # scene's room and all cuts but one, and generate only one new cut (D,B,C -> D,E,C -> D,E,F).
            # One new cut + BGM fits inside one song; three new cuts do not (docs/generation_profile.md).
            roll = self._rolling_base(time_slot, char_name or "", variants)
            if roll is not None:
                base, base_dir, scene_parts, scene_ctx = roll
                slots = [base.roll_count % variants]
                cut_part_ids = [dict(c) for c in base.cut_parts]
                used_pose_ids = [c.get("pose", "") for c in base.cut_parts]
                roll_count = base.roll_count + 1
            else:
                base, base_dir = None, None
                scene_parts, scene_ctx = draw_scene_parts(
                    time_slot,
                    rng,
                    avoid=self._last_generated.scene_parts if self._last_generated else None,
                )
                slots = list(range(variants))
                cut_part_ids = [{} for _ in range(variants)]
                used_pose_ids = [c.get("pose", "") for c in self._last_generated.cut_parts] if self._last_generated else []
                roll_count = 0

            # Where she sits, decor, props and framing are drawn per cut and avoid those of the other cuts on
            # screen, so the three cuts in the pool look different (only season and weather are shared).
            vary_axes = ("location", "decor", "framing")
            avoid_cut: dict[str, list[str]] = {
                axis: [c[axis] for i, c in enumerate(cut_part_ids) if i not in slots and c.get(axis)]
                for axis in vary_axes
            }
            cut_parts_list: list[dict[str, PromptPart]] = []
            for slot in slots:
                cut = draw_cut_parts(
                    scene_ctx, rng, prefer_break=prefer_break, avoid_pose_ids=used_pose_ids, avoid=avoid_cut
                )
                used_pose_ids.append(cut["pose"].id)
                for axis in vary_axes:
                    if axis in cut:
                        avoid_cut[axis].append(cut[axis].id)
                cut_parts_list.append(cut)
                cut_part_ids[slot] = {axis: p.id for axis, p in cut.items()}
            cut_actions = [ACTIONS_BY_ID[c["pose"].id] for c in cut_parts_list]
            action = cut_actions[0]

            now = datetime.now().astimezone()
            scene_id = f"{now.strftime('%Y%m%d_%H%M%S')}_{time_slot}_{action.id}"
            scene_dir = self.storage.buffer_dir / scene_id
            dup = 2
            while scene_dir.exists():  # same second and same pose as an earlier scene
                scene_dir = self.storage.buffer_dir / f"{scene_id}_{dup}"
                dup += 1
            scene_id = scene_dir.name
            scene_dir.mkdir(parents=True)

            # Music is drawn per song (not per room) and avoids the previous song's genre / instruments
            prev_parts = self._last_generated.scene_parts if self._last_generated else {}
            music_parts = draw_music_parts(time_slot, rng, avoid=prev_parts)
            genre = music_parts.get("music_genre")
            bpm = pick_bpm(genre, rng)
            mood = next((t.split(":", 1)[1] for t in (genre.tags if genre else ()) if t.startswith("mood:")), "")

            cut_prompts_list = [
                build_scene_prompts(
                    time_slot=time_slot,
                    action=cut_act,
                    character_name=char_name,
                    parts={**scene_parts, **cut, **music_parts},
                    bpm=bpm,
                )
                for cut_act, cut in zip(cut_actions, cut_parts_list)
            ]
            prompts = cut_prompts_list[0]
            n_gen = len(slots)
            cut_prop_ids = [[p.id for k, p in sorted(c.items()) if k.startswith("prop")] for c in cut_parts_list]
            prop_ids = cut_prop_ids[0]
            parts_summary = "・".join(
                p.label
                for p in (scene_parts.get("season"), scene_parts.get("weather"), cut_parts_list[0].get("location"))
                if p
            )

            self.generation.is_running = True
            self.generation.last_error = None
            self.generation.target_scene_id = scene_id

            try:
                # Each scene folder stays self-contained (buffer pruning, favorites): link the base scene's cuts.
                video_files = [f"loop_{i + 1:02d}.mp4" for i in range(variants)]
                rolling = base_dir is not None
                if rolling:
                    # the new cut's slot too: the scene is published with the old cut there (see below)
                    for i in range(variants):
                        # extra cuts give videos unique names: copy by the name the base scene records
                        for src_name, dst_name in (
                            (base.files.videos[i], video_files[i]),
                            (_keyframe_name(i), _keyframe_name(i)),
                        ):
                            src = base_dir / src_name
                            if src.exists():
                                await asyncio.to_thread(_link_or_copy, src, scene_dir / dst_name)
                upscale = self._upscale_plan(settings)

                async def make_keyframe(g_idx: int, out: Path, *, keep_loaded: bool) -> None:
                    cut_act = cut_actions[g_idx]
                    self.generation.step = "image"
                    self.generation.message = f"基準絵 {g_idx + 1}/{n_gen} 生成中 ({cut_act.label})"
                    await self.broadcast_state("generation_progress")
                    await self._gen_keyframe(
                        settings,
                        prompt=cut_prompts_list[g_idx].image,
                        out=out,
                        time_slot=time_slot,
                        action_id=cut_act.id,
                        prop_ids=cut_prop_ids[g_idx],
                        char_path=char_path,
                        keep_loaded=keep_loaded,
                    )

                async def make_video(g_idx: int, keyframe: Path, out: Path, *, keep_loaded: bool) -> None:
                    self.generation.message = f"動画 {g_idx + 1}/{n_gen} 生成中 ({cut_actions[g_idx].label})"
                    await self._gen_video(
                        settings,
                        keyframe=keyframe,
                        prompt=cut_prompts_list[g_idx].video,
                        out=out,
                        slot=slots[g_idx],
                        keep_loaded=keep_loaded,
                        upscale=upscale,
                    )

                async def publish(cut_ids: list[dict[str, str]], *, audio_from: float, audio_to: float) -> SceneMeta:
                    """BGM, then scene_meta.json: from here on the scene can play (Slot A, or Slot B)."""
                    # Stage 4: Audio Gen Worker (YuE2 - 3-minute part BGM, instrumental or English vocal)
                    self.generation.step = "audio"
                    self.generation.progress = audio_from
                    vocal_label = "英語ボーカル" if settings.vocal_mode == "english_vocal" else "歌なしBGM"
                    self.generation.message = f"パートBGM生成中 ({vocal_label} / YuE2)"
                    await self.broadcast_state("generation_progress")

                    audio_path = scene_dir / "bgm.flac"
                    lyrics_arg = ENGLISH_CHILL_LYRICS.get(time_slot, "") if settings.vocal_mode == "english_vocal" else ""
                    await self._run_worker(
                        "backend.workers.gen_audio",
                        [
                            "--mode",
                            settings.execution_mode,
                            "--prompt",
                            prompts.audio,
                            "--output",
                            str(audio_path),
                            "--duration",
                            str(settings.mock_audio_duration_sec),
                            "--time-slot",
                            time_slot,
                            "--vocal-mode",
                            settings.vocal_mode,
                            "--lyrics",
                            lyrics_arg,
                            "--bpm",
                            str(bpm),
                            "--mood",
                            mood,
                            "--comfyui-url",
                            settings.comfyui_url,
                            "--comfyui-output-dir",
                            settings.comfyui_output_dir,
                            "--command-template",
                            settings.worker_commands.audio_command,
                        ],
                    )

                    # Finalize metadata & promote to Slot B
                    self.generation.step = "finalizing"
                    self.generation.progress = audio_to
                    self.generation.message = "メタデータ保存・バッファ整理中"
                    await self.broadcast_state("generation_progress")

                    actual_duration = await asyncio.to_thread(
                        probe_audio_duration, audio_path, settings.mock_audio_duration_sec
                    )
                    meta = SceneMeta(
                        scene_id=scene_id,
                        created_at=now.isoformat(timespec="seconds"),
                        time_slot=time_slot,
                        action=action.id,
                        unlocked_items=prop_ids,
                        prompts=prompts,
                        files=SceneFiles(
                            keyframe="keyframe.png",
                            videos=video_files,
                            audio="bgm.flac",
                        ),
                        audio_duration_sec=actual_duration,
                        is_favorite=False,
                        source="buffer",
                        action_label=f"{action.label}（{parts_summary}）" if parts_summary else action.label,
                        time_slot_label=TIME_SLOT_SPECS[time_slot].label,
                        is_break_scene=action.is_break,
                        is_rare=action.is_rare,
                        scene_parts={axis: p.id for axis, p in {**scene_parts, **music_parts}.items()},
                        cut_parts=cut_ids,
                        parts_summary=parts_summary,
                        character=char_name or "",
                        roll_count=roll_count,
                    )
                    payload = self.storage.save_scene_meta(scene_dir, meta)
                    self._last_generated = payload
                    if self.current_scene is None:
                        self._set_current(payload)
                    else:
                        self.next_scene = payload
                    return meta

                promoted_to_current = self.current_scene is None
                # Progress follows measured time on an RTX 4070 (2026-12-01): keyframe ~18 s, 124-frame video
                # ~75 s (~95 s with model load), BGM ~60 s. The old split put the last two videos (~2.5 min)
                # into 94-99 %, so the bar sat at 96 % as if it had hung.
                if rolling:
                    # BGM first, so the next song never waits for a video: H3 videos are 124 frames since 73 frames
                    # drew flying leaves and specks (2026-12-01), and one cut + BGM no longer fits in a short song.
                    # The scene goes out with the old cut in the new cut's slot; the new cut is made next and
                    # replaces it. cut_parts follows the files, so a stop in between leaves the old cut recorded.
                    slot = slots[0]
                    meta = await publish([dict(c) for c in base.cut_parts], audio_from=0.0, audio_to=0.33)
                    self.generation.message = f"次の曲の準備OK・新しいカットを生成中 ({action.label})"
                    await self.broadcast_state("scene_ready")

                    new_kf = scene_dir / f"new_{_keyframe_name(slot)}"
                    new_video = scene_dir / f"new_{video_files[slot]}"
                    try:
                        self.generation.progress = 0.35
                        await make_keyframe(0, new_kf, keep_loaded=False)
                        self.generation.progress = 0.45
                        await make_video(0, new_kf, new_video, keep_loaded=False)
                        # replacing (not writing into) the linked files keeps the base scene's cut intact
                        await asyncio.to_thread(os.replace, new_kf, scene_dir / _keyframe_name(slot))
                        await asyncio.to_thread(os.replace, new_video, scene_dir / video_files[slot])
                    finally:
                        for tmp in (new_kf, new_video):
                            await asyncio.to_thread(tmp.unlink, missing_ok=True)
                    meta.cut_parts = cut_part_ids
                    self._update_scene(self.storage.save_scene_meta(scene_dir, meta))
                    await self._show_new_cut(scene_dir, video_files[slot])
                else:
                    # New room: all keyframes (P-H3-Image stays loaded), the first cut's video, the BGM, then the
                    # scene is published and the remaining videos are swapped in as soon as each is done.
                    keyframe_paths = [scene_dir / _keyframe_name(s) for s in slots]
                    # 3 cuts: keyframes 0-9 %, first video 9-35 %, BGM 35-60 %, cut 2 60-80 %, cut 3 80-100 %; one cut fills the bar alone
                    after_first = 0.60 if n_gen > 1 else 1.0
                    first_video_at = 0.15 * after_first
                    audio_at = first_video_at + 0.5 * (after_first - first_video_at)
                    for g_idx in range(n_gen):
                        self.generation.progress = first_video_at * g_idx / n_gen
                        await make_keyframe(g_idx, keyframe_paths[g_idx], keep_loaded=g_idx < n_gen - 1)

                    self.generation.progress = first_video_at
                    await make_video(0, keyframe_paths[0], scene_dir / video_files[slots[0]], keep_loaded=False)
                    # the new cut goes on screen right away, replacing the oldest of the three
                    await self._show_new_cut(scene_dir, video_files[slots[0]])
                    # cuts still to come play the first new cut until they are swapped in
                    for g_idx in range(1, n_gen):
                        await asyncio.to_thread(
                            shutil.copy2, scene_dir / video_files[slots[0]], scene_dir / video_files[slots[g_idx]]
                        )

                    await publish(cut_part_ids, audio_from=audio_at, audio_to=after_first)
                    if promoted_to_current:
                        # its first cut is already real; the placeholder slots are replaced first
                        self._pool_ages[slots[0]] = time.time()
                    if n_gen > 1:
                        self.generation.message = f"シーン再生準備OK・残りのカットを生成中 ({action.label})"
                        await self.broadcast_state("scene_ready")
                    for g_idx in range(1, n_gen):
                        self.generation.progress = after_first + (1.0 - after_first) * (g_idx - 1) / (n_gen - 1)
                        await make_video(
                            g_idx,
                            keyframe_paths[g_idx],
                            scene_dir / video_files[slots[g_idx]],
                            keep_loaded=g_idx < n_gen - 1,
                        )
                        await self._show_new_cut(scene_dir, video_files[slots[g_idx]])

                self.generation.is_running = False
                self.generation.step = "idle"
                self.generation.progress = 1.0
                self.generation.completed_count += 1
                self.generation.message = (
                    f"初回シーン生成完了！再生準備OK ({action.label})"
                    if promoted_to_current
                    else f"次シーン準備完了 ({action.label})"
                )
                await self.broadcast_state("generation_completed")

                # Slot B empty (this scene went straight to Slot A or already started playing): build the next
                # scene; otherwise keep making cuts for the pool while this song still has time left.
                self._continue_generation()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.generation.is_running = False
                self.generation.step = "error"
                self.generation.last_error = str(exc)
                self.generation.message = f"生成エラー: {exc}"
                await self.broadcast_state("generation_error")
