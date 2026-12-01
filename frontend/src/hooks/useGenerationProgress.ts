import { useEffect, useState } from "react";
import type { GenerationStatus } from "../types";

/**
 * Overall progress (0-1) and seconds left of the running generation, moving every second.
 *
 * The server sends where the current stage starts and ends on the bar and how long it usually takes on this PC.
 * The bar moves by elapsed time and stops just short of the stage end until the stage really ends, so it never
 * sits still during a ~100 s video and never jumps back.
 */
export function useGenerationProgress(generation: GenerationStatus | undefined, receivedAt: number) {
  const running = Boolean(generation?.is_running && generation.stage_expected_sec > 0);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    setNow(Date.now());
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);

  if (!generation) return { progress: 0, remainingSec: null as number | null };
  if (!running) return { progress: generation.progress, remainingSec: null as number | null };
  const elapsed = generation.stage_elapsed_sec + Math.max(0, now - receivedAt) / 1000;
  const ratio = Math.min(elapsed / generation.stage_expected_sec, 0.95);
  const progress = generation.progress + (generation.progress_to - generation.progress) * ratio;
  const remainingSec =
    Math.max(0, generation.stage_expected_sec - elapsed) + generation.remaining_after_stage_sec;
  return { progress, remainingSec };
}
