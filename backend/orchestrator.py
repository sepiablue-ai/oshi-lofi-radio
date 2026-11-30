from __future__ import annotations

import asyncio
import random
import json
import shutil
import subprocess
import sys
import urllib.request
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from backend.config import BASE_DIR, REALESRGAN_VIDEO_SCRIPT
from backend.models import (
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
    DrawContext,
    PromptPart,
    draw_cut_parts,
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
        # Generation runs only while a browser tab is open (closing the tab must not leave the GPU working)
        self.require_viewer = True
        self._unwatched_task: asyncio.Task[None] | None = None

    async def startup(self, *, auto_trigger: bool = True) -> None:
        """Initialize Slot A from existing real scenes (no mock preset); wait cleanly until first scene is ready."""
        user_state = self.storage.load_user_state()

        if user_state.playback_mode == "favorites_only":
            favs = self.storage.list_scenes("favorite")
            self.current_scene = favs[0] if favs else None
        else:
            buffered = self.storage.list_scenes("buffer")
            self._last_generated = buffered[0] if buffered else None
            if user_state.playback_mode == "library":
                self.current_scene = self._pick_library_scene()
            else:
                self.current_scene = buffered[0] if buffered else None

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
            buffer_scenes=self.storage.list_scenes("buffer"),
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
                self.current_scene = favs[0]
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
        self.current_scene = scene
        await self.broadcast_state("scene_selected")
        return scene

    async def advance_scene(self, *, prefer_break: bool = False) -> dict[str, Any]:
        """Transition Slot A -> Slot B on track end or manual skip.

        When the next generated scene is not ready (e.g. a new room needs all cuts), play a random saved scene
        instead of repeating the current song.
        """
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
                self.current_scene = favs[self._favorite_cursor]
                self.next_scene = favs[(self._favorite_cursor + 1) % len(favs)]
            else:
                fallback_used = True
                fallback_reason = "no_favorites_saved"
        elif user_state.playback_mode == "library":
            picked = self._pick_library_scene(exclude={current_id} if current_id else None)
            if picked is not None:
                self.current_scene = picked
            else:
                fallback_used = True
                fallback_reason = "repeat_current_scene"
        else:
            if self.next_scene is not None:
                self.current_scene = self.next_scene
                self.next_scene = None
                if user_state.settings.auto_generate_next:
                    self.schedule_next_generation(prefer_break=prefer_break or self.pomodoro.phase == "break")
            else:
                fallback_used = True
                picked = self._pick_library_scene(exclude={current_id} if current_id else None)
                if picked is not None:
                    self.current_scene = picked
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

    async def _run_pipeline(
        self,
        *,
        prefer_break: bool = False,
        forced_time_slot: TimeSlot | None = None,
    ) -> None:
        async with self._vram_lock:
            user_state = self.storage.load_user_state()
            settings = user_state.settings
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

            cut_parts_list: list[dict[str, PromptPart]] = []
            for slot in slots:
                cut = draw_cut_parts(scene_ctx, rng, prefer_break=prefer_break, avoid_pose_ids=used_pose_ids)
                used_pose_ids.append(cut["pose"].id)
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

            cut_prompts_list = [
                build_scene_prompts(
                    time_slot=time_slot,
                    action=cut_act,
                    character_name=char_name,
                    parts={**scene_parts, **cut},
                )
                for cut_act, cut in zip(cut_actions, cut_parts_list)
            ]
            prompts = cut_prompts_list[0]
            n_gen = len(slots)
            prop_ids = [p.id for k, p in sorted(scene_parts.items()) if k.startswith("prop")]
            parts_summary = "・".join(
                p.label for p in (scene_parts.get("season"), scene_parts.get("weather"), scene_parts.get("decor")) if p
            )

            self.generation.is_running = True
            self.generation.last_error = None
            self.generation.target_scene_id = scene_id

            try:
                # Generate N distinct 3s scenes (default 3) using batched stage order:
                # Stage 1: All N keyframes (single P-H3-Image load -> /free after last)
                # Stage 2: All N 3s videos (single pi-H3 2step load -> /free after last)
                # Stage 3: Optional lightweight realesr-animevideov3 2x upscale on all N videos
                # Stage 4: 1 part BGM (3 min, single YuE2 load -> /free)
                # Each scene folder stays self-contained (buffer pruning, favorites): copy the reused cuts.
                video_files = [f"loop_{i + 1:02d}.mp4" for i in range(variants)]
                if base_dir is not None:
                    for i in range(variants):
                        if i in slots:
                            continue
                        for name in (video_files[i], _keyframe_name(i)):
                            src = base_dir / name
                            if src.exists():
                                await asyncio.to_thread(shutil.copy2, src, scene_dir / name)

                # Stage 1: All keyframes consecutively (keep P-H3-Image loaded across cuts)
                keyframe_paths: list[Path] = []
                for g_idx, (slot, cut_act, cut_prompts) in enumerate(zip(slots, cut_actions, cut_prompts_list)):
                    self.generation.step = "image"
                    self.generation.progress = 0.05 + (0.20 * g_idx / n_gen)
                    self.generation.message = f"基準絵 {g_idx + 1}/{n_gen} 生成中 ({cut_act.label})"
                    await self.broadcast_state("generation_progress")

                    cut_kf = scene_dir / _keyframe_name(slot)
                    img_args = [
                        "--mode",
                        settings.execution_mode,
                        "--prompt",
                        cut_prompts.image,
                        "--output",
                        str(cut_kf),
                        "--time-slot",
                        time_slot,
                        "--action",
                        cut_act.id,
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
                        img_args.extend(["--reference", str(char_path)])
                    if g_idx < n_gen - 1:
                        img_args.append("--no-free-vram")
                    await self._run_worker("backend.workers.gen_image", img_args)
                    keyframe_paths.append(cut_kf)

                # Stage 2: All 3s videos consecutively (keep pi-H3 2step loaded across cuts)
                defer_anime_upscale = (
                    settings.execution_mode == "comfyui"
                    and settings.video_upscale_model == "realesr-animevideov3-x2"
                )
                video_paths: list[Path] = []
                for g_idx, (slot, cut_act, cut_prompts, cut_kf) in enumerate(
                    zip(slots, cut_actions, cut_prompts_list, keyframe_paths)
                ):
                    self.generation.step = "video"
                    self.generation.progress = 0.28 + (0.36 * g_idx / n_gen)
                    self.generation.message = f"3秒動画 {g_idx + 1}/{n_gen} 生成中 ({cut_act.label})"
                    await self.broadcast_state("generation_progress")

                    vid_name = video_files[slot]
                    vid_path = scene_dir / vid_name
                    vid_args = [
                        "--mode",
                        settings.execution_mode,
                        "--first-frame",
                        str(cut_kf),
                        "--last-frame",
                        str(cut_kf),
                        "--prompt",
                        cut_prompts.video,
                        "--output",
                        str(vid_path),
                        "--duration",
                        str(settings.video_duration_sec),
                        "--variant",
                        str(slot),
                        "--width",
                        str(settings.video_width),
                        "--height",
                        str(settings.video_height),
                        "--upscale-model",
                        "none" if defer_anime_upscale else settings.video_upscale_model,
                        "--comfyui-url",
                        settings.comfyui_url,
                        "--comfyui-output-dir",
                        settings.comfyui_output_dir,
                        "--command-template",
                        settings.worker_commands.video_command,
                    ]
                    if g_idx < n_gen - 1:
                        vid_args.append("--no-free-vram")
                    await self._run_worker("backend.workers.gen_video", vid_args)
                    video_paths.append(vid_path)

                # Stage 3: Lightweight realesr-animevideov3 2x upscale after ComfyUI VRAM is freed
                if defer_anime_upscale:
                    upscale_script = Path(REALESRGAN_VIDEO_SCRIPT) if REALESRGAN_VIDEO_SCRIPT else None
                    if upscale_script is None or not upscale_script.exists():
                        print(
                            "[orchestrator] realesr-animevideov3-x2 selected but OSHI_REALESRGAN_SCRIPT "
                            "is not set or missing; skipping upscale",
                            flush=True,
                        )
                    else:
                        for v_idx, vid_path in enumerate(video_paths):
                            self.generation.step = "video"
                            self.generation.progress = 0.65 + (0.12 * v_idx / n_gen)
                            self.generation.message = f"2倍アップスケール {v_idx + 1}/{n_gen} (realesr-animevideov3)"
                            await self.broadcast_state("generation_progress")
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

                # Stage 4: Audio Gen Worker (YuE2 - 3-minute part BGM, instrumental or English vocal)
                self.generation.step = "audio"
                self.generation.progress = 0.80
                vocal_label = "英語ボーカル" if settings.vocal_mode == "english_vocal" else "歌なしBGM"
                self.generation.message = f"パートBGM生成中 ({vocal_label} / YuE2)"
                await self.broadcast_state("generation_progress")

                audio_path = scene_dir / "bgm.wav"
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
                self.generation.progress = 0.94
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
                        audio="bgm.wav",
                    ),
                    audio_duration_sec=actual_duration,
                    is_favorite=False,
                    source="buffer",
                    action_label=f"{action.label}（{parts_summary}）" if parts_summary else action.label,
                    time_slot_label=TIME_SLOT_SPECS[time_slot].label,
                    is_break_scene=action.is_break,
                    is_rare=action.is_rare,
                    scene_parts={axis: p.id for axis, p in scene_parts.items()},
                    cut_parts=cut_part_ids,
                    parts_summary=parts_summary,
                    character=char_name or "",
                    roll_count=roll_count,
                )
                payload = self.storage.save_scene_meta(scene_dir, meta)
                self._last_generated = payload
                promoted_to_current = False
                if self.current_scene is None:
                    self.current_scene = payload
                    promoted_to_current = True
                else:
                    self.next_scene = payload

                protected = [s.scene_id for s in (self.current_scene, self.next_scene, self._last_generated) if s]
                self.storage.prune_buffer(limit=settings.buffer_limit, protected_scene_ids=protected)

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

                # If this was the first scene (promoted to Slot A), immediately start pre-generating Slot B
                if (
                    promoted_to_current
                    and user_state.playback_mode == "infinite"
                    and settings.auto_generate_next
                ):
                    self.schedule_next_generation(prefer_break=self.pomodoro.phase == "break", force=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.generation.is_running = False
                self.generation.step = "error"
                self.generation.last_error = str(exc)
                self.generation.message = f"生成エラー: {exc}"
                await self.broadcast_state("generation_error")
