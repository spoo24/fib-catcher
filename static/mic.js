// Listens to the player. It can wait for them to interrupt ("watch"), or record an objection
// ("record"). Both use the same sound, so the first word of an interruption is not lost.

const TRIGGER_MS = 220;          // this much speech counts as an interruption
const PREROLL_MS = 700;          // sound kept from before the interruption was noticed
const PAUSE_MS = 400;            // a short gap, when a clear "yes" can be answered already
const SILENCE_MS = 1500;         // stop recording after this much quiet
const NO_SPEECH_MS = 7000;       // give up if the player says nothing
const MAX_RECORDING_MS = 20000;  // Saaras accepts up to 30 seconds
const WATCH_LEVEL = 0.011;       // loudness needed to interrupt (raise it if the AI interrupts itself)
const ABOVE_NOISE = 2.6;         // how far a voice must stand out from the room
const ABOVE_FOX = 2.0;           // and from what the speakers leak into the microphone
const MOST_NEEDED = 0.07;        // never ask for more than this, however loud the speakers are
const FALSE_ALARM = 1.2;         // how much stricter to be after a false alarm
const STRICTEST = 1.7;
const LEAST_LEAK = 0.05;         // keeps learning, in case the player swaps headphones for speakers
const QUIET_FOX = 0.01;          // the AI is between words
const RECORD_LEVEL = 0.01;       // loudness that counts as still speaking
const RATE = 16000;              // sample rate sent to the server

// Runs on the browser's audio thread and passes the sound on in small blocks.
const TAP = `registerProcessor("tap", class extends AudioWorkletProcessor {
  constructor() { super(); this.block = new Float32Array(2048); this.used = 0; }
  process(inputs) {
    const sound = inputs[0][0];
    if (sound) {
      this.block.set(sound, this.used);
      this.used += sound.length;
      if (this.used === this.block.length) { this.port.postMessage(this.block.slice()); this.used = 0; }
    }
    return true;
  }
});`;

class Mic {
  // onInterrupt() is called when the player talks over the AI. Recording has already begun.
  // onSound(samples) gets each piece of a recording as it happens, ready to send live.
  // onPause() is called at each short gap in a recording.
  // onDone(recording, seconds) is called at the end. recording is null if nothing was said.
  // foxLevel() returns how loud the AI's own voice is now, or 0 while it is quiet.
  // onLevel(share) gets the loudness for the mic meter. 1 is just loud enough to interrupt, and
  // null means the microphone was closed.
  constructor({ onInterrupt, onSound, onPause, onDone, onLevel, foxLevel }) {
    this.onInterrupt = onInterrupt;
    this.onSound = onSound;
    this.onPause = onPause;
    this.onDone = onDone;
    this.onLevel = onLevel;
    this.foxLevel = foxLevel || (() => 0);
    this.leak = 0.5;   // the share of the AI's voice that the microphone picks up. Starts high, so
    this.lessons = 0;  // the AI does not interrupt itself before learnLeak() has found the real one.
    this.mode = "off";
    this.strictness = 1;  // raised after each false alarm, and lowered when someone is understood
    this.opening = null;
    this.blocks = [];
  }

  // Asks for the microphone. Rejects if the player says no or there is none.
  open() {
    this.opening ??= this.start().catch((error) => { this.opening = null; throw error; });
    return this.opening;
  }

  async start() {
    const stream = await navigator.mediaDevices.getUserMedia({
      // Echo cancellation removes the AI's own voice. Automatic volume would undo the thresholds.
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false },
    });
    const context = new AudioContext();
    const url = URL.createObjectURL(new Blob([TAP], { type: "text/javascript" }));
    await context.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    const tap = new AudioWorkletNode(context, "tap");
    tap.port.onmessage = (event) => this.hear(event.data);
    context.createMediaStreamSource(stream).connect(tap);
    tap.connect(context.destination);  // silent, but the browser only runs connected nodes
    this.rate = context.sampleRate;
    this.noise = 0.003;
    this.strictness = 1;
    this.release = () => {
      tap.port.onmessage = null;
      stream.getTracks().forEach((track) => track.stop());
      context.close();
    };
  }

  close() {
    this.stop();
    const opening = this.opening;
    this.opening = null;
    opening?.then(() => { this.release(); this.onLevel?.(null); }, () => {});
  }

  stop() {
    this.mode = "off";
    this.blocks = [];
    this.speechMs = 0;
  }

  watch() {
    this.stop();
    this.mode = "watch";
  }

  record() {
    this.stop();
    this.mode = "record";
    this.recordedMs = 0;
    this.quietMs = 0;
    this.heard = false;
  }

  hear(block) {
    const level = Math.sqrt(block.reduce((sum, x) => sum + x * x, 0) / block.length);
    const fox = this.foxLevel();
    const toInterrupt = Math.min(MOST_NEEDED, this.strictness
      * Math.max(WATCH_LEVEL, this.noise * ABOVE_NOISE, fox * this.leak * ABOVE_FOX));
    this.learnLeak(level, fox);
    this.onLevel?.(level / toInterrupt);
    if (this.mode === "off") return;
    const ms = (block.length / this.rate) * 1000;
    const speaking = level > (this.mode === "watch" ? toInterrupt : Math.max(RECORD_LEVEL, this.noise * 3));
    // Follow the room's background noise, slowly while someone is speaking.
    if (fox < QUIET_FOX) this.noise += (level - this.noise) * (speaking ? 0.002 : 0.05);
    this.blocks.push(block);

    if (this.mode === "watch") {
      while (this.blocks.length * ms > PREROLL_MS) this.blocks.shift();
      // Short bumps fade away instead of adding up to an interruption.
      this.speechMs = speaking ? this.speechMs + ms : Math.max(0, this.speechMs - ms / 2);
      if (this.speechMs < TRIGGER_MS) return;
      const kept = this.blocks;
      this.record();
      this.blocks = kept;
      this.heard = true;
      this.onInterrupt();
      kept.forEach((earlier) => this.onSound(toPcm(shrink([earlier], this.rate))));
      return;
    }

    this.onSound(toPcm(shrink([block], this.rate)));
    this.recordedMs += ms;
    const before = this.quietMs;
    this.quietMs = speaking ? 0 : this.quietMs + ms;
    // Asked twice, as the last words can take a moment to arrive.
    for (const gap of [PAUSE_MS, PAUSE_MS * 2]) if (before < gap && this.quietMs >= gap) this.onPause();
    this.heard ||= speaking;
    if (this.quietMs > (this.heard ? SILENCE_MS : NO_SPEECH_MS)
        || this.recordedMs > MAX_RECORDING_MS) this.finish();
  }

  // Browsers remove most of the AI's voice from the microphone, but not all of it. What is left
  // follows how loud the AI is, unlike the player's voice, so it can be told apart.
  learnLeak(level, fox) {
    if (fox < QUIET_FOX * 3 || this.mode === "record") return;
    const share = Math.max(0, level - this.noise) / fox;
    if (share > Math.max(this.leak, LEAST_LEAK) * 3) return;  // far too loud to be a leak, so it is the player
    // Rises faster than it falls, so it settles near the loudest leaks. It learns quickly at first.
    const speed = ++this.lessons < 30 ? 0.12 : 0.02;
    this.leak += (share - this.leak) * (share > this.leak ? Math.max(0.1, speed) : speed);
  }

  finish() {
    if (this.mode !== "record") return;
    const { blocks, heard } = this;
    this.stop();
    if (!heard) return this.onDone(null, 0);
    const samples = shrink(blocks, this.rate);
    this.onDone(wav(samples), samples.length / RATE);
  }

  falseAlarm() {
    this.strictness = Math.min(STRICTEST, this.strictness * FALSE_ALARM);
    this.leak = Math.min(1, Math.max(this.leak, LEAST_LEAK) * 1.5);  // the speakers may have been turned up
  }

  // The player was understood, so undo one false alarm.
  heardWell() {
    this.strictness = Math.max(1, this.strictness / FALSE_ALARM);
  }
}

// Joins the blocks and averages them down to RATE.
function shrink(blocks, rate) {
  const size = blocks[0]?.length || 0;
  const step = rate / RATE;
  const samples = new Float32Array(Math.floor((blocks.length * size) / step));
  for (let i = 0; i < samples.length; i++) {
    const from = Math.floor(i * step);
    const to = Math.max(from + 1, Math.floor((i + 1) * step));
    let sum = 0;
    for (let j = from; j < to; j++) sum += blocks[Math.floor(j / size)][j % size];
    samples[i] = sum / (to - from);
  }
  return samples;
}

// 16-bit whole numbers, which is what Saaras expects.
function toPcm(samples) {
  return Int16Array.from(samples, (x) => Math.max(-1, Math.min(1, x)) * 32767);
}

function wav(samples) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at, value) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length * 2, true);
  new Int16Array(view.buffer, 44).set(toPcm(samples));
  return new Blob([view], { type: "audio/wav" });
}
