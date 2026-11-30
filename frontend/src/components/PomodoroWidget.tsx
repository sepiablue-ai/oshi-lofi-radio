import { useEffect, useState } from "react";
import { Coffee, Pause, Play, RotateCcw, Timer } from "lucide-react";
import { api } from "../api";
import type { ShowToast, Translate } from "../i18n";
import type { PomodoroPhase } from "../types";

interface PomodoroWidgetProps {
  hasScene: boolean;
  onPhaseChange?: (phase: PomodoroPhase) => void;
  onUnlockToast?: ShowToast;
  t: Translate;
}

const BREAK_SECONDS = 5 * 60;
const WORK_PRESETS = [10, 25, 50];

export function PomodoroWidget({ hasScene, onPhaseChange, onUnlockToast, t }: PomodoroWidgetProps) {
  const [workMinutes, setWorkMinutes] = useState(25);
  const [phase, setPhase] = useState<PomodoroPhase>("work");
  const [remaining, setRemaining] = useState(25 * 60);
  const [running, setRunning] = useState(false);

  // Tick timer + send work heartbeat every 30s while in work phase (only when a generated scene is ready)
  useEffect(() => {
    if (!running || !hasScene) return;
    let heartbeatCounter = 0;

    const timer = window.setInterval(() => {
      setRemaining((prev) => {
        if (prev <= 1) {
          const nextPhase: PomodoroPhase = phase === "work" ? "break" : "work";
          const nextSeconds = nextPhase === "work" ? workMinutes * 60 : BREAK_SECONDS;
          setPhase(nextPhase);
          onPhaseChange?.(nextPhase);
          void api.updatePomodoro({
            phase: nextPhase,
            is_running: true,
            remaining_seconds: nextSeconds,
          });
          onUnlockToast?.(nextPhase === "break" ? "breakStarted" : "workStarted");
          return nextSeconds;
        }
        return prev - 1;
      });

      if (phase === "work") {
        heartbeatCounter += 1;
        if (heartbeatCounter >= 30) {
          heartbeatCounter = 0;
          void api.sendWorkHeartbeat(30);
        }
      }
    }, 1000);

    return () => window.clearInterval(timer);
  }, [running, hasScene, phase, workMinutes, onPhaseChange, onUnlockToast]);

  const toggleRun = () => {
    if (!hasScene) return;
    const next = !running;
    setRunning(next);
    void api.updatePomodoro({
      phase,
      is_running: next,
      remaining_seconds: remaining,
    });
  };

  const reset = () => {
    setRunning(false);
    const nextSeconds = phase === "work" ? workMinutes * 60 : BREAK_SECONDS;
    setRemaining(nextSeconds);
    void api.updatePomodoro({
      phase: "idle",
      is_running: false,
      remaining_seconds: nextSeconds,
    });
  };

  const switchPhase = (target: "work" | "break") => {
    setPhase(target);
    const nextSeconds = target === "work" ? workMinutes * 60 : BREAK_SECONDS;
    setRemaining(nextSeconds);
    onPhaseChange?.(target);
    void api.updatePomodoro({
      phase: target,
      is_running: running,
      remaining_seconds: nextSeconds,
    });
  };

  const handleWorkMinutesChange = (mins: number) => {
    setWorkMinutes(mins);
    if (phase === "work" && !running) {
      setRemaining(mins * 60);
    }
  };

  const mins = String(Math.floor(remaining / 60)).padStart(2, "0");
  const secs = String(remaining % 60).padStart(2, "0");

  return (
    <div className={`pomodoro-pill ${phase === "break" ? "is-break" : ""}`}>
      <div className="pomodoro-mode-tabs">
        <button
          type="button"
          className={`mini-tab ${phase === "work" ? "active" : ""}`}
          onClick={() => switchPhase("work")}
          title={t("workMode", { count: workMinutes })}
        >
          <Timer size={13} /> {t("work")}
        </button>
        <button
          type="button"
          className={`mini-tab ${phase === "break" ? "active" : ""}`}
          onClick={() => switchPhase("break")}
          title={t("restMode")}
        >
          <Coffee size={13} /> {t("rest")}
        </button>
      </div>
      <select
        className="pomodoro-select"
        aria-label={t("timerDuration")}
        value={workMinutes}
        disabled={running}
        onChange={(e) => handleWorkMinutesChange(Number(e.target.value))}
      >
        {WORK_PRESETS.map((m) => (
          <option key={m} value={m}>
            {t("minutes", { count: m })}
          </option>
        ))}
      </select>
      <span className="pomodoro-clock">
        {mins}:{secs}
      </span>
      <button
        type="button"
        className="icon-btn sm"
        disabled={!hasScene}
        onClick={toggleRun}
        title={t(!hasScene ? "timerWait" : running ? "pause" : "timerStart")}
      >
        {running ? <Pause size={14} /> : <Play size={14} />}
      </button>
      <button type="button" className="icon-btn sm" onClick={reset} title={t("timerReset")}>
        <RotateCcw size={14} />
      </button>
    </div>
  );
}
