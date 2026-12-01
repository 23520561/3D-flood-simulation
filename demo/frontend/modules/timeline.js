/**
 * Simulation Playback Loop Controller (non-overlapping async loop + speed multiplier)
 */
import { appState } from './state.js';

export const SPEED_OPTIONS = [0.5, 1, 2, 4];

let playTimer = null;
let playGeneration = 0;
let speedMultiplier = 1;

export function getPlaybackSpeed() {
  return speedMultiplier;
}

export function setPlaybackSpeed(mult) {
  const numeric = Number(mult);
  if (SPEED_OPTIONS.includes(numeric)) {
    speedMultiplier = numeric;
  }
  return speedMultiplier;
}

export function cyclePlaybackSpeed() {
  const idx = SPEED_OPTIONS.indexOf(speedMultiplier);
  const nextIdx = (idx + 1) % SPEED_OPTIONS.length;
  speedMultiplier = SPEED_OPTIONS[nextIdx];
  return speedMultiplier;
}

export function startPlayback(onStepTick, baseIntervalMs = 750, state = appState) {
  stopPlayback(state);

  const gen = ++playGeneration;
  state.setPlaying(true);

  const scheduleNext = () => {
    if (!state.isPlaying || gen !== playGeneration) return;
    const delayMs = Math.max(80, Math.round(baseIntervalMs / speedMultiplier));
    playTimer = setTimeout(async () => {
      if (!state.isPlaying || gen !== playGeneration) return;

      let nextStep = state.currentStepIndex + 1;
      const maxStep = Array.isArray(state.currentTimesteps) ? Math.max(0, state.currentTimesteps.length - 1) : 24;
      if (nextStep > maxStep) {
        nextStep = 0;
      }

      if (typeof onStepTick === 'function') {
        try {
          await onStepTick(nextStep);
        } catch (err) {
          console.error('Playback step tick failed:', err);
        }
      }

      scheduleNext();
    }, delayMs);
  };

  scheduleNext();
}

export function stopPlayback(state = appState) {
  playGeneration += 1;
  if (playTimer) {
    clearTimeout(playTimer);
    playTimer = null;
  }
  state.setPlaying(false);
}

export function togglePlayback(onStepTick, baseIntervalMs = 750, state = appState) {
  if (state.isPlaying) {
    stopPlayback(state);
  } else {
    startPlayback(onStepTick, baseIntervalMs, state);
  }
}
