// Speaks a reply: the server's audio if there is some, otherwise the browser's
// own voice. play() always settles, so a stalled voice can never leave the
// student locked out of the talk button.

// A few milliseconds of silence. Playing it inside the Start click allows this
// audio element to play later without another tap, which Safari requires.
const SILENCE =
  "data:audio/wav;base64,UklGRjQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YRAAAACAgICAgICAgICAgICAgICA";

const SPEECH_START_MS = 5_000;
const FEMALE_HINT = /female|catherine|karen|hazel|susan|libby|sonia|natasha|moira|fiona|samantha|zira/i;

function toBlob(base64, mime) {
  const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
  return new Blob([bytes], { type: mime ?? "audio/mpeg" });
}

function rankVoices(voices) {
  const score = (voice) =>
    (/^en[-_]AU/i.test(voice.lang) ? 4 : /^en[-_]GB/i.test(voice.lang) ? 3 : 1) +
    (FEMALE_HINT.test(voice.name) ? 3 : 0);
  return voices
    .filter((voice) => /^en/i.test(voice.lang))
    .sort((a, b) => score(b) - score(a));
}

export function createPlayer() {
  const audio = new Audio();
  const synth = window.speechSynthesis;
  let finishCurrent = null;

  synth?.getVoices(); // Starts the voice list loading in Chrome.

  function unlock() {
    audio.src = SILENCE;
    audio.play().catch(() => {});
    if (synth) {
      const primer = new SpeechSynthesisUtterance(" ");
      primer.volume = 0;
      synth.speak(primer);
    }
  }

  function stop() {
    finishCurrent?.("stopped");
  }

  /** Runs one playback at a time and guarantees a single result. */
  function playback(run) {
    stop();
    return new Promise((resolve) => {
      const cleanups = [];
      const finish = (result) => {
        if (finishCurrent !== finish) return;
        finishCurrent = null;
        cleanups.forEach((cleanup) => cleanup());
        resolve(result);
      };
      finishCurrent = finish;
      run(finish, (cleanup) => cleanups.push(cleanup));
    });
  }

  function playAudio(base64, mime) {
    let blob;
    try {
      blob = toBlob(base64, mime);
    } catch {
      return Promise.resolve("failed");
    }
    return playback((finish, onCleanup) => {
      const url = URL.createObjectURL(blob);
      const listeners = new AbortController();
      const { signal } = listeners;
      let watchdog;
      const guard = (ms) => {
        clearTimeout(watchdog);
        watchdog = setTimeout(() => finish("done"), ms);
      };
      audio.addEventListener("ended", () => finish("done"), { signal });
      audio.addEventListener("error", () => finish("failed"), { signal });
      audio.addEventListener(
        "playing",
        () => {
          if (Number.isFinite(audio.duration)) guard(audio.duration * 1000 + 3_000);
        },
        { signal },
      );
      onCleanup(() => {
        clearTimeout(watchdog);
        listeners.abort();
        audio.pause();
        URL.revokeObjectURL(url);
      });
      guard(90_000);
      audio.src = url;
      audio.play().catch((error) => {
        if (error.name === "NotAllowedError") finish("blocked");
        else if (error.name !== "AbortError") finish("failed");
      });
    });
  }

  function speak(text, speaker) {
    if (!synth || !text.trim()) return Promise.resolve("silent");
    return playback((finish, onCleanup) => {
      const utterance = new SpeechSynthesisUtterance(text);
      const voices = rankVoices(synth.getVoices());
      // The trainer message must not come out in Margaret's voice.
      const voice =
        speaker === "margaret" ? voices[0] : voices.find((v) => v !== voices[0]);
      if (voice) utterance.voice = voice;
      utterance.lang = voice?.lang ?? "en-AU";
      utterance.rate = speaker === "margaret" ? 0.88 : 0.98;

      let watchdog = setTimeout(() => finish("silent"), SPEECH_START_MS);
      utterance.onstart = () => {
        clearTimeout(watchdog);
        const words = text.split(/\s+/).length;
        watchdog = setTimeout(() => finish("done"), words * 700 + 4_000);
      };
      utterance.onend = () => finish("done");
      utterance.onerror = (event) =>
        finish(event.error === "not-allowed" ? "blocked" : "silent");
      onCleanup(() => {
        clearTimeout(watchdog);
        utterance.onstart = utterance.onend = utterance.onerror = null;
        synth.cancel();
      });
      synth.cancel();
      synth.speak(utterance);
    });
  }

  /**
   * Resolves to:
   *   "done"    finished speaking
   *   "stopped" stopped by the app
   *   "blocked" the browser needs a tap before it will play sound
   *   "silent"  no usable voice, so the text has to be read
   */
  async function play({ text, audioB64, audioMime, speaker }) {
    if (audioB64) {
      const result = await playAudio(audioB64, audioMime);
      if (result !== "failed") return result;
    }
    return speak(text, speaker);
  }

  return { unlock, play, stop };
}
