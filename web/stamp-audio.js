import { WORD_VOICE, WORD_VOICE_RATE } from "./word-voice.js?release=v43";

const CLIPS = {
  stamp: "./audio/stamp.wav",
  undo: "./audio/paper.wav",
  jingle: "./audio/ready.wav",
  jingle3: "./audio/ready-3.wav",
};
// The fourth chime ends before the finale chord on the shared motion timeline.
const SEQUENCE_END_SECONDS = 1.67;
const LEARNING_NOTES = [392, 440, 494, 523, 587, 659, 698, 784, 880, 988];

export function createStampAudio(ports = {}) {
  const getAudioContext = () => ports.AudioContextImpl ?? globalThis.window?.AudioContext ?? globalThis.window?.webkitAudioContext;
  const getOfflineAudioContext = () => ports.OfflineAudioContextImpl ?? globalThis.window?.OfflineAudioContext ?? globalThis.window?.webkitOfflineAudioContext;
  const fetchImpl = (...args) => (ports.fetchImpl ?? globalThis.fetch)(...args);
  const nowMs = () => (ports.now ?? (() => globalThis.performance.now()))();
  const isHidden = () => (ports.isHidden ?? (() => Boolean(globalThis.document?.hidden)))();
  const baseUrl = ports.moduleUrl ?? import.meta.url;
  const sources = new Set();
  let context;
  let playback = 0;
  let wordVoice;

  // Decode the short clips before a gesture without opening an audible audio context.
  async function decodeClip(path) {
    const OfflineAudioContext = getOfflineAudioContext();
    if (!getAudioContext() || !OfflineAudioContext) return null;
    try {
      const url = new URL(path, baseUrl);
      url.search = new URL(baseUrl).search;
      const response = await fetchImpl(url);
      if (!response.ok) return null;
      const decoder = new OfflineAudioContext(1, 1, 24_000);
      return await decoder.decodeAudioData(await response.arrayBuffer());
    } catch {
      return null;
    }
  }

  const ready = Promise.all(Object.entries(CLIPS).map(async ([name, path]) =>
    [name, await decodeClip(path)])).then(Object.fromEntries);

  function prepareWords() {
    return wordVoice ??= decodeClip("./audio/word-voice.wav");
  }

  function playClip(buffer, when, offset, duration) {
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.onended = () => {
      sources.delete(source);
      source.disconnect();
    };
    if (duration === undefined) source.start(when, offset);
    else source.start(when, offset, duration);
    sources.add(source);
  }

  function stop() {
    playback += 1;
    for (const source of sources) {
      try { source.stop(); } catch { /* The node may have ended while the device suspended. */ }
    }
    sources.clear();
  }

  async function unlock() {
    const AudioContext = getAudioContext();
    if (!AudioContext || isHidden()) return;
    try {
      context ||= new AudioContext();
      if (context.state !== "running") await context.resume();
    } catch { /* Unavailable audio never blocks a state commit. */ }
  }

  async function play(cues) {
    stop();
    const AudioContext = getAudioContext();
    if (!AudioContext || isHidden()) return;
    const token = playback;
    const pressedAt = nowMs();
    try {
      context ||= new AudioContext();
      // Call resume during the button gesture, including the first stamp after launch.
      const unlocked = context.state === "running" ? undefined : context.resume();
      const [, clips] = await Promise.all([unlocked, ready]);
      const elapsed = (nowMs() - pressedAt) / 1000;
      if (token !== playback || isHidden() || elapsed > 0.22) return;
      const now = context.currentTime;
      for (const [name, end] of cues) {
        const buffer = clips[name];
        if (!buffer || elapsed >= Math.min(end ?? buffer.duration, buffer.duration)) continue;
        playClip(buffer, now, elapsed, end === undefined ? undefined : end - elapsed);
      }
    } catch {
      // A suspended device or unavailable clip must not interrupt the routine.
      if (token === playback) stop();
    }
  }

  async function learning(action, value = 1) {
    stop();
    const AudioContext = getAudioContext();
    if (!AudioContext || isHidden()) return;
    const token = playback;
    const pressedAt = nowMs();
    const utterance = action === "word" && WORD_VOICE[value];
    try {
      context ||= new AudioContext();
      if (context.state !== "running") await context.resume();
      if (token !== playback || isHidden()) return;
      const note = LEARNING_NOTES[value - 1];
      const cues = action === "win" ? [[note, 0, .08], [659, .09, .12], [784, .18, .13], [1047, .28, .15]]
        : action === "count" ? [[note, 0, .09]]
        : action === "reset" ? [[523, 0, .07], [392, .07, .1]]
        : [[587, 0, .08], [784, .06, .11]];
      const now = context.currentTime;
      for (const [frequency, offset, duration] of cues) {
        const start = now + offset;
        const tone = context.createOscillator();
        const gain = context.createGain();
        tone.frequency.value = frequency;
        gain.gain.setValueAtTime(.001, start);
        gain.gain.exponentialRampToValueAtTime(.075, start + .015);
        gain.gain.exponentialRampToValueAtTime(.001, start + duration);
        tone.connect(gain).connect(context.destination);
        sources.add(tone);
        tone.onended = () => {
          sources.delete(tone);
          tone.disconnect();
          gain.disconnect();
        };
        tone.start(start);
        tone.stop(start + duration);
      }
      if (utterance) {
        const buffer = await prepareWords();
        if (!buffer || token !== playback || isHidden() || nowMs() - pressedAt > 1200) return;
        const [startSample, length] = utterance;
        playClip(buffer, Math.max(now + .18, context.currentTime), startSample / WORD_VOICE_RATE, length / WORD_VOICE_RATE);
      }
    } catch {
      if (token === playback) stop();
    }
  }

  return {
    unlock,
    learning,
    prepareWords,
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
