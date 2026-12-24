// Microphone capture.
//
// The stream is opened once and kept for the conversation, because reopening
// it on every press clips the first word and makes some browsers ask again.
// Between presses the track is disabled, so nothing is captured, and release()
// lets go of the microphone entirely.

const FORMATS = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4", // Safari
  "audio/ogg;codecs=opus",
];

export const MAX_MS = 60_000;
const MIN_MS = 400;
// Peak level below which a whole recording counts as silence. Deliberately
// very low: it catches a muted microphone, not a quiet speaker.
const SILENCE_PEAK = 0.006;
const SAMPLE_EVERY_MS = 60;

/** reason: "denied" | "missing" | "busy" | "insecure" | "unsupported" */
export class MicError extends Error {
  constructor(reason) {
    super(`Microphone unavailable: ${reason}`);
    this.name = "MicError";
    this.reason = reason;
  }
}

const REASONS = {
  NotAllowedError: "denied",
  SecurityError: "denied",
  NotFoundError: "missing",
  OverconstrainedError: "missing",
};

export function pickFormat(isSupported) {
  return FORMATS.find((format) => isSupported(format)) ?? "";
}

export function createRecorder() {
  let stream = null;
  let opening = null;
  let generation = 0;
  let context = null;
  let analyser = null;
  let active = null;

  const isLive = () =>
    Boolean(stream?.getAudioTracks().some((track) => track.readyState === "live"));

  const setCapturing = (on) =>
    stream?.getAudioTracks().forEach((track) => {
      track.enabled = on;
    });

  function connectMeter() {
    const Context = window.AudioContext ?? window.webkitAudioContext;
    if (!Context) return;
    try {
      context ??= new Context();
      analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
    } catch {
      analyser = null; // The level meter is optional. Recording is not.
    }
  }

  function open() {
    if (isLive()) return Promise.resolve();
    if (opening) return opening;
    if (!window.isSecureContext) return Promise.reject(new MicError("insecure"));
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      return Promise.reject(new MicError("unsupported"));
    }
    const mine = ++generation;
    const attempt = navigator.mediaDevices
      .getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      .then(
        (opened) => {
          if (mine !== generation) {
            opened.getTracks().forEach((track) => track.stop());
            return;
          }
          stream = opened;
          setCapturing(false);
          connectMeter();
        },
        (error) => {
          throw new MicError(REASONS[error?.name] ?? "busy");
        },
      )
      .finally(() => {
        if (opening === attempt) opening = null;
      });
    opening = attempt;
    return attempt;
  }

  function release() {
    generation += 1;
    opening = null;
    cancel();
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    analyser = null;
  }

  function finishActive() {
    const take = active;
    active = null;
    clearInterval(take.sampler);
    clearTimeout(take.limit);
    setCapturing(false);
    return take;
  }

  /**
   * onLevel(0..1) drives the meter, onLimit fires at the maximum length and
   * onLost fires if the microphone disappears mid-recording.
   */
  async function start({ onLevel, onLimit, onLost }) {
    await open();
    if (!isLive()) throw new MicError("busy");
    if (active) return;
    // Not awaited: some browsers leave this pending outside a user gesture.
    context?.resume().catch(() => {});

    const format = pickFormat((type) => MediaRecorder.isTypeSupported(type));
    const media = new MediaRecorder(stream, format ? { mimeType: format } : undefined);
    const take = { media, chunks: [], startedAt: performance.now(), peak: 0, samples: 0 };
    media.addEventListener("dataavailable", (event) => {
      if (event.data.size) take.chunks.push(event.data);
    });
    const lost = () => {
      if (active === take) {
        cancel();
        onLost();
      }
    };
    media.addEventListener("error", lost);
    stream.getAudioTracks()[0].addEventListener("ended", lost, { once: true });

    setCapturing(true);
    media.start();
    active = take;

    const buffer = new Float32Array(analyser?.fftSize ?? 0);
    take.sampler = setInterval(() => {
      if (!analyser || context.state !== "running") return;
      analyser.getFloatTimeDomainData(buffer);
      const level = buffer.reduce((max, value) => Math.max(max, Math.abs(value)), 0);
      take.peak = Math.max(take.peak, level);
      take.samples += 1;
      onLevel(Math.min(1, level * 3));
    }, SAMPLE_EVERY_MS);
    take.limit = setTimeout(onLimit, MAX_MS);
  }

  /** Resolves to { blob, tooShort, silent }, or null if nothing was running. */
  function stop() {
    if (!active) return Promise.resolve(null);
    const take = finishActive();
    const elapsed = performance.now() - take.startedAt;
    return new Promise((resolve) => {
      const settle = () => {
        // The bare type is enough for the server and avoids codec parameters
        // that some upload parsers reject.
        const type = (take.media.mimeType || "audio/webm").split(";")[0];
        const blob = new Blob(take.chunks, { type });
        resolve({
          blob,
          tooShort: elapsed < MIN_MS,
          silent: blob.size === 0 || (take.samples > 3 && take.peak < SILENCE_PEAK),
        });
      };
      if (take.media.state === "inactive") {
        settle();
        return;
      }
      take.media.addEventListener("stop", settle, { once: true });
      take.media.stop();
    });
  }

  /** Stops and throws the recording away. */
  function cancel() {
    if (!active) return;
    const { media } = finishActive();
    if (media.state !== "inactive") media.stop();
  }

  return { open, isOpen: isLive, start, stop, cancel, release };
}
