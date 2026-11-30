# Measured generation time per part, and notes (2026-11-29)

[日本語](generation_profile.md) | English

Environment: RTX 4070 12GB (GPU 0 only), local ComfyUI on Windows (`--disable-pinned-memory`).
One part of an evening scene was run with the same workers (`backend.workers.gen_*`) and the same arguments as the app.

## Time per stage (models already loaded)

| Stage | One run | Node breakdown |
|---|---|---|
| Keyframe (P-H3-Image INT8, generated at 1824×1248 → 1216×832) | 27 s (40 s first run) | `SamplerCustomAdvanced` 8 steps 24 s, `VAEDecode` 1.5 s, `PH3ImageConditioning` 4 s on the first run only |
| 3-second video (pi-H3 2-step, 1216×832, 73f) | 65 s | `MiniMaxH3ImageToVideo` (32B TE + VAE encode) 15.6 s, `SamplerCustomAdvanced` 35.5 s (step 1: 20 s / step 2: 7.5 s), `VAEDecode` 10 s, `SaveVideo` 2 s |
| BGM (YuE2 INT8, 180 s requested → about 163 s) | 50 s | `YuE2GenerateMusic` 27.7 s, `KSampler` 32 steps 18.4 s, `VAEDecodeAudio` 1.1 s |

One part (3 keyframes + 3 videos + BGM) ≈ 326 s, far longer than a song (about 163 s).

## What did not help

- Putting the three cuts in one graph and encoding all three texts before sampling them back to back (execution order steered with the standard `PreviewAny`): 192 s (three separate runs: about 195 s).
  The video model takes about 20 GB when loaded and cannot stay resident in 12 GB of VRAM; it is streamed every time, so the ~13 s of step 1 cannot be avoided.
- YuE2 audio sampler / steps (dpm_2 32, dpm_2 64, euler 64) and the BF16 version: no difference in the noise metric.
  The "buzzing" came from the Remote Desktop audio transfer; the BGM files themselves are clean.

- A merged model (base + pi-H3 2-step adapter merged locally): 63.3 s per video (current: 64.4 s). Not adopted: it is not distributed, so others cannot get it.
- Two 5-second (124f) videos instead of three 3-second ones: 95.7 s each, 191 s in total (3 s × 3: 193 s). Time grows with the frame count, so the total does not change.

- pi-H3 2-step DWD (decoderless): same settings as the official `pi-H3-DWD.json` (SigmaShift 12/3, the sol-attn values, pi-Flow 2/0/0.93/0.6, euler).
  In nearly still scenes, semi-transparent spots appear with a 17-frame period (the DWD pixel head outputs pixels independently for each block of 5 latents = 17 frames).
  They appear on the same frames with only the first frame given (I2VA), so the first = last loop setting is not the cause. Removing sol-attn reduces them but they remain.

  | One video (3 s, warm) | Time | Spots in still areas (max %) |
  |---|---|---|
  | VAE 2-step + sol-attn (current) | 64.4 s | almost 0 |
  | DWD 2-step + sol-attn | 58.0 s | 0.25 |
  | DWD 2-step dense (no sol-attn) | 84.0 s | 0.10 |

  The official ComfyUI-piFlow 1.4.1 (a90d3e9) changed `extra_tokens` from 256 to 0 to fix seams (1.4.0 was used here).
  Counting flat pixels that shift by more than 6 in luminance on all four 17-frame boundaries, setting it to 0 did not remove them (they vary a lot with the seed):

  | seed | extra_tokens=256 | extra_tokens=0 | dense (no sol-attn) |
  |---|---:|---:|---:|
  | 424242 | 170 | 0 / 117 (two runs differing only by a trailing space in the prompt) | 1 |
  | 111 | 1 | 1 | – |
  | 222 | 1 | 5 | – |
  | 333 | 58 | 217 | – |
  | 123456789 (earlier E/G) | 659 | – | 1 |

  At 73 frames the VAE decode takes only 10 s, so DWD saves about 6 s per video. Not worth the spots.

## Adopted

- Generating the keyframe directly at 1216×832 (the reference also becomes about 1 MP): 25.8 s → 14.6 s. The look is acceptable (the user's decision).

## Pinned memory (second run = warm)

| | `--disable-pinned-memory` (current) | pinned enabled |
|---|---|---|
| Keyframe | 16.6 s | 12.2 s |
| 3-second video | 64.9 s | 60.4 s |
| BGM | 48.5 s | 51.5 s |
| ComfyUI peak RAM | 6.7 GiB | 25.6 GiB |
| System free RAM (min / of 47.8 GiB) | 26.4 GiB | 8.0 GiB |

About 27 s faster per part, at the cost of about 19 GiB more RAM.

## Constraints (the user's decisions)

- Do not assume multiple GPUs, since this is meant for distribution.
- Do not reduce the three cuts per part or the 30-second switching.
- Videos generated below 832×1216 get broken eyes (rule of thumb). The resolution is not lowered.

## 124 frames and BGM first (2026-12-01)

With 73-frame (3 s) loops, 20-50% of the videos had green leaves or specks of light drifting through the room. Changing the prompt, Sol-Attn, extra_tokens, DWD or the input image did not remove them; with the same keyframe, prompt and seed, `length` 124 (the lower end of H3's trained range) removed them in both videos (the loop seam stays clean).
Even at 124 frames, `extra_tokens` 0 drew green leaves on the floor in 1 of 3 seeds (seed 1434132940); the same seed with 256 had none and the other two seeds had none with either setting, so `extra_tokens` stays at 256 (2026-12-01).
A 124f video takes about 96 s (73f: about 66 s), and keyframe + video + BGM in a row does not fit in a short song. So a song that adds one cut makes the BGM first and publishes the next song, then makes the keyframe and video and puts the cut into the pool.

On the real app (night, clean test install): the next song was published 62 s / 99 s after the song started and the songs changed at 176 s / 172 s, both on time. The new cut went in about 20 s after the song changed. A new room (three cuts) still takes about 3 min 51 s to publish, as before, and a short song before it is filled in from saved scenes.

## Rolling cuts (implemented 2026-11-29)

While the time of day and the character stay the same, the room settings are kept and only one of the three cuts is newly made per song (D,B,C → D,E,C → D,E,F).
When all three slots have been replaced, or the time of day or the character changes, all three cuts are made again.

Later changes (2026-11-30): a room now keeps only the season and the weather; location, decor, props and framing are drawn per cut.
A new room starts playing as soon as its first video and its BGM are done, and the other two cuts are swapped in as they finish.
A new cut replaces the oldest cut on screen right away, even mid-song.
The measurements below were taken before these changes.

On the real machine (evening, storage in `tmp`, three songs in a row):

| Song | Generated | Generation time | Length of that song |
|---|---|---:|---:|
| 1 | 3 cuts + BGM | 309.7 s | 144.4 s |
| 2 | 1 cut + BGM | 148.0 s | 165.0 s |
| 3 | 1 cut + BGM | 149.4 s | 166.1 s |

Song 2 is made while song 1 (144.4 s) plays, so it is 3.6 s short. Song 3 has 15.6 s to spare during song 2 (165.0 s).
YuE2 song length varies between 144 and 166 s, so after a short song the next one can be late.

### BGM length 180 → 200 s (still 32 steps)

Check: length of the previous song − generation time of the next ≥ 3 s (for the crossfade).

| Song | Generated | Generation time | Length of that song | Previous song length − generation time |
|---|---|---:|---:|---:|
| 1 | 3 cuts + BGM | 332.6 s | 176.0 s | (first) |
| 2 | 1 cut + BGM | 148.2 s | 164.9 s | 27.8 s |
| 3 | 1 cut + BGM | 146.4 s | 162.0 s | 18.5 s |
| 4 | 1 cut + BGM | 148.0 s | 162.1 s | 14.0 s |

Generation time is the same as with 180 s. Songs are 162–176 s (144–166 s with 180 s). The check passed all three times (n=3).
