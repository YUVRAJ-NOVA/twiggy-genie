import type { ToPage, ToWorker } from "./sound.worker";

type Processor = new (init: { track: MediaStreamTrack }) => { readable: ReadableStream<AudioData> };
type WithProcessor = Window & { MediaStreamTrackProcessor?: Processor };
type Device = Navigator & { userAgentData?: { mobile: boolean }; connection?: { saveData?: boolean } };

/** Phones give the microphone to one listener at a time, so there only the words count. */
export const isPhone = () => {
  const { userAgentData, userAgent, maxTouchPoints, platform } = navigator as Device;
  return userAgentData?.mobile ?? (/Android|iPhone|iPad/.test(userAgent) || (platform === "MacIntel" && maxTouchPoints > 1));
};

const canHearSound = () => !isPhone() && "MediaStreamTrackProcessor" in window && !(navigator as Device).connection?.saveData;

// The model stays loaded between two conversations.
let worker: Worker | null = null;

/** The microphone as sound, next to the browser's own speech recognition. */
export class Sound {
  private stream: MediaStream | null = null;
  private wanted = false;
  private readonly onVoice: (on: boolean) => void;
  private readonly onOver: (probability: number) => void;

  constructor(onVoice: (on: boolean) => void, onOver: (probability: number) => void) {
    this.onVoice = onVoice;
    this.onOver = onOver;
  }

  /** Only after the speech recognition has the permission, so that nobody is asked twice. */
  async start() {
    if (this.wanted || !canHearSound()) return;
    this.wanted = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (!this.wanted) return stream.getTracks().forEach((t) => t.stop());
      this.stream = stream;
      worker ??= new Worker(new URL("./sound.worker.ts", import.meta.url), { type: "module" });
      worker.onmessage = ({ data }: MessageEvent<ToPage>) => {
        if (!this.stream) return;
        if ("voice" in data) this.onVoice(data.voice);
        else this.onOver(data.over);
      };
      const Track = (window as WithProcessor).MediaStreamTrackProcessor!;
      const { readable } = new Track({ track: stream.getAudioTracks()[0] });
      worker.postMessage({ listen: readable } satisfies ToWorker, [readable]);
    } catch {
      // Then the words alone decide.
      this.stop();
    }
  }

  /** A new sentence begins. */
  fresh() {
    if (this.stream) worker?.postMessage("fresh" satisfies ToWorker);
  }

  stop() {
    this.wanted = false;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
  }
}
