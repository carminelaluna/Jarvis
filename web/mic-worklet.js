// Raccoglie il microfono (già a 16 kHz) in blocchi da 40 ms di PCM a 16 bit.
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.block = new Int16Array(640); this.at = 0; }
  process([input]) {
    const samples = input[0];
    if (!samples) return true;
    for (const s of samples) {
      this.block[this.at++] = Math.max(-1, Math.min(1, s)) * 32767;
      if (this.at === this.block.length) {
        this.port.postMessage(this.block.buffer, [this.block.buffer]);
        this.block = new Int16Array(640); this.at = 0;
      }
    }
    return true;
  }
}
registerProcessor('mic', Mic);
