from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.models import SceneFiles, SceneMeta
from backend.orchestrator import SceneOrchestrator
from backend.prompt_builder import (
    ACTIONS_BY_ID,
    build_scene_prompts,
    resolve_time_slot,
    select_action,
)
from backend.storage import StorageManager


def _make_storage(tmp_path: Path) -> StorageManager:
    return StorageManager(
        presets_dir=tmp_path / "assets" / "presets",
        buffer_dir=tmp_path / "data" / "buffer",
        favorites_dir=tmp_path / "data" / "favorites",
        character_dir=tmp_path / "assets" / "character",
        user_state_path=tmp_path / "data" / "user_state.json",
    )


def test_time_slot_and_prompt_builder() -> None:
    assert resolve_time_slot(datetime(2026, 11, 29, 7, 0)) == "morning"
    assert resolve_time_slot(datetime(2026, 11, 29, 13, 0)) == "daytime"
    assert resolve_time_slot(datetime(2026, 11, 29, 18, 30)) == "evening"
    assert resolve_time_slot(datetime(2026, 11, 29, 23, 15)) == "night"
    assert resolve_time_slot(datetime(2026, 11, 29, 2, 0)) == "night"
    assert resolve_time_slot(datetime(2026, 11, 29, 13, 0), override="evening") == "evening"

    break_action = select_action(prefer_break=True)
    assert break_action.is_break is True

    from backend.prompt_parts import PARTS

    cake = next(p for p in PARTS["props"] if p.id == "strawberry_shortcake")
    prompts = build_scene_prompts(
        time_slot="night",
        action=ACTIONS_BY_ID["writing_notebook"],
        character_name="my_oshi",
        parts={"prop1": cake},
    )
    assert "my_oshi" not in prompts.image  # the reference file name is never put into the prompt
    assert "strawberry shortcake" in prompts.image
    assert "first frame matches last frame" in prompts.video
    assert "lofi" in prompts.audio.lower()


def test_storage_favorites_and_incomplete_cleanup(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)

    state = storage.add_work_seconds(15 * 60)
    assert state.total_work_seconds == 15 * 60

    # Create 5 finished dummy buffer scenes
    for idx in range(5):
        sid = f"20261129_21000{idx}_night_study"
        sdir = storage.buffer_dir / sid
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "keyframe.png").write_bytes(b"png")
        (sdir / "loop_01.mp4").write_bytes(b"mp4")
        (sdir / "bgm.flac").write_bytes(b"flac")
        meta = SceneMeta(
            scene_id=sid,
            created_at=f"2026-11-29T21:00:0{idx}+09:00",
            time_slot="night",
            action="writing_notebook",
            unlocked_items=["warm_desk_lamp"],
            prompts=build_scene_prompts(
                time_slot="night",
                action=ACTIONS_BY_ID["writing_notebook"],
            ),
            files=SceneFiles(),
            audio_duration_sec=30.0,
            source="buffer",
        )
        storage.save_scene_meta(sdir, meta)

    fav = storage.copy_to_favorites("20261129_210000_night_study")
    assert fav is not None
    assert fav.is_favorite is True

    # Generations stopped midway (no scene_meta.json) are removed; finished scenes are all kept (no count limit)
    for name, files in (("20261130_000000_stopped_empty", []), ("20261130_000100_stopped_no_bgm", ["loop_01.mp4"])):
        d = storage.buffer_dir / name
        d.mkdir(parents=True)
        for f in files:
            (d / f).write_bytes(b"x")
    removed = storage.remove_incomplete_scenes()
    assert sorted(removed) == ["20261130_000000_stopped_empty", "20261130_000100_stopped_no_bgm"]
    assert len(storage.list_scenes("buffer")) == 5
    assert len(storage.list_scenes("favorite")) == 1


def test_serial_subprocess_pipeline_cpu_mock(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.execution_mode = "mock"
    state.settings.video_loop_variants = 1
    state.settings.video_duration_sec = 2.0
    state.settings.mock_audio_duration_sec = 8.0
    state.settings.auto_generate_next = False
    storage.save_user_state(state)

    orchestrator = SceneOrchestrator(storage)

    async def _run() -> None:
        await orchestrator.startup(auto_trigger=False)
        # No mock preset on clean start: stays None until first real scene completes
        assert orchestrator.current_scene is None

        await orchestrator._run_pipeline(prefer_break=True, forced_time_slot="evening")
        # First completed scene promotes directly to current_scene
        assert orchestrator.current_scene is not None
        assert orchestrator.current_scene.time_slot == "evening"
        assert orchestrator.current_scene.is_break_scene is True

        first_id = orchestrator.current_scene.scene_id
        scene_dir = storage.buffer_dir / first_id
        assert (scene_dir / "keyframe.png").exists()
        assert (scene_dir / "loop_01.mp4").exists()
        assert (scene_dir / "bgm.flac").exists()
        assert (scene_dir / "scene_meta.json").exists()

        # Second generated scene lands in next_scene and advances cleanly
        await orchestrator._run_pipeline(prefer_break=False, forced_time_slot="night")
        assert orchestrator.next_scene is not None
        second_id = orchestrator.next_scene.scene_id

        res = await orchestrator.advance_scene()
        assert res["fallback_used"] is False
        assert orchestrator.current_scene.scene_id == second_id

    asyncio.run(_run())


def test_rolling_cuts_replace_one_cut_per_scene(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.execution_mode = "mock"
    state.settings.video_loop_variants = 3
    state.settings.video_duration_sec = 2.0
    state.settings.mock_audio_duration_sec = 8.0
    state.settings.auto_generate_next = False
    storage.save_user_state(state)
    orchestrator = SceneOrchestrator(storage)

    def files(scene) -> list[bytes]:
        d = storage.buffer_dir / scene.scene_id
        return [(d / v).read_bytes() for v in scene.files.videos]

    def room(scene) -> dict[str, str]:
        # the world shared by a room's cuts (season, weather); the music parts change with every song
        return {k: v for k, v in scene.scene_parts.items() if not k.startswith("music_")}

    async def _run() -> None:
        await orchestrator.startup(auto_trigger=False)
        await orchestrator._run_pipeline(forced_time_slot="evening")
        first = orchestrator.current_scene
        assert first.roll_count == 0 and len(first.files.videos) == 3

        prev = first
        for expected_slot in (0, 1, 2):
            await orchestrator._run_pipeline(forced_time_slot="evening")
            scene = orchestrator.next_scene
            assert scene.roll_count == prev.roll_count + 1
            assert room(scene) == room(first)
            # each cut has its own place and framing, different from the other cuts on screen
            assert len({c["location"] for c in scene.cut_parts}) == 3
            assert len({c["framing"] for c in scene.cut_parts}) == 3
            assert any(k.startswith("music_") for k in scene.scene_parts)  # ... and music for every song
            assert len(scene.files.videos) == 3
            for i in range(3):
                same = scene.cut_parts[i] == prev.cut_parts[i] and files(scene)[i] == files(prev)[i]
                assert same is (i != expected_slot), (expected_slot, i)
            d = storage.buffer_dir / scene.scene_id
            assert all((d / n).exists() for n in ("keyframe.png", "keyframe_02.png", "keyframe_03.png", "bgm.flac"))
            # The new cut replaced the oldest cut on screen right away (not only after this song)
            on_screen = orchestrator.current_scene
            assert on_screen.scene_id == prev.scene_id
            assert on_screen.video_urls[expected_slot].startswith(
                f"/media/buffer/{scene.scene_id}/{scene.files.videos[expected_slot]}?v="
            )
            pool = list(on_screen.video_urls)
            await orchestrator.advance_scene(expected_scene_id=prev.scene_id)
            # the new song keeps the pool of newest cuts
            assert orchestrator.current_scene.scene_id == scene.scene_id
            assert orchestrator.current_scene.video_urls == pool
            prev = scene

        # Once every cut of the room was replaced, the room changes: all three cuts are generated again
        await orchestrator._run_pipeline(forced_time_slot="evening")
        scene = orchestrator.next_scene
        assert scene.roll_count == 0 and room(scene) != room(first)
        # Each of the new room's three cuts went on screen as it was made (the whole pool is the new room now);
        # on disk the placeholders were replaced by three different videos
        d = storage.buffer_dir / scene.scene_id
        assert all(url.startswith(f"/media/buffer/{scene.scene_id}/") for url in orchestrator.current_scene.video_urls)
        assert len({(d / v).read_bytes() for v in scene.files.videos}) == 3
        await orchestrator.advance_scene()

        # A new time slot also changes the room
        await orchestrator._run_pipeline(forced_time_slot="night")
        scene = orchestrator.next_scene
        assert scene.roll_count == 0 and scene.time_slot == "night"
        await orchestrator.advance_scene()

        # A second tab reporting the end of a song that already ended does not skip another song
        playing = orchestrator.current_scene.scene_id
        res = await orchestrator.advance_scene(expected_scene_id="an_older_scene")
        assert res["fallback_reason"] == "already_advanced" and orchestrator.current_scene.scene_id == playing

        # When the next scene is not ready, a random saved scene plays instead of repeating the song
        res = await orchestrator.advance_scene()
        assert res["fallback_reason"] == "switched_to_library_scene"
        assert orchestrator.current_scene.scene_id != playing

    asyncio.run(_run())


def test_rolling_publishes_bgm_before_the_new_cut(tmp_path: Path) -> None:
    """A rolling scene is playable once its BGM is done; a failed new cut leaves the old cut, recorded as such."""
    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.execution_mode = "mock"
    state.settings.video_loop_variants = 3
    state.settings.video_duration_sec = 2.0
    state.settings.mock_audio_duration_sec = 8.0
    state.settings.auto_generate_next = False
    storage.save_user_state(state)
    orchestrator = SceneOrchestrator(storage)

    async def _run() -> None:
        await orchestrator.startup(auto_trigger=False)
        await orchestrator._run_pipeline(forced_time_slot="evening")
        base = orchestrator.current_scene
        base_dir = storage.buffer_dir / base.scene_id

        seen: dict[str, bool] = {}
        real_gen_video = orchestrator._gen_video

        async def failing_video(*args, **kwargs):
            # the next song is already there when the new cut's video starts
            seen["next_scene_ready"] = orchestrator.next_scene is not None
            raise RuntimeError("video failed")

        orchestrator._gen_video = failing_video
        await orchestrator._run_pipeline(forced_time_slot="evening")
        assert seen == {"next_scene_ready": True}
        scene = orchestrator.next_scene
        d = storage.buffer_dir / scene.scene_id
        assert scene.roll_count == 1 and (d / "bgm.flac").exists()
        assert scene.cut_parts == base.cut_parts
        assert [(d / v).read_bytes() for v in scene.files.videos] == [
            (base_dir / v).read_bytes() for v in base.files.videos
        ]
        assert not list(d.glob("new_*"))

        # next song: the new cut is made after the BGM and replaces the old one in its slot only
        orchestrator._gen_video = real_gen_video
        await orchestrator.advance_scene()
        await orchestrator._run_pipeline(forced_time_slot="evening")
        rolled = orchestrator.next_scene
        rd = storage.buffer_dir / rolled.scene_id
        slot = scene.roll_count % 3
        for i in range(3):
            same = rolled.cut_parts[i] == scene.cut_parts[i] and (rd / rolled.files.videos[i]).read_bytes() == (
                d / scene.files.videos[i]
            ).read_bytes()
            assert same is (i != slot), i
        # the base scene's files were replaced, not written through the hard links
        assert [(d / v).read_bytes() for v in scene.files.videos] == [
            (base_dir / v).read_bytes() for v in base.files.videos
        ]
        assert not list(rd.glob("new_*"))

    asyncio.run(_run())


def test_stopped_generation_placeholders_are_regenerated(tmp_path: Path) -> None:
    """A new room shut down before its 2nd/3rd videos keeps copies of the 1st; the next start makes them."""
    from backend.orchestrator import _cut_video_prompt, _placeholder_slots

    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.execution_mode = "mock"
    state.settings.video_loop_variants = 3
    state.settings.video_duration_sec = 2.0
    state.settings.mock_audio_duration_sec = 8.0
    state.settings.auto_generate_next = False
    storage.save_user_state(state)

    async def _run() -> None:
        first = SceneOrchestrator(storage)
        await first.startup(auto_trigger=False)
        await first._run_pipeline(forced_time_slot="evening")
        scene = first.current_scene
        d = storage.buffer_dir / scene.scene_id
        assert _placeholder_slots(d, scene.files.videos) == []
        # the stored prompt of cut 1 is what the rebuilt prompt gives, so cuts 2 and 3 are rebuilt the same way
        assert _cut_video_prompt(scene, 0) == scene.prompts.video
        # what a shutdown during Stage 5 leaves behind
        for v in scene.files.videos[1:]:
            (d / v).write_bytes((d / scene.files.videos[0]).read_bytes())
        assert _placeholder_slots(d, scene.files.videos) == [1, 2]

        second = SceneOrchestrator(storage)  # app restarted
        await second.startup(auto_trigger=False)
        assert second.current_scene.scene_id == scene.scene_id
        await second._repair_placeholder_cuts(storage.load_user_state().settings)
        assert _placeholder_slots(d, scene.files.videos) == []
        assert len({(d / v).read_bytes() for v in scene.files.videos}) == 3
        assert not list(d.glob("*.repair*"))
        # the repaired cuts on screen are reloaded by the browser
        urls = second.current_scene.video_urls
        assert "?v=" not in urls[0] and all("?v=" in u for u in urls[1:])

    asyncio.run(_run())


def test_fastapi_endpoints(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.auto_generate_next = False
    state.settings.video_loop_variants = 1
    state.settings.video_duration_sec = 2.0
    state.settings.mock_audio_duration_sec = 8.0
    storage.save_user_state(state)

    app = create_app(storage=storage, auto_trigger_on_startup=False)
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}

        st = client.get("/api/state").json()
        assert st["current_scene"] is None

        # Generate one real scene via orchestrator so favorite/mode APIs can be exercised
        asyncio.run(app.state.orchestrator._run_pipeline(forced_time_slot="night"))
        st2 = client.get("/api/state").json()
        assert st2["current_scene"] is not None
        scene_id = st2["current_scene"]["scene_id"]

        # Save favorite & switch to favorites_only mode
        fav_res = client.post(f"/api/favorites/{scene_id}")
        assert fav_res.status_code == 200
        assert fav_res.json()["favorite"]["is_favorite"] is True

        mode_res = client.post("/api/player/mode", json={"mode": "favorites_only"})
        assert mode_res.status_code == 200
        assert mode_res.json()["playback_mode"] == "favorites_only"

        # Library mode replays saved scenes without generating
        lib = client.post("/api/player/mode", json={"mode": "library"})
        assert lib.status_code == 200 and lib.json()["playback_mode"] == "library"
        assert app.state.orchestrator.schedule_next_generation() is False

        # Without a browser tab connected, generation does not start even in the generating mode
        client.post("/api/player/mode", json={"mode": "infinite"})
        assert app.state.orchestrator.schedule_next_generation() is False
        client.post("/api/player/mode", json={"mode": "library"})

        # Work heartbeat records work time
        hb = client.post("/api/work/heartbeat", json={"elapsed_seconds": 300})
        assert hb.status_code == 200
        assert hb.json()["user_state"]["total_work_seconds"] == 300

        # Pomodoro state update
        pomo = client.post("/api/pomodoro/state", json={"phase": "work", "is_running": True})
        assert pomo.status_code == 200
        assert pomo.json()["pomodoro"]["phase"] == "work"


def test_localized_prompt_labels_and_generation_messages(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    state = storage.load_user_state()
    state.settings.auto_generate_next = False
    storage.save_user_state(state)
    app = create_app(storage=storage, auto_trigger_on_startup=False)

    with TestClient(app) as client:
        labels = client.get("/api/prompt-labels").json()
        assert labels["pose:writing_notebook"]["en"] == "Writing in a notebook"
        assert labels["pose:writing_notebook"]["ja"] == ACTIONS_BY_ID["writing_notebook"].label
        assert all(part["ja"] and part["en"] for part in labels.values())

        generation = app.state.orchestrator.generation
        generation.set_message("image", index=1, count=3, action="writing_notebook")
        with client.websocket_connect("/ws") as socket:
            progress = socket.receive_json()["generation"]
            assert progress["message_key"] == "image"
            assert progress["message_params"] == {"index": 1, "count": 3, "action": "writing_notebook"}

        stopped = client.post("/api/generation/cancel").json()["generation"]
        assert stopped["message_key"] == "cancelled"
        assert stopped["message_params"] == {}


def test_prompt_parts_combinations() -> None:
    import random

    from backend.prompt_parts import (
        ALL_AXES,
        PARTS,
        count_combinations,
        draw_cut_parts,
        draw_scene_parts,
        parse_axis_markdown,
    )

    # Every axis file is present and parses
    for axis in ALL_AXES:
        assert PARTS[axis], axis
    assert count_combinations() > 1_000_000

    # Parser reads ids, lists and flags
    parsed = parse_axis_markdown(
        "pose",
        "## a_b\n- label: A\n- weight: 2.5\n- tags: x, y\n- requires: item:z\n- break: true\n- image: img\n",
    )
    assert parsed[0].id == "a_b" and parsed[0].weight == 2.5
    assert parsed[0].tags == {"x", "y"} and parsed[0].requires == {"item:z"} and parsed[0].is_break

    rng = random.Random(0)
    seen_images: set[str] = set()
    for _ in range(300):
        slot = rng.choice(["morning", "daytime", "evening", "night"])
        scene, ctx = draw_scene_parts(slot, rng)
        assert set(scene) == {"season", "weather"}  # the world; the rest is drawn per cut
        cut = draw_cut_parts(ctx, rng)
        props = [p for k, p in cut.items() if k.startswith("prop")]
        assert 1 <= len(props) <= 2 and len({p.id for p in props}) == len(props)
        prop_tags = {t for p in props for t in p.tags}
        # requires / excludes are honoured
        if scene["weather"].id == "gentle_snow":
            assert scene["season"].id == "winter"
        if cut["pose"].id == "hugging_plush":
            assert "item:plush_cat" in prop_tags
        if cut["location"].id == "kotatsu" or any(p.id == "mikan" for p in props):
            assert scene["season"].id == "winter"
        if cut["location"].id == "reading_nook":
            assert cut["decor"].id != "bookshelf"
        # sparkle-type motions were removed (they drew glittering spots in the video)
        assert cut["motion"].id not in {"light_shimmer", "dust_motes"}
        if cut["motion"].id == "steam_rising":
            assert "item:ceramic_mug" in prop_tags
        prompts = build_scene_prompts(
            time_slot=slot, action=ACTIONS_BY_ID[cut["pose"].id], parts={**scene, **cut}
        )
        for p in props:
            assert p.image in prompts.image
        assert scene["season"].image in prompts.image
        assert cut["location"].image in prompts.image
        assert cut["framing"].image in prompts.image
        assert cut["motion"].video in prompts.video
        assert "never" not in prompts.video and "not looking" not in prompts.video
        # nothing floats or falls in the videos (it turned into flying leaves / dark smudges, 2026-11-30)
        floating = ("petal", "leaves", "snowflake", "clouds drifting", "twinkl", "raindrop", "dust", "shimmer")
        assert not any(w in prompts.video for w in floating), prompts.video
        # keyframes never ask for closed eyes (closed-eye first frames break the eyes in the video)
        assert "both eyes open" in prompts.image
        assert "half-closed" not in prompts.image and "eyes closed" not in prompts.image
        seen_images.add(prompts.image)
    assert len(seen_images) > 280

    # Cuts avoid the location / framing of the other cuts on screen while other candidates remain
    _, ctx = draw_scene_parts("daytime", rng)
    for _ in range(50):
        cut = draw_cut_parts(ctx, rng, avoid={"location": ["study_desk", "sofa_side_table"], "framing": ["three_quarter"]})
        assert cut["location"].id not in ("study_desk", "sofa_side_table") and cut["framing"].id != "three_quarter"

    # Break draws only break poses; the plush pose appears only with the plush prop
    _, ctx = draw_scene_parts("night", rng)
    seen_plush = False
    for _ in range(600):
        cut = draw_cut_parts(ctx, rng, prefer_break=True)
        assert cut["pose"].is_break
        if cut["pose"].id == "hugging_plush":
            seen_plush = True
            assert any(p.id == "plush_cat" for k, p in cut.items() if k.startswith("prop"))
    assert seen_plush

    # The cake no longer appears in every scene
    cakes = sum(
        any(p.id == "strawberry_shortcake" for k, p in draw_cut_parts(draw_scene_parts("daytime", rng)[1], rng).items() if k.startswith("prop"))
        for _ in range(300)
    )
    assert cakes < 60


def test_music_parts_vary_per_song() -> None:
    import random

    from backend.prompt_parts import MUSIC_AXES, count_music_combinations, draw_music_parts, pick_bpm
    from backend.workers.gen_audio import _build_instrumental_lofi_abc

    assert count_music_combinations() > 1000
    rng = random.Random(1)
    banned = ("vinyl", "dusty", "tape", "crackle", "hiss", "vocal", "choir", "singing")
    styles: set[str] = set()
    prev: dict[str, str] = {}
    for _ in range(300):
        slot = rng.choice(["morning", "daytime", "evening", "night"])
        music = draw_music_parts(slot, rng, avoid=prev)
        assert set(music) == set(MUSIC_AXES)
        genre = music["music_genre"]
        # consecutive songs never share a genre
        assert genre.id != prev.get("music_genre")
        if genre.id == "late_night_jazz":
            assert slot in ("evening", "night")
        if genre.id == "sunny_morning":
            assert slot == "morning"
        # beatless genres get no drums, the others always get drums
        assert ("beatless" in genre.tags) == (music["music_rhythm"].id == "beatless_pulse")
        bpm = pick_bpm(genre, rng)
        lo, hi = (int(x) for x in genre.bpm.split("-"))
        assert lo <= bpm <= hi
        prompts = build_scene_prompts(
            time_slot=slot, action=ACTIONS_BY_ID["writing_notebook"], parts=music, bpm=bpm
        )
        assert f"{bpm} bpm" in prompts.audio and "instrumental" in prompts.audio
        assert not any(w in prompts.audio.lower() for w in banned), prompts.audio
        styles.add(prompts.audio)
        prev = {k: p.id for k, p in music.items()}
    assert len(styles) > 250

    # Scores differ in key and chords from song to song
    keys = {
        next(line for line in _build_instrumental_lofi_abc("daytime", 60, seed).splitlines() if line.startswith("K:"))
        for seed in range(60)
    }
    assert len(keys) >= 8
