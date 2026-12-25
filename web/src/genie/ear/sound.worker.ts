import { AudioInput, VolumeVAD } from "@micdrop/core";
import { FEATURE_SHAPE, SmartTurn } from "@micdrop/smart-turn";
import * as ort from "onnxruntime-web/wasm";

/**
 * Listens to the sound itself, away from the page so that nothing stutters. Smart Turn is a small
 * open model that hears if a sentence has landed or if someone is only searching for a word. It
 * runs right here in the browser: the sound is never stored and never sent to us.
 */

export type ToPage = { voice: boolean } | { over: number };
export type ToWorker = { listen: ReadableStream<AudioData> } | "fresh";

const page = self as unknown as { postMessage: (m: ToPage) => void; onmessage: ((e: MessageEvent<ToWorker>) => void) | null };
/** Loud enough to be a voice close to the microphone, in decibels. */
const VOICE = -50;
/** So many quiet moments of 0.1 seconds end the voice. */
const QUIET = 3;

const input = new AudioInput();
const voice = new VolumeVAD({ threshold: VOICE, history: QUIET });
let turn: SmartTurn | null = null;

async function load() {
  // The page may run only one thread, and one is enough for this.
  ort.env.wasm.numThreads = 1;
  const model = await fetch(new URL("./smart-turn-v3.2-cpu.onnx", import.meta.url));
  if (!model.ok) throw new Error(`The model did not load: ${model.status}`);
  const session = await ort.InferenceSession.create(await model.arrayBuffer(), { executionProviders: ["wasm"] });
  turn = new SmartTurn({
    model: {
      predict: async (features) => {
        const out = await session.run({ [session.inputNames[0]]: new ort.Tensor("float32", features, [...FEATURE_SHAPE]) });
        return Number(out[session.outputNames[0]].data[0]);
      },
      release: () => session.release(),
    },
  });
}

input.on("Frames", (samples, rate) => turn?.push(samples, rate));
voice.on("StartSpeaking", () => page.postMessage({ voice: true }));
voice.on("CancelSpeaking", () => page.postMessage({ voice: false }));
voice.on("StopSpeaking", async () => {
  page.postMessage({ voice: false });
  if (turn) page.postMessage({ over: (await turn.predict()).probability });
});

async function hear(sound: ReadableStream<AudioData>) {
  const reader = sound.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    const samples = new Float32Array(value.numberOfFrames);
    value.copyTo(samples, { planeIndex: 0, format: "f32-planar" });
    input.push(samples, value.sampleRate);
    value.close();
  }
}

page.onmessage = async ({ data }) => {
  if (data === "fresh") {
    turn?.reset();
    await voice.pause();
    await voice.resume();
  } else {
    await hear(data.listen);
  }
};

void voice.start(input);
// Without the model, the words and the level still work.
load().catch((e) => console.warn("Genie listens without the turn model.", e));
