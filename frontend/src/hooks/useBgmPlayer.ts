import { useCallback, useEffect, useRef, useState } from "react";
import type { ScenePayload } from "../types";

interface UseBgmPlayerOptions {
  scene: ScenePayload | null;
  fadeOutLeadSec: number;
  onTrackEnding: () => Promise<boolean>; // returns true if scene changed, false to repeat current
}

export function useBgmPlayer({ scene, fadeOutLeadSec, onTrackEnding }: UseBgmPlayerOptions) {
  const [isPlaying, setIsPlaying] = useState(false);
  const [volume, setVolume] = useState(0.75);
  const [isMuted, setIsMuted] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackError, setPlaybackError] = useState<string | null>(null);

  // Create Audio element eagerly once so event listeners always attach
  const audioRef = useRef<HTMLAudioElement | null>(null);
  if (audioRef.current === null && typeof window !== "undefined") {
    const el = new Audio();
    el.crossOrigin = "anonymous";
    el.preload = "auto";
    audioRef.current = el;
  }

  const ctxRef = useRef<AudioContext | null>(null);
  const gainRef = useRef<GainNode | null>(null);
  const endingTriggeredRef = useRef(false);
  const endTimerRef = useRef<number | null>(null);
  const isPlayingRef = useRef(isPlaying);
  const volumeRef = useRef(volume);
  const mutedRef = useRef(isMuted);
  const onTrackEndingRef = useRef(onTrackEnding);
  const fadeOutLeadRef = useRef(fadeOutLeadSec);

  isPlayingRef.current = isPlaying;
  volumeRef.current = volume;
  mutedRef.current = isMuted;
  onTrackEndingRef.current = onTrackEnding;
  fadeOutLeadRef.current = fadeOutLeadSec;

  const clearEndTimer = useCallback(() => {
    if (endTimerRef.current !== null) {
      window.clearTimeout(endTimerRef.current);
      endTimerRef.current = null;
    }
  }, []);

  const ensureWebAudio = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!ctxRef.current) {
      try {
        const ctx = new AudioContext();
        const src = ctx.createMediaElementSource(audio);
        const gain = ctx.createGain();
        gain.gain.value = mutedRef.current ? 0 : volumeRef.current;
        src.connect(gain);
        gain.connect(ctx.destination);
        ctxRef.current = ctx;
        gainRef.current = gain;
      } catch {
        // Fallback to native HTMLAudioElement volume if Web Audio fails
        audio.volume = mutedRef.current ? 0 : volumeRef.current;
      }
    }
  }, []);

  const rampGain = useCallback((target: number, seconds: number) => {
    const ctx = ctxRef.current;
    const gain = gainRef.current;
    const audio = audioRef.current;
    if (ctx && gain) {
      const now = ctx.currentTime;
      gain.gain.cancelScheduledValues(now);
      gain.gain.setValueAtTime(gain.gain.value, now);
      gain.gain.linearRampToValueAtTime(Math.max(0.0001, target), now + seconds);
    } else if (audio) {
      audio.volume = Math.max(0, Math.min(1, target));
    }
  }, []);

  const triggerAdvanceOrRepeat = useCallback(async () => {
    const audio = audioRef.current;
    if (!audio) return;
    const changed = await onTrackEndingRef.current();
    if (!changed && audioRef.current && isPlayingRef.current) {
      // Fallback: smoothly fade-in repeat current track while next scene finishes generating
      endingTriggeredRef.current = false;
      audioRef.current.currentTime = 0;
      try {
        await audioRef.current.play();
        rampGain(mutedRef.current ? 0 : volumeRef.current, 1.5);
      } catch (err) {
        setPlaybackError(String(err));
      }
    }
  }, [rampGain]);

  // Attach persistent HTMLAudioElement listeners once
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const handleLoadedMetadata = () => {
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        setDuration(audio.duration);
      }
    };

    const handleTimeUpdate = () => {
      setCurrentTime(audio.currentTime);
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        setDuration(audio.duration);
        const remaining = audio.duration - audio.currentTime;
        const lead = Math.min(fadeOutLeadRef.current, audio.duration * 0.4);
        if (remaining <= lead && !endingTriggeredRef.current && isPlayingRef.current) {
          endingTriggeredRef.current = true;
          rampGain(0.0001, Math.max(0.6, remaining));
          clearEndTimer();
          endTimerRef.current = window.setTimeout(() => {
            void triggerAdvanceOrRepeat();
          }, Math.max(350, (remaining - 0.2) * 1000));
        }
      }
    };

    const handleEnded = () => {
      if (!endingTriggeredRef.current && isPlayingRef.current) {
        endingTriggeredRef.current = true;
        clearEndTimer();
        void triggerAdvanceOrRepeat();
      }
    };

    const handleError = () => {
      setPlaybackError("音声ファイルの読み込みに失敗しました。");
    };

    audio.addEventListener("loadedmetadata", handleLoadedMetadata);
    audio.addEventListener("timeupdate", handleTimeUpdate);
    audio.addEventListener("ended", handleEnded);
    audio.addEventListener("error", handleError);
    return () => {
      clearEndTimer();
      audio.removeEventListener("loadedmetadata", handleLoadedMetadata);
      audio.removeEventListener("timeupdate", handleTimeUpdate);
      audio.removeEventListener("ended", handleEnded);
      audio.removeEventListener("error", handleError);
    };
  }, [clearEndTimer, rampGain, triggerAdvanceOrRepeat]);

  // Load new scene audio when scene_id changes
  useEffect(() => {
    const audio = audioRef.current;
    if (!scene || !audio) return;

    clearEndTimer();
    endingTriggeredRef.current = false;
    setPlaybackError(null);
    setCurrentTime(0);
    setDuration(scene.audio_duration_sec || 0);

    audio.src = scene.audio_url;
    audio.load();

    if (isPlayingRef.current) {
      void (async () => {
        try {
          ensureWebAudio();
          if (ctxRef.current && ctxRef.current.state === "suspended") {
            await ctxRef.current.resume();
          }
          if (gainRef.current && ctxRef.current) {
            gainRef.current.gain.setValueAtTime(0.0001, ctxRef.current.currentTime);
          }
          await audio.play();
          rampGain(mutedRef.current ? 0 : volumeRef.current, 1.4);
        } catch (err) {
          setPlaybackError(String(err));
          setIsPlaying(false);
        }
      })();
    }
  }, [scene?.scene_id, scene?.audio_url, clearEndTimer, ensureWebAudio, rampGain]);

  // Keep gain / volume synced
  useEffect(() => {
    const target = isMuted ? 0 : volume;
    if (gainRef.current && ctxRef.current) {
      gainRef.current.gain.setTargetAtTime(target, ctxRef.current.currentTime, 0.08);
    } else if (audioRef.current) {
      audioRef.current.volume = target;
    }
  }, [volume, isMuted]);

  const togglePlay = useCallback(async () => {
    const audio = audioRef.current;
    if (!scene || !audio) return;
    setPlaybackError(null);

    if (!audio.src || !audio.src.endsWith(scene.audio_url)) {
      audio.src = scene.audio_url;
      audio.load();
    }

    if (isPlayingRef.current) {
      clearEndTimer();
      audio.pause();
      setIsPlaying(false);
    } else {
      try {
        ensureWebAudio();
        if (ctxRef.current && ctxRef.current.state === "suspended") {
          await ctxRef.current.resume();
        }
        if (gainRef.current && ctxRef.current) {
          gainRef.current.gain.setValueAtTime(0.0001, ctxRef.current.currentTime);
        }
        await audio.play();
        setIsPlaying(true);
        rampGain(mutedRef.current ? 0 : volumeRef.current, 0.9);
      } catch (err) {
        setPlaybackError(String(err));
        setIsPlaying(false);
      }
    }
  }, [clearEndTimer, ensureWebAudio, rampGain, scene]);

  const seek = useCallback((seconds: number) => {
    const audio = audioRef.current;
    if (!audio || !Number.isFinite(audio.duration)) return;
    audio.currentTime = Math.max(0, Math.min(audio.duration - 0.5, seconds));
    setCurrentTime(audio.currentTime);
  }, []);

  return {
    isPlaying,
    volume,
    setVolume,
    isMuted,
    toggleMute: () => setIsMuted((m) => !m),
    currentTime,
    duration,
    playbackError,
    togglePlay,
    seek,
  };
}
