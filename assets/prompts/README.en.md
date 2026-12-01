# Prompt parts

[日本語](README.md) | English

Scene and song prompts are built by drawing one part from each axis file (markdown) in this folder.
Every part you add multiplies the number of combinations.

| File | Axis | Drawn per |
|---|---|---|
| `season.md` | season | song |
| `weather.md` | weather | song |
| `location.md` | location (study desk, bed, kotatsu, ...) | cut |
| `decor.md` | interior decor | cut |
| `props.md` | props | 1–2 per cut |
| `pose.md` | action / pose | cut |
| `framing.md` | framing | cut |
| `motion.md` | small motion in the video | cut |
| `music_genre.md` | music genre, tempo, major/minor | song |
| `music_lead.md` | lead instrument | song |
| `music_backing.md` | backing | song |
| `music_rhythm.md` | rhythm | song |

The time of day (morning, daytime, evening, night) is decided by the app and combined with these.
Location, decor and framing are drawn so that they differ from the other cuts on screen. Poses also avoid those of the other cuts.
Adding or removing parts or changing `weight` only takes editing the markdown (restart the app to apply).

## Format

```markdown
## part_id (letters, digits and _)
- label: name shown in the UI
- weight: how likely it is drawn (default 1)
- image: text added to the image prompt
- video: text added to the video prompt
- audio: text added to the BGM style prompt (music parts)
- bpm: tempo range (e.g. 70-86; music_genre.md only)
- tags: tags this part provides (comma separated)
- requires: tags it needs (it is a candidate only when all are present)
- excludes: tags it cannot be used with
- break: true (pose for break scenes; pose.md only)
- rare: true (rare pose; pose.md only)
```

Besides a part's `tags`, these tags are added automatically:

- `time:morning` / `time:daytime` / `time:evening` / `time:night`
- `<axis>:<part_id>` (e.g. `season:winter`, `weather:light_rain`)

Music parts are drawn again for every song too, avoiding the previous song's parts. The score (key, chord progression, melody rhythm) is also randomized per song.
Putting `mood:major` / `mood:minor` in the `tags` of a `music_genre.md` part decides whether the score is in a major or minor key (otherwise the time of day decides).

If a part in `props.md` has `item:<ID>` in its `tags`, motions and poses can use it in `requires` (e.g. `item:ceramic_mug`).

The drawing order is season → weather → (per cut) location → decor → props → pose → framing → motion (music parts separately: genre → lead → backing → rhythm). `requires` only sees tags decided earlier.

Labels and the comments inside the axis files are written in Japanese, since the UI is in Japanese.

## Notes on the video text

- Do not fix the gaze ("keeps looking at the notebook", "does not look at the camera", ...).
  The image model does not always draw the requested gaze, and a mismatch with the keyframe makes the start and end of the video flicker.
  Write "as in the first frame" instead, e.g. `keeps the same gaze and pose as in the first frame`.
- Avoid negative wording (`no ...`, `never ...`) where possible.
- No large motions. These are loop videos, so use slow, small motions that return to the start.
- No floating things (leaves, petals, clouds, rain, snow, twinkling stars) and no glittering light. They turn into leaves flying around indoors, or dark smudges and sparkling spots in the sky.
- Keep things that read as points of light out of the image prompts too (fairy lights, starry skies, a star projector, city bokeh, droplets on windows or glasses, a glass wind chime). In the video they start glittering (2026-11-30).
- Do not mention wind (breeze etc.) in video prompts (it invites leaves blowing indoors).
- Never write negations (no zoom, without ...) in prompts. The negated word itself takes effect and invites that motion. Describe the wanted state positively.
- The video worker states the camera positively, as the official guide does: "The camera holds a static shot at the same distance from her for the whole shot ...". Do not write camera moves or close-ups in a part's video line.
- Some videos move in on her face midway (2026-12-01): 2 of 14 with "fixed static camera" alone (both `sketching`), 2 of 5 after adding "no zoom, no camera movement, no cut to a close-up" (`sketching` and `holding_mug`). `sketching` was removed and the negations were replaced by the positive sentence above; whether it helps is still being checked.
- The main cause of green leaves and specks of light drifting around indoors was the video length, not the prompt. At 73 frames (3 s) they appeared in 20-50% of the videos whatever wording was removed; with the same keyframe, prompt and seed at 124 frames they were gone. Videos are never shorter than H3's trained minimum of 124 frames (2026-12-01). Even at 124 frames, setting Sol-Attn `extra_tokens` to 0 drew leaves on the floor in 1 of 3 seeds (none with 256 on the same seed), so `extra_tokens` stays at 256. 124 frames with 256 has not been shown to never produce them (2026-12-01).

## After adding a part

Generate 2–3 videos with combinations that include the new part, and check both the images and the videos.
