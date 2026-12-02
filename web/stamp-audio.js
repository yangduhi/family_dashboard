const CLIPS = {
  stamp: "./audio/stamp.wav",
  undo: "./audio/paper.wav",
  jingle: "./audio/ready.wav",
  jingle3: "./audio/ready-3.wav",
};
// The fourth chime ends before the finale chord on the shared motion timeline.
const SEQUENCE_END_SECONDS = 1.67;

export function createStampAudio() {
  const AudioContext = window.AudioContext || window.webkitAudioContext;
  const OfflineAudioContext = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  const sources = new Set();
  let context;
  let playback = 0;

  // Decode the short clips before a gesture without opening an audible audio context.
  const ready = Promise.all(Object.entries(CLIPS).map(async ([name, path]) => {
    if (!AudioContext || !OfflineAudioContext) return [name, null];
    try {
      const url = new URL(path, import.meta.url);
      url.search = new URL(import.meta.url).search;
      const response = await fetch(url);
      if (!response.ok) return [name, null];
      const decoder = new OfflineAudioContext(1, 1, 24_000);
      return [name, await decoder.decodeAudioData(await response.arrayBuffer())];
    } catch {
      return [name, null];
    }
  })).then(Object.fromEntries);

  function stop() {
    playback += 1;
    for (const source of sources) {
      try { source.stop(); } catch { /* The node may have ended while the device suspended. */ }
    }
    sources.clear();
  }

  async function unlock() {
    if (!AudioContext || document.hidden) return;
    try {
      context ||= new AudioContext();
      if (context.state !== "running") await context.resume();
    } catch { /* Unavailable audio never blocks a state commit. */ }
  }

  async function play(cues) {
    stop();
    if (!AudioContext || document.hidden) return;
    const token = playback;
    const pressedAt = performance.now();
    try {
      context ||= new AudioContext();
      // Call resume during the button gesture, including the first stamp after launch.
      const unlocked = context.state === "running" ? undefined : context.resume();
      const [, clips] = await Promise.all([unlocked, ready]);
      const elapsed = (performance.now() - pressedAt) / 1000;
      if (token !== playback || document.hidden || elapsed > 0.22) return;
      const now = context.currentTime;
      for (const [name, end] of cues) {
        const buffer = clips[name];
        if (!buffer || elapsed >= Math.min(end ?? buffer.duration, buffer.duration)) continue;
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        source.onended = () => {
          sources.delete(source);
          source.disconnect();
        };
        if (end === undefined) source.start(now, elapsed);
        else source.start(now, elapsed, end - elapsed);
        sources.add(source);
      }
    } catch {
      // A suspended device or unavailable clip must not interrupt the routine.
      if (token === playback) stop();
    }
  }

  return {
    unlock,
    stamp: (options) => {
      // Keep the existing morning/preview call sites compatible during integration.
      const legacy = options === "sequence" || options === "finale" || options === true;
      const completionCount = legacy ? 4 : options?.completionCount;
      const finale = legacy ? options !== "sequence" : options?.finale === true;
      const jingle = completionCount === 3 ? "jingle3" : completionCount === 4 ? "jingle" : null;
      return play(jingle
        ? [["stamp"], [jingle, finale ? undefined : SEQUENCE_END_SECONDS]]
        : [["stamp"]]);
    },
    undo: () => play([["undo"]]),
    stop,
  };
}
