from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import (
    BUFFER_DIR,
    CHARACTER_DIR,
    FAVORITES_DIR,
    FRONTEND_DIST_DIR,
    PRESETS_DIR,
    ensure_directories,
)
from backend.models import (
    AdvanceRequest,
    AppStateResponse,
    GenerateRequest,
    PlaybackModeRequest,
    PomodoroUpdateRequest,
    SettingsPatch,
    WorkHeartbeatRequest,
)
from backend.orchestrator import SceneOrchestrator
from backend.prompt_parts import PARTS
from backend.storage import ALLOWED_IMAGE_EXTENSIONS, StorageManager


def create_app(
    *,
    storage: StorageManager | None = None,
    auto_trigger_on_startup: bool = True,
) -> FastAPI:
    ensure_directories()
    store = storage or StorageManager()
    orchestrator = SceneOrchestrator(store)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await orchestrator.startup(auto_trigger=auto_trigger_on_startup)
        try:
            yield
        finally:
            await orchestrator.shutdown()

    app = FastAPI(
        title="Oshi Lo-Fi Radio API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.storage = store
    app.state.orchestrator = orchestrator

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Media static mounts
    app.mount("/media/presets", StaticFiles(directory=str(store.presets_dir)), name="presets")
    app.mount("/media/buffer", StaticFiles(directory=str(store.buffer_dir)), name="buffer")
    app.mount("/media/favorites", StaticFiles(directory=str(store.favorites_dir)), name="favorites")
    app.mount("/media/character", StaticFiles(directory=str(store.character_dir)), name="character")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/state", response_model=AppStateResponse)
    async def get_state() -> AppStateResponse:
        return orchestrator.get_state()

    @app.get("/api/prompt-labels")
    async def get_prompt_labels() -> dict[str, dict[str, str]]:
        return {
            part.key: {"ja": part.label, "en": part.label_en}
            for parts in PARTS.values()
            for part in parts
        }

    @app.post("/api/player/advance")
    async def advance_player(req: AdvanceRequest) -> dict[str, Any]:
        return await orchestrator.advance_scene(prefer_break=req.prefer_break, expected_scene_id=req.scene_id)

    @app.post("/api/player/select/{scene_id}")
    async def select_scene(scene_id: str) -> dict[str, Any]:
        scene = await orchestrator.select_scene_now(scene_id)
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found")
        return {"current_scene": scene}

    @app.post("/api/player/mode", response_model=AppStateResponse)
    async def set_mode(req: PlaybackModeRequest) -> AppStateResponse:
        return await orchestrator.set_playback_mode(req.mode)

    @app.post("/api/generation/trigger")
    async def trigger_generation(req: GenerateRequest) -> dict[str, Any]:
        started = orchestrator.schedule_next_generation(
            prefer_break=req.prefer_break,
            time_slot=req.time_slot,
            force=req.force,
        )
        return {"started": started, "generation": orchestrator.generation}

    @app.post("/api/app/shutdown")
    async def shutdown_app() -> dict[str, Any]:
        """Quit from the browser: stop generation, then exit this server.

        Started via start_oshi_lofi.bat, the launcher notices the exit and also stops the ComfyUI it started.
        """
        await orchestrator.cancel_generation()
        launched_comfy = os.environ.get("OSHI_LAUNCHER_STARTED_COMFY") == "1"
        if not launched_comfy:
            settings = store.load_user_state().settings
            await asyncio.to_thread(orchestrator._free_comfyui_vram, settings.comfyui_url)
        asyncio.get_running_loop().call_later(0.5, os._exit, 0)
        return {"shutting_down": True, "comfyui_stopped": launched_comfy}

    @app.post("/api/generation/cancel")
    async def cancel_generation() -> dict[str, Any]:
        await orchestrator.cancel_generation()
        return {"generation": orchestrator.generation}

    # --- Favorites ---
    @app.get("/api/favorites")
    async def list_favorites() -> dict[str, Any]:
        return {"favorites": store.list_scenes("favorite")}

    @app.post("/api/favorites/{scene_id}")
    async def save_favorite(scene_id: str) -> dict[str, Any]:
        saved = store.copy_to_favorites(scene_id)
        if saved is None:
            raise HTTPException(status_code=404, detail="Scene not found")
        if orchestrator.current_scene and orchestrator.current_scene.scene_id == scene_id:
            orchestrator.current_scene = orchestrator.current_scene.model_copy(
                update={"is_favorite": True}
            )
        if orchestrator.next_scene and orchestrator.next_scene.scene_id == scene_id:
            orchestrator.next_scene = orchestrator.next_scene.model_copy(
                update={"is_favorite": True}
            )
        await orchestrator.broadcast_state("favorite_saved")
        return {"favorite": saved}

    @app.delete("/api/favorites/{scene_id}")
    async def delete_favorite(scene_id: str) -> dict[str, Any]:
        removed = store.remove_favorite(scene_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Favorite not found")
        if orchestrator.current_scene and orchestrator.current_scene.scene_id == scene_id:
            orchestrator.current_scene = orchestrator.current_scene.model_copy(
                update={"is_favorite": False}
            )
        await orchestrator.broadcast_state("favorite_deleted")
        return {"deleted": True, "scene_id": scene_id}

    # --- Work Time ---
    @app.post("/api/work/heartbeat")
    async def work_heartbeat(req: WorkHeartbeatRequest) -> dict[str, Any]:
        state = store.add_work_seconds(req.elapsed_seconds)
        await orchestrator.broadcast_state("work_progress")
        return {"user_state": state}

    # --- Pomodoro ---
    @app.post("/api/pomodoro/state")
    async def update_pomodoro(req: PomodoroUpdateRequest) -> dict[str, Any]:
        prev_phase = orchestrator.pomodoro.phase
        orchestrator.pomodoro.phase = req.phase
        orchestrator.pomodoro.is_running = req.is_running
        if req.work_minutes is not None:
            orchestrator.pomodoro.work_minutes = req.work_minutes
        if req.break_minutes is not None:
            orchestrator.pomodoro.break_minutes = req.break_minutes
        if req.remaining_seconds is not None:
            orchestrator.pomodoro.remaining_seconds = req.remaining_seconds

        # Prioritize a relaxing break motion scene when entering break phase
        if req.phase == "break" and prev_phase != "break":
            if not (orchestrator.next_scene and orchestrator.next_scene.is_break_scene):
                orchestrator.schedule_next_generation(prefer_break=True)

        await orchestrator.broadcast_state("pomodoro_updated")
        return {"pomodoro": orchestrator.pomodoro}

    # --- Character Reference Image ---
    @app.post("/api/character/upload")
    async def upload_character(file: UploadFile = File(...)) -> dict[str, Any]:
        filename = Path(file.filename or "character.png").name
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED_IMAGE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Unsupported image format (png/jpg/webp only)")
        dst = store.character_dir / filename
        content = await file.read()
        dst.write_bytes(content)

        state = store.load_user_state()
        state.settings.selected_character = filename
        store.save_user_state(state)
        await orchestrator.broadcast_state("character_uploaded")
        return {"filename": filename, "characters": store.list_characters()}

    # --- Settings ---
    @app.patch("/api/settings")
    async def patch_settings(patch: SettingsPatch) -> dict[str, Any]:
        state = store.load_user_state()
        data = patch.model_dump(exclude_none=True)
        current = state.settings.model_dump()
        current.update(data)
        state.settings = state.settings.model_validate(current)
        store.save_user_state(state)
        if (
            state.settings.auto_generate_next
            and state.playback_mode == "infinite"
            and orchestrator.next_scene is None
            and not orchestrator.generation.is_running
        ):
            orchestrator.schedule_next_generation()
        await orchestrator.broadcast_state("settings_updated")
        return {"settings": state.settings}

    # --- WebSocket ---
    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await orchestrator.register_ws(ws)
        try:
            while True:
                # Keepalive / optional client ping
                await ws.receive_text()
        except WebSocketDisconnect:
            orchestrator.unregister_ws(ws)
        except Exception:
            orchestrator.unregister_ws(ws)

    # --- Serve built frontend if available ---
    if FRONTEND_DIST_DIR.exists() and (FRONTEND_DIST_DIR / "index.html").exists():
        assets_sub = FRONTEND_DIST_DIR / "assets"
        if assets_sub.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_sub)), name="frontend-assets")

        @app.get("/")
        async def serve_index() -> FileResponse:
            # index.html names the hashed JS/CSS of the current build: a cached copy from an older build points
            # at files that no longer exist (blank page), so the browser must revalidate it every time
            return FileResponse(FRONTEND_DIST_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
