// La sfera di Jarvis. Ogni anello dice qualcosa di vero, dall'interno all'esterno:
// nucleo = voce, sfera = stato, raggi = frequenze di chi parla, tacche = secondi, archi = processore, memoria, batteria.
const AMBER = [255, 180, 84], YOU = [147, 205, 240], ALARM = [255, 130, 102], DIM = [124, 143, 168];
const MOODS = {
  offline: { color: DIM, spin: .04, base: .3 }, asleep: { color: DIM, spin: .06, base: .4 },
  waiting: { color: AMBER, spin: .08, base: .38 },
  thinking: { color: AMBER, spin: 1.5, base: .8 }, ready: { color: AMBER, spin: .2, base: .65 },
  listening: { color: YOU, spin: .22, base: .7 }, speaking: { color: AMBER, spin: .45, base: 1 },
  confirm: { color: ALARM, spin: .08, base: .9 },
};

export function createOrb(canvas) {
  const ctx = canvas.getContext('2d');
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  // Generatore con seme fisso: la sfera è sempre la stessa, è il suo volto.
  let seed = 11;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const lines = [];   // ogni linea: punti sulla sfera, guscio a cui appartiene, spessore
  const arc = (shell, width, from, span, point) => {
    const n = Math.max(2, Math.ceil(span * 14));
    lines.push({ shell, width, points: Array.from({ length: n + 1 }, (_, i) => point(from + (span * i) / n)) });
  };
  // Guscio: paralleli e meridiani spezzati, come un mappamondo di dati.
  for (let i = -5; i <= 5; i++) {
    const lat = i * .25, r = Math.cos(lat), y = Math.sin(lat);
    for (let at = random(); at < Math.PI * 2 - .2;) {
      const span = Math.min(.25 + random() * 1.5, Math.PI * 2 - at);
      arc(0, random() < .16 ? 2.4 : .9, at, span, (t) => [Math.cos(t) * r, y, Math.sin(t) * r]);
      at += span + .08 + random() * .5;
    }
  }
  for (let i = 0; i < 16; i++) {
    const lon = (i / 16) * Math.PI * 2, from = -1.25 + random() * 1.1;
    arc(0, .8, from, .5 + random() * 1.1, (t) => [Math.cos(t) * Math.cos(lon), Math.sin(t), Math.cos(t) * Math.sin(lon)]);
  }
  // Nucleo: tre anelli incrociati che girano al contrario e si aprono con la voce.
  for (let i = 0; i < 3; i++) {
    const tilt = (i * Math.PI) / 3, c = Math.cos(tilt), k = Math.sin(tilt);
    for (const from of [0, Math.PI]) arc(1, 1.8, from + i * .5, 2.5, (t) => [Math.cos(t), Math.sin(t) * c, Math.sin(t) * k]);
  }
  const gauges = { cpu: 0, ram: 0, battery: 0 }, shown = { cpu: 0, ram: 0, battery: 0 };
  let mood = 'offline', level = () => 0, spectrum = () => [], pulses = [], born = 0, size = 0, w = 0, h = 0;
  let color = [...DIM], spin = .05, base = .3, loud = 0, angle = 0, last = 0;

  new ResizeObserver(() => {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    size = Math.max(0, Math.min(w, h) / 2 - 8);
  }).observe(canvas);

  function frame(now) {
    requestAnimationFrame(frame);
    const dt = Math.min((now - last) / 1000, .1); last = now;
    born ||= now;
    // All'apertura gli anelli si accendono dal centro verso l'esterno.
    const age = calm.matches ? 9 : (now - born) / 1000, wake = (from) => Math.min(1, Math.max(0, (age - from) / .7));
    const m = MOODS[mood], ease = 1 - Math.exp(-dt * 6);
    color = color.map((c, i) => c + (m.color[i] - c) * ease);
    spin += ((calm.matches ? 0 : m.spin) - spin) * ease;
    base += (m.base - base) * ease;
    loud += (Math.min(1, level() * 3.2) - loud) * (1 - Math.exp(-dt * 16));
    angle += spin * dt;
    ctx.clearRect(0, 0, w, h);
    if (size < 40) return;
    ctx.save(); ctx.translate(w / 2, h / 2);
    const rgb = color.map(Math.round).join(',');
    const lean = .38, cl = Math.cos(lean), sl = Math.sin(lean);
    ctx.globalCompositeOperation = 'lighter';
    drawRays(rgb, wake(.5));
    ctx.globalAlpha = wake(0);
    for (const line of lines) {
      const core = line.shell === 1, turn = core ? -angle * 1.8 : angle;
      const r = size * (core ? .22 * (1 + loud * .7) : .62 * (1 + loud * .07)), ca = Math.cos(turn), sa = Math.sin(turn);
      let px, py;
      line.points.forEach(([x, y, z], i) => {
        const X = x * ca + z * sa, z1 = z * ca - x * sa, Y = y * cl - z1 * sl, Z = y * sl + z1 * cl;
        if (i) {
          ctx.strokeStyle = `rgba(${rgb},${(base * (core ? .95 : .1 + .4 * (Z + 1))).toFixed(3)})`;
          ctx.lineWidth = line.width * (1 + loud * .7);
          ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(X * r, Y * r); ctx.stroke();
        }
        px = X * r; py = Y * r;
      });
    }
    drawNodes(rgb, cl, sl);
    ctx.globalCompositeOperation = 'source-over';
    drawTicks(rgb, wake(.8));
    drawPulses(dt);
    ctx.globalAlpha = wake(1.1);
    ctx.lineCap = 'round';
    const names = ['cpu', 'ram', 'battery'], third = Math.PI * 2 / 3, room = third - .16;
    ctx.lineWidth = 3;
    names.forEach((name, i) => {
      shown[name] += (gauges[name] - shown[name]) * ease;
      const start = -Math.PI / 2 + i * third + .08;
      label(name, start, rgb);
      ctx.strokeStyle = 'rgba(124,143,168,.28)';
      ctx.beginPath(); ctx.arc(0, 0, size * .925, start, start + room); ctx.stroke();
      const low = name === 'battery' ? shown[name] < .2 : shown[name] > .9;
      if (shown[name] > .005) {
        ctx.strokeStyle = low ? `rgb(${ALARM})` : `rgba(${rgb},.9)`;
        ctx.beginPath(); ctx.arc(0, 0, size * .925, start, start + room * shown[name]); ctx.stroke();
      }
    });
    ctx.restore();
  }
  // Punti dove meridiani e paralleli si incontrano, uniti a chi hanno vicino.
  const nodes = Array.from({ length: 26 }, () => {
    const lat = Math.asin(2 * random() - 1), lon = random() * Math.PI * 2;
    return [Math.cos(lat) * Math.cos(lon), Math.sin(lat), Math.cos(lat) * Math.sin(lon)];
  });
  const links = nodes.flatMap((a, i) => nodes.map((b, j) => [i, j, Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])]))
    .filter(([i, j, d]) => i < j && d < .62);
  function drawNodes(rgb, cl, sl) {
    const r = size * .62 * (1 + loud * .07), ca = Math.cos(angle), sa = Math.sin(angle);
    const at = nodes.map(([x, y, z]) => {
      const z1 = z * ca - x * sa;
      return [(x * ca + z * sa) * r, (y * cl - z1 * sl) * r, y * sl + z1 * cl];
    });
    ctx.lineWidth = .8;
    for (const [i, j] of links) {
      const [a, b] = [at[i], at[j]];
      ctx.strokeStyle = `rgba(${rgb},${(base * .16 * (2 + a[2] + b[2]) / 2).toFixed(3)})`;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    for (const [x, y, z] of at) {
      ctx.fillStyle = `rgba(${rgb},${(base * (.2 + .4 * (z + 1))).toFixed(3)})`;
      ctx.beginPath(); ctx.arc(x, y, 1.6 + (z + 1) * .9, 0, Math.PI * 2); ctx.fill();
    }
  }
  const heights = new Float32Array(120);
  function drawRays(rgb, alpha) {
    const bins = spectrum(), n = heights.length;
    ctx.globalAlpha = alpha; ctx.lineWidth = Math.max(1.5, size * .009);
    ctx.strokeStyle = `rgba(${rgb},${.25 + base * .5})`;
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      // Speculare: i bassi in alto, gli acuti in basso, uguale a destra e a sinistra.
      const bin = Math.floor((i < n / 2 ? i : n - 1 - i) * 1.1) + 1;
      heights[i] += ((bins[bin] || 0) / 255 - heights[i]) * .35;
      const a = -Math.PI / 2 + ((i + .5) / n) * Math.PI * 2, r0 = size * .7, r1 = r0 + size * (.008 + heights[i] * .11);
      ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); ctx.lineTo(Math.cos(a) * r1, Math.sin(a) * r1);
    }
    ctx.stroke();
  }
  function drawTicks(rgb, alpha) {
    const second = new Date().getSeconds();
    ctx.lineCap = 'butt';
    for (let i = 0; i < 60; i++) {
      const a = -Math.PI / 2 + (i / 60) * Math.PI * 2, long = i % 5 === 0, now = i === second;
      ctx.globalAlpha = alpha * (now ? 1 : i < second ? .75 : .3);
      ctx.strokeStyle = i <= second ? `rgb(${rgb})` : `rgb(${DIM})`;
      ctx.lineWidth = now ? 3 : 1.2;
      const r1 = size * .895, r0 = r1 - size * (now ? .05 : long ? .035 : .02);
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); ctx.lineTo(Math.cos(a) * r1, Math.sin(a) * r1); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  // Un'azione riuscita si propaga dal nucleo; una fallita ha il colore dell'allarme.
  function drawPulses(dt) {
    pulses = pulses.filter((p) => (p.age += dt) < 1.1);
    for (const p of pulses) {
      const t = 1 - (1 - p.age / 1.1) ** 3;
      ctx.globalAlpha = 1 - p.age / 1.1; ctx.lineWidth = 2.5; ctx.strokeStyle = `rgb(${p.bad ? ALARM : AMBER})`;
      ctx.beginPath(); ctx.arc(0, 0, size * (.2 + .68 * t), 0, Math.PI * 2); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  const LABELS = { cpu: 'PROCESSORE', ram: 'MEMORIA', battery: 'BATTERIA' };
  function label(name, start, rgb) {
    if (size < 150) return;
    const px = Math.max(9, size * .042), r = size * .955 + px * .5;
    ctx.save();
    ctx.font = `600 ${px}px Bahnschrift, "Segoe UI", sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = `rgb(${rgb})`;
    // In basso le lettere si leggono al contrario: lì si scrive nell'altro verso.
    const text = `${LABELS[name]} ${Math.round(shown[name] * 100)}%`, flip = name === 'ram';
    const step = (px * .68) / r, first = start + (flip ? (text.length - 1) * step + .02 : .02);
    [...text].forEach((ch, i) => {
      ctx.save(); ctx.rotate(first + (flip ? -i : i) * step + Math.PI / 2); ctx.translate(0, -r);
      if (flip) ctx.rotate(Math.PI);
      ctx.fillText(ch, 0, 0); ctx.restore();
    });
    ctx.restore();
  }
  requestAnimationFrame(frame);
  return {
    spectrum(fn) { spectrum = fn; },
    pulse(bad) { if (!calm.matches) pulses.push({ age: 0, bad }); },
    mood(value) { mood = value; },
    level(fn) { level = fn; },
    gauges(values) { Object.assign(gauges, values); },
  };
}
