import { useEffect, useRef, useState } from "react";
import type { ScenePayload } from "../types";

interface VideoStageProps {
  scene: ScenePayload | null;
  crossfadeSec: number;
  isPlaying: boolean;
  currentTime: number;
  duration: number;
}

interface LayerState {
  key: string | null;
  videoUrl: string;
  keyframeUrl: string | null;
}

const EMPTY_LAYER: LayerState = {
  key: null,
  videoUrl: "",
  keyframeUrl: null,
};

export function VideoStage({ scene, crossfadeSec, currentTime }: VideoStageProps) {
  const [activeLayer, setActiveLayer] = useState<0 | 1>(0);
  // Layer loading the next cut; it becomes active (and fades in) once its video can play
  const [pendingLayer, setPendingLayer] = useState<0 | 1 | null>(null);
  const [layers, setLayers] = useState<[LayerState, LayerState]>([EMPTY_LAYER, EMPTY_LAYER]);
  const videoRefs = [useRef<HTMLVideoElement | null>(null), useRef<HTMLVideoElement | null>(null)];
  // The scene whose audio clock `currentTime` belongs to. Right after a scene change the player still reports
  // the previous song's position for one render; using it would pick a wrong cut and then jump back (no fade).
  const clockSceneRef = useRef<string | null>(null);
  const sceneId = scene?.scene_id ?? null;
  const freshScene = sceneId !== clockSceneRef.current;
  useEffect(() => {
    clockSceneRef.current = sceneId;
  });

  // Switch between the looping video parts every 30 seconds of the song
  const PART_DURATION_SEC = 30;
  const videoUrls = scene?.video_urls ?? [];
  const totalCuts = Math.max(1, videoUrls.length);

  // Rotation start: cut 0 at the start of a song, or a freshly generated cut the moment it replaces an old one
  // (it plays at once, then the rotation continues from it every 30 s)
  const [rotation, setRotation] = useState<{ sceneId: string | null; index: number; startTime: number }>({
    sceneId: null,
    index: 0,
    startTime: 0,
  });
  const prevUrlsRef = useRef<{ sceneId: string | null; urls: string[] }>({ sceneId: null, urls: [] });
  const urlsKey = videoUrls.join("|");
  useEffect(() => {
    const prev = prevUrlsRef.current;
    prevUrlsRef.current = { sceneId, urls: videoUrls };
    if (!sceneId) return;
    if (prev.sceneId !== sceneId) {
      setRotation({ sceneId, index: 0, startTime: 0 });
      return;
    }
    // a cut replaced in place, or added while fewer cuts than the setting are on screen
    const swapped = videoUrls.findIndex((url, i) => prev.urls[i] !== url);
    if (swapped >= 0) setRotation({ sceneId, index: swapped, startTime: Math.max(0, currentTime) });
  }, [sceneId, urlsKey]);

  const rotationValid = rotation.sceneId === sceneId && !freshScene;
  const cutIndex =
    totalCuts <= 1 || !rotationValid
      ? 0
      : (rotation.index +
          Math.floor(Math.max(0, currentTime - rotation.startTime) / PART_DURATION_SEC)) %
        totalCuts;
  const targetUrl = videoUrls[cutIndex] ?? "";
  // The URL is part of the key: a cut swapped in while the scene plays (same scene, same index) must fade in too
  const targetKey = scene ? `${scene.scene_id}::cut_${cutIndex}::${targetUrl}` : null;

  // Crossfade to the alternate video layer whenever the part or cut changes
  useEffect(() => {
    if (!scene || !targetKey) return;
    if (layers[activeLayer].key === targetKey) {
      setPendingLayer(null);
      return;
    }
    const nextIdx: 0 | 1 = activeLayer === 0 ? 1 : 0;
    if (pendingLayer === nextIdx && layers[nextIdx].key === targetKey) return;
    setLayers((prev) => {
      const updated: [LayerState, LayerState] = [prev[0], prev[1]];
      updated[nextIdx] = {
        key: targetKey,
        videoUrl: targetUrl,
        keyframeUrl: scene.keyframe_url,
      };
      return updated;
    });
    setPendingLayer(nextIdx);
  }, [targetKey, targetUrl, scene?.keyframe_url]);

  // Fade in the pending layer once its video is ready (or after 1.5 s at the latest)
  const activatePending = (idx: 0 | 1) => {
    if (pendingLayer !== idx) return;
    setActiveLayer(idx);
    setPendingLayer(null);
  };
  useEffect(() => {
    if (pendingLayer === null) return;
    const id = window.setTimeout(() => activatePending(pendingLayer), 1500);
    return () => window.clearTimeout(id);
  }, [pendingLayer, layers]);

  // Keep active muted video looping smoothly at a calm, unhurried pace (0.85x)
  useEffect(() => {
    videoRefs.forEach((ref, idx) => {
      const el = ref.current;
      if (!el) return;
      el.playbackRate = 0.85;
      if (idx === activeLayer) {
        el.play().catch(() => {});
      }
    });
  }, [activeLayer, layers]);

  return (
    <div className="video-stage">
      {[0, 1].map((idx) => {
        const layerIdx = idx as 0 | 1;
        const layer = layers[layerIdx];
        const isActive = activeLayer === layerIdx;
        return (
          <div
            key={layerIdx}
            className={`video-layer ${isActive ? "is-active" : ""}`}
            style={{ transitionDuration: `${crossfadeSec}s` }}
          >
            {layer.keyframeUrl && (
              <img className="video-poster" src={layer.keyframeUrl} alt="" aria-hidden="true" />
            )}
            {layer.videoUrl && (
              <video
                ref={videoRefs[layerIdx]}
                className="video-element"
                src={layer.videoUrl}
                muted
                playsInline
                autoPlay
                loop
                onCanPlay={(e) => {
                  e.currentTarget.playbackRate = 0.85;
                  e.currentTarget.play().catch(() => {});
                  activatePending(layerIdx);
                }}
              />
            )}
          </div>
        );
      })}
      <div className="stage-vignette" />
    </div>
  );
}
