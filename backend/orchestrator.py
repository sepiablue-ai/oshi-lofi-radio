from __future__ import annotations

import asyncio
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
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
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
    draw_cut_parts,
    draw_music_parts,
    draw_scene_parts,
    pick_bpm,
)
from backend.prompt_builder import (
    ACTIONS_BY_ID,
    ENGLISH_CHILL_LYRICS,
    TIME_SLOT_SPECS,
    build_scene_prompts,
    resolve_time_slot,
)
from backend.storage import StorageManager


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


# Seconds per stage measured on an RTX 4070 (2026-12-01; keyframe includes loading P-H3-Image, video is 124 frames).
# Only the starting guess: each finished stage moves the estimate toward the time it really took on this PC.
DEFAULT_STAGE_SEC: dict[str, float] = {"image": 25.0, "video": 100.0, "audio": 60.0}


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
        # newest generated scene: its newest cuts are shown with the next new cut (current_scene may be a
        # replayed library scene)
        self._last_generated: ScenePayload | None = None
        # Video pool = the cuts on screen (current_scene.video_urls). Every newly generated cut replaces the
        # oldest one right away, whatever the song; a generated next scene inherits the pool when its song starts.
        self._pool_ages: list[float] = []
        # Expected seconds per stage for the progress bar, updated with this machine's measured times
        self._stage_sec: dict[str, float] = dict(DEFAULT_STAGE_SEC)
        self._plan_secs: list[float] = []
        self._plan_done = 0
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
            # Start from the newest scene of the current time slot; the next generation adds one new cut to its cuts.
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
            self.generation.set_message("unwatched")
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

        When the next generated scene is not ready (its BGM is still being made), play a random saved scene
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
        self.generation.progress = self.generation.progress_to = 0.0
        self.generation.stage_started_at = None
        self.generation.set_message("cancelled")
        await self.broadcast_state("generation_cancelled")

    def _plan_progress(self, stages: list[str]) -> None:
        """Split the bar 0-100 % by the expected time of each stage, so it moves at an even pace."""
        self._plan_secs = [self._stage_sec[s] for s in stages]
        self._plan_done = 0
        g = self.generation
        g.progress = g.progress_to = 0.0
        g.stage_started_at = None
        g.stage_expected_sec = 0.0
        g.remaining_after_stage_sec = sum(self._plan_secs)

    @asynccontextmanager
    async def _progress_stage(self, kind: str) -> AsyncIterator[None]:
        """One stage of the plan: the browser fills its share of the bar by elapsed time."""
        g = self.generation
        i = self._plan_done
        if i >= len(self._plan_secs):  # not in the plan: keep the bar where it is
            yield
            return
        secs = self._plan_secs
        total = sum(secs) or 1.0
        g.progress = sum(secs[:i]) / total
        g.progress_to = sum(secs[: i + 1]) / total
        g.stage_expected_sec = secs[i]
        g.remaining_after_stage_sec = sum(secs[i + 1 :])
        started = time.time()
        g.stage_started_at = started
        yield
        self._stage_sec[kind] = 0.5 * self._stage_sec[kind] + 0.5 * (time.time() - started)
        self._plan_done = i + 1
        g.progress = g.progress_to
        g.stage_started_at = None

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
        # The next song is saved before its new cut exists, so it can hold one cut less than the screen: the
        # screen keeps its cuts then (the new cut is added to them when it is done), never drops to fewer.
        if (
            keep_pool
            and scene is not None
            and self.current_scene is not None
            and len(self.current_scene.video_urls) >= len(scene.video_urls)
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

    def _push_cut(self, scene_dir: Path, video_name: str, limit: int) -> int | None:
        """Put a freshly generated video on screen; returns its slot.

        Fewer than ``limit`` cuts on screen: the cut is added. Otherwise it replaces the oldest cut (a scene's
        videos are stored oldest first). Only the in-memory payload changes; the query string makes the browser
        fetch the new file even when a file with the same name was shown before.
        """
        scene = self.current_scene
        if scene is None or not scene.video_urls:
            return None
        if len(self._pool_ages) != len(scene.video_urls):
            self._pool_ages = [0.0] * len(scene.video_urls)
        urls = list(scene.video_urls)
        if len(urls) < limit:
            urls.append("")
            self._pool_ages.append(0.0)
            slot = len(urls) - 1
        else:
            slot = min(range(len(self._pool_ages)), key=lambda i: self._pool_ages[i])
        urls[slot] = f"/media/buffer/{scene_dir.name}/{video_name}?v={time.time_ns()}"
        self.current_scene = scene.model_copy(update={"video_urls": urls})
        self._pool_ages[slot] = time.time()
        return slot

    async def _show_new_cut(self, scene_dir: Path, video_name: str, *, limit: int) -> None:
        slot = self._push_cut(scene_dir, video_name, limit)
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
        """3 s first=last frame loop video (+ optional external 2x upscale). Caller sets the status message."""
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
            self.generation.set_message("upscale")
            await self.broadcast_state("generation_progress")
            await self._upscale_video(upscale_script, out)

    async def _gen_audio(
        self,
        settings: AppSettings,
        *,
        prompt: str,
        out: Path,
        time_slot: str,
        bpm: int,
        mood: str,
    ) -> None:
        """The song's BGM (YuE2): instrumental, or English vocals."""
        lyrics_arg = ENGLISH_CHILL_LYRICS.get(time_slot, "") if settings.vocal_mode == "english_vocal" else ""
        await self._run_worker(
            "backend.workers.gen_audio",
            [
                "--mode",
                settings.execution_mode,
                "--prompt",
                prompt,
                "--output",
                str(out),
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

    async def _run_pipeline(
        self,
        *,
        prefer_break: bool = False,
        forced_time_slot: TimeSlot | None = None,
    ) -> None:
        """One generation makes exactly two things: the next song (BGM) and one new video cut.

        Order: BGM -> the scene is saved and can play as the next song -> keyframe -> video. The new cut goes on
        screen at once and replaces the oldest cut there. Season, weather, music, pose and the rest are drawn
        again for every song. The scene folder holds the BGM, the newest cuts of the previous song (hard links)
        and the new cut, so a saved scene replays the cuts that were on screen with its song.
        """
        async with self._vram_lock:
            settings = self.storage.load_user_state().settings
            time_slot = forced_time_slot or resolve_time_slot(override=settings.time_slot_override)
            rng = random.Random()
            cuts_on_screen = max(1, settings.video_loop_variants)
            char_path = self.storage.get_character_path(settings.selected_character)
            char_name = char_path.stem if char_path else None

            # Cuts shown together with the new one: the newest cuts of the previous song
            prev = self._last_generated
            prev_dir = self.storage._root_for_source(prev.source) / prev.scene_id if prev else None
            kept: list[tuple[Path, dict[str, str]]] = []
            if prev is not None and prev_dir is not None and cuts_on_screen > 1:
                parts_of = list(prev.cut_parts) + [{}] * max(0, len(prev.files.videos) - len(prev.cut_parts))
                kept = [
                    (prev_dir / v, dict(c)) for v, c in zip(prev.files.videos, parts_of) if (prev_dir / v).exists()
                ][-(cuts_on_screen - 1) :]

            scene_parts, scene_ctx = draw_scene_parts(time_slot, rng, avoid=prev.scene_parts if prev else None)
            # the new cut avoids the pose, place, decor and framing of the cuts it is shown with
            vary_axes = ("location", "decor", "framing")
            cut = draw_cut_parts(
                scene_ctx,
                rng,
                prefer_break=prefer_break,
                avoid_pose_ids=[c.get("pose", "") for _, c in kept],
                avoid={axis: [c[axis] for _, c in kept if c.get(axis)] for axis in vary_axes},
            )
            action = ACTIONS_BY_ID[cut["pose"].id]
            cut_ids = {axis: p.id for axis, p in cut.items()}

            now = datetime.now().astimezone()
            scene_id = f"{now.strftime('%Y%m%d_%H%M%S')}_{time_slot}_{action.id}"
            scene_dir = self.storage.buffer_dir / scene_id
            dup = 2
            while scene_dir.exists():  # same second and same pose as an earlier scene
                scene_dir = self.storage.buffer_dir / f"{scene_id}_{dup}"
                dup += 1
            scene_id = scene_dir.name
            scene_dir.mkdir(parents=True)

            # Music avoids the previous song's genre / instruments
            music_parts = draw_music_parts(time_slot, rng, avoid=prev.scene_parts if prev else {})
            genre = music_parts.get("music_genre")
            bpm = pick_bpm(genre, rng)
            mood = next((t.split(":", 1)[1] for t in (genre.tags if genre else ()) if t.startswith("mood:")), "")
            prompts = build_scene_prompts(
                time_slot=time_slot,
                action=action,
                character_name=char_name,
                parts={**scene_parts, **cut, **music_parts},
                bpm=bpm,
            )
            prop_ids = [p.id for k, p in sorted(cut.items()) if k.startswith("prop")]
            parts_summary = "・".join(
                p.label for p in (scene_parts.get("season"), scene_parts.get("weather"), cut.get("location")) if p
            )

            self.generation.is_running = True
            self.generation.last_error = None
            self.generation.target_scene_id = scene_id
            self._plan_progress(["audio", "image", "video"])

            try:
                kept_names = [f"loop_{i + 1:02d}.mp4" for i in range(len(kept))]
                kept_parts = [c for _, c in kept]
                for (src, _), name in zip(kept, kept_names):
                    await asyncio.to_thread(_link_or_copy, src, scene_dir / name)
                new_name = f"loop_{len(kept) + 1:02d}.mp4"
                keyframe_path = scene_dir / "keyframe.png"
                if prev is not None and prev_dir is not None and (prev_dir / prev.files.keyframe).is_file():
                    # poster until the new keyframe is made (replaced, never written through the link)
                    await asyncio.to_thread(_link_or_copy, prev_dir / prev.files.keyframe, keyframe_path)

                async def publish(videos: list[str], cut_parts: list[dict[str, str]]) -> SceneMeta:
                    """Save scene_meta.json: from here on the scene can play (Slot A, or Slot B)."""
                    self.generation.step = "finalizing"
                    self.generation.set_message("finalizing")
                    await self.broadcast_state("generation_progress")
                    actual_duration = await asyncio.to_thread(
                        probe_audio_duration, scene_dir / "bgm.flac", settings.mock_audio_duration_sec
                    )
                    meta = SceneMeta(
                        scene_id=scene_id,
                        created_at=now.isoformat(timespec="seconds"),
                        time_slot=time_slot,
                        action=action.id,
                        unlocked_items=prop_ids,
                        prompts=prompts,
                        files=SceneFiles(keyframe="keyframe.png", videos=videos, audio="bgm.flac"),
                        audio_duration_sec=actual_duration,
                        is_favorite=False,
                        source="buffer",
                        action_label=f"{action.label}（{parts_summary}）" if parts_summary else action.label,
                        time_slot_label=TIME_SLOT_SPECS[time_slot].label,
                        is_break_scene=action.is_break,
                        is_rare=action.is_rare,
                        scene_parts={axis: p.id for axis, p in {**scene_parts, **music_parts}.items()},
                        cut_parts=cut_parts,
                        parts_summary=parts_summary,
                        character=char_name or "",
                    )
                    payload = self.storage.save_scene_meta(scene_dir, meta)
                    self._last_generated = payload
                    if self.current_scene is None:
                        self._set_current(payload)
                    else:
                        self.next_scene = payload
                    await self.broadcast_state("scene_ready")
                    return meta

                # 1. BGM: the next song is ready before any video is made
                async with self._progress_stage("audio"):
                    self.generation.step = "audio"
                    self.generation.set_message("audio", vocal=settings.vocal_mode)
                    await self.broadcast_state("generation_progress")
                    await self._gen_audio(
                        settings,
                        prompt=prompts.audio,
                        out=scene_dir / "bgm.flac",
                        time_slot=time_slot,
                        bpm=bpm,
                        mood=mood,
                    )
                # the very first scene has no earlier cut to show, so it is saved once its video is made
                meta = await publish(kept_names, kept_parts) if kept else None

                # 2. keyframe and 3. video of the one new cut (temporary names, then moved into place)
                new_kf = scene_dir / "new_keyframe.png"
                new_video = scene_dir / f"new_{new_name}"
                try:
                    async with self._progress_stage("image"):
                        self.generation.step = "image"
                        self.generation.set_message("image", action=action.id)
                        await self.broadcast_state("generation_progress")
                        await self._gen_keyframe(
                            settings,
                            prompt=prompts.image,
                            out=new_kf,
                            time_slot=time_slot,
                            action_id=action.id,
                            prop_ids=prop_ids,
                            char_path=char_path,
                            keep_loaded=False,
                        )
                    async with self._progress_stage("video"):
                        self.generation.set_message("video", action=action.id)
                        await self._gen_video(
                            settings,
                            keyframe=new_kf,
                            prompt=prompts.video,
                            out=new_video,
                            slot=len(kept),
                            keep_loaded=False,
                            upscale=self._upscale_plan(settings),
                        )
                    await asyncio.to_thread(os.replace, new_kf, keyframe_path)
                    await asyncio.to_thread(os.replace, new_video, scene_dir / new_name)
                finally:
                    for tmp in (new_kf, new_video):
                        await asyncio.to_thread(tmp.unlink, missing_ok=True)

                if meta is None:
                    was_empty = self.current_scene is None
                    await publish([new_name], [cut_ids])
                    promoted_to_current = was_empty
                else:
                    promoted_to_current = False
                    meta.files.videos = [*kept_names, new_name]
                    meta.cut_parts = [*kept_parts, cut_ids]
                    self._update_scene(self.storage.save_scene_meta(scene_dir, meta))
                if not promoted_to_current:
                    # the new cut replaces the oldest cut on screen right away (not only from the next song)
                    await self._show_new_cut(scene_dir, new_name, limit=cuts_on_screen)

                self.generation.is_running = False
                self.generation.step = "idle"
                self.generation.progress = self.generation.progress_to = 1.0
                self.generation.completed_count += 1
                self.generation.set_message("first_ready" if promoted_to_current else "next_ready", action=action.id)
                await self.broadcast_state("generation_completed")

                # Slot B empty (this scene went straight to Slot A or already started playing): make the next one
                self._continue_generation()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.generation.is_running = False
                self.generation.step = "error"
                self.generation.stage_started_at = None
                self.generation.last_error = str(exc)
                self.generation.set_message("error")
                await self.broadcast_state("generation_error")
