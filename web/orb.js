// Gli anelli di Jarvis, visti di fronte. Il cerchio centrale è la voce; i blocchetti attorno sono dati veri:
// a sinistra il processore, in alto a destra la memoria, in basso la batteria. Il righello segna i secondi.
// Gli anelli esterni girano piano a riposo, in fretta quando Jarvis lavora.
const JARVIS = [92, 232, 228], YOU = [120, 176, 255], ALARM = [255, 130, 102], DIM = [98, 146, 170], ICE = [112, 178, 204];
const MOODS = {
  offline: { color: DIM, spin: .02, base: .4 }, asleep: { color: DIM, spin: .05, base: .6 },
  waiting: { color: JARVIS, spin: .07, base: .7 }, ready: { color: JARVIS, spin: .14, base: .85 },
  thinking: { color: JARVIS, spin: 1.3, base: 1 }, listening: { color: YOU, spin: .16, base: 1 },
  speaking: { color: JARVIS, spin: .34, base: 1 }, confirm: { color: ALARM, spin: .04, base: 1 },
};
const QUIET = new Set(['offline', 'asleep', 'waiting', 'ready']);
const rad = (deg) => (deg * Math.PI) / 180;

export function createOrb(canvas, dial) {
  const ctx = canvas.getContext('2d');
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const gauges = { cpu: 0, ram: 0, battery: 0 }, shown = { cpu: 0, ram: 0, battery: 0 };
  let mood = 'offline', level = () => 0, spectrum = () => [], pulses = [], born = 0, size = 0, w = 0, h = 0, cx = 0, cy = 0;
  let links = () => [], spokes = 0, label = '', faded = 0, near = false, flow = 0;
  let color = [...DIM], spin = .05, base = .4, loud = 0, angle = 0, last = 0, tint = '', cold = '';
  const heights = new Float32Array(90);

  // La tela copre tutta la finestra; il posto degli anelli lo decide la pagina, con il pulsante rotondo dial.
  const watch = new ResizeObserver(() => {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const box = canvas.getBoundingClientRect(), d = dial.getBoundingClientRect();
    cx = d.left + d.width / 2 - box.left; cy = d.top + d.height / 2 - box.top;
    size = Math.max(0, d.width / 2 - 8);
  });
  watch.observe(canvas); watch.observe(dial);
  dial.addEventListener('pointerenter', () => { near = true; }); dial.addEventListener('pointerleave', () => { near = false; });

  // Raggi e spessori sono frazioni del raggio esterno, angoli in gradi: 0 a destra, poi in senso orario.
  const px = (v) => Math.max(1, v * size);
  function arc(r, from, to, width, alpha, rgb = cold) {
    ctx.strokeStyle = `rgba(${rgb},${alpha * base})`; ctx.lineWidth = px(width);
    ctx.beginPath(); ctx.arc(0, 0, r * size, rad(from), rad(to)); ctx.stroke();
  }
  function dots(r, from, to, step, dot, alpha) {
    ctx.fillStyle = `rgba(${cold},${alpha * base})`;
    for (let a = from; a <= to; a += step) {
      ctx.beginPath(); ctx.arc(Math.cos(rad(a)) * r * size, Math.sin(rad(a)) * r * size, Math.max(.7, dot * size), 0, 7); ctx.fill();
    }
  }
  function blocks(count, from, to, r, long, wide, paint) {
    for (let i = 0; i < count; i++) {
      ctx.save(); ctx.rotate(rad(from + ((to - from) * i) / (count - 1)));
      ctx.beginPath(); ctx.roundRect((r - long / 2) * size, (-wide / 2) * size, long * size, wide * size, wide * size * .2);
      paint(i); ctx.restore();
    }
  }
  function layer(speed, alpha, draw) {
    if (!alpha) return;
    ctx.save(); ctx.globalAlpha = alpha; ctx.rotate(angle * speed); draw(); ctx.restore();
  }

  function outer() {
    arc(1, 0, 360, .004, .4);
    arc(.996, -42, 101, .028, 1);
    arc(.99, -98, -86, .034, .8); arc(.99, -144, -133, .032, .6);
    for (const a of [-63, -58, -53]) arc(.985, a, a + 4, .04, .95);
  }
  function second() {
    arc(.895, 124, 230, .005, .6); arc(.895, -69, -38, .005, .5); arc(.895, 60, 96, .003, .3);
    dots(.835, 140, 222, 4.5, .004, .5); dots(.89, -95, -80, 2.6, .005, .7); dots(.93, 98, 122, 4, .005, .5);
  }
  function squares() {
    for (let i = 0; i < 11; i++) {
      const s = (.032 - i * .0018) * size, lit = Math.min(1, .85 - i * .065 + loud * .9);
      ctx.save(); ctx.rotate(rad(21 + i * 5)); ctx.fillStyle = `rgba(${cold},${lit * base})`;
      ctx.fillRect(.84 * size - s / 2, -s / 2, s, s); ctx.restore();
    }
  }
  function third() {
    arc(.76, 0, 360, .022, .16);
    arc(.755, -97, -69, .044, .6); arc(.76, 114, 145, .046, .5); arc(.76, 118, 134, .02, .5);
    arc(.77, -9, 11, .008, .9); arc(.77, 168, 190, .006, .7);
  }
  function fourth() {
    arc(.635, 0, 360, .004, .35);
    for (const a of [-24, 157]) arc(.635, a, a + 32, .014, .9);
    arc(.635, 76, 105, .014, .9);
  }
  // La cornice spezzata in alto: sta ferma, regge gli strumenti.
  function frameLine() {
    const at = (r, a) => [Math.cos(rad(a)) * r * size, Math.sin(rad(a)) * r * size];
    ctx.strokeStyle = `rgba(${tint},${.75 * base})`; ctx.lineWidth = px(.006); ctx.lineJoin = 'miter';
    ctx.beginPath(); ctx.moveTo(...at(.675, -129)); ctx.arc(0, 0, .7 * size, rad(-122), rad(-44)); ctx.lineTo(...at(.665, -35));
    ctx.moveTo(...at(.675, -129)); ctx.lineTo(...at(.645, -124)); ctx.arc(0, 0, .645 * size, rad(-122), rad(-108));
    ctx.lineTo(...at(.67, -105)); ctx.arc(0, 0, .67 * size, rad(-104), rad(-84)); ctx.stroke();
    dots(.67, -80, -48, 4, .007, .9);
  }
  function data() {
    const fill = (name, count, i) => shown[name] * count - i;   // quanto è pieno il blocchetto i
    const danger = { cpu: shown.cpu > .9, ram: shown.ram > .9, battery: shown.battery > 0 && shown.battery < .2 };
    const paint = (name, count, off) => (i) => {
      const on = Math.max(0, Math.min(1, fill(name, count, i))), rgb = danger[name] ? ALARM.join() : tint;
      ctx.fillStyle = `rgba(${rgb},${(.1 + on * .85) * base})`; ctx.fill();
      if (off) { ctx.strokeStyle = `rgba(${rgb},${(.45 + on * .5) * base})`; ctx.lineWidth = px(.005); ctx.stroke(); }
    };
    blocks(18, 153, 219, .545, .05, .025, paint('cpu', 18, false));
    blocks(17, -90, 9, .553, .055, .034, paint('ram', 17, true));
    blocks(13, 137, 67, .553, .036, .032, paint('battery', 13, true));
  }
  function ruler() {
    const second = new Date().getSeconds();
    for (let i = 0; i < 180; i++) {
      const whole = i % 3 === 0, five = i % 15 === 0, past = i / 3 <= second, now = i === second * 3;
      const r0 = .47, r1 = r0 + (now ? .04 : five ? .034 : whole ? .022 : .014), a = rad(i * 2 - 90);
      ctx.strokeStyle = `rgba(${now || past ? tint : cold},${(now ? 1 : past ? .8 : .4) * base})`; ctx.lineWidth = now ? px(.012) : Math.max(.7, size * .004);
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * r0 * size, Math.sin(a) * r0 * size); ctx.lineTo(Math.cos(a) * r1 * size, Math.sin(a) * r1 * size); ctx.stroke();
    }
  }
  function core() {
    const r = .4 * size, glow = ctx.createRadialGradient(0, 0, r * .72, 0, 0, r * 1.45);
    glow.addColorStop(0, `rgba(${tint},0)`); glow.addColorStop(.38, `rgba(${tint},${(.17 + loud * .4) * base})`); glow.addColorStop(1, `rgba(${tint},0)`);
    ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(0, 0, r * 1.45, 0, 7); ctx.fill();
    // La voce gonfia il cerchio dove suonano le sue frequenze: bassi in alto, acuti in basso, uguale ai due lati.
    const bins = spectrum(), n = heights.length;
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const bin = Math.floor((i < n / 2 ? i : n - 1 - i) * 1.3) + 1;
      heights[i] += ((bins[bin] || 0) / 255 - heights[i]) * .35;
    }
    for (let i = 0; i <= n; i++) {
      const a = rad((i / n) * 360 - 90), out = r + size * (.008 + heights[i % n] * .055);
      ctx.lineTo(Math.cos(a) * out, Math.sin(a) * out);
    }
    ctx.arc(0, 0, r - px(.008), rad(270), rad(-90), true);
    ctx.fillStyle = `rgba(${tint},${base})`; ctx.fill('evenodd');
    ctx.save(); ctx.rotate(-angle * .6);
    for (const [a, b] of [[-62, 14], [40, 66], [96, 124], [160, 206], [226, 258]]) arc(.403, a, b, .024 + loud * .012, .95, tint);
    ctx.restore();
    arc(.403, 0, 360, .006, .8, '225,255,252');
  }
  function name() {
    const text = label || 'J.A.R.V.I.S', px = size * .098;
    ctx.font = `600 ${px}px Bahnschrift, "Segoe UI", sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = `rgba(${mood === 'confirm' ? tint : '172,212,232'},${.35 + base * .6})`;
    ctx.fillText(text, 0, size * .006);
  }
  // Un'azione riuscita si propaga dal centro; una fallita ha il colore dell'allarme.
  function drawPulses(dt) {
    pulses = pulses.filter((p) => (p.age += dt) < 1.1);
    for (const p of pulses) {
      const t = 1 - (1 - p.age / 1.1) ** 3;
      ctx.globalAlpha = 1 - p.age / 1.1; ctx.lineWidth = 2.5; ctx.strokeStyle = `rgb(${p.bad ? ALARM : JARVIS})`;
      ctx.beginPath(); ctx.arc(0, 0, size * (.42 + .58 * t), 0, 7); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  // Un filo sottile lega ogni pannello agli anelli, con un punto di luce che lo percorre.
  function drawLinks() {
    const box = canvas.getBoundingClientRect();
    for (const p of links()) {
      const toRight = (p.left + p.right) / 2 > box.left + cx, ex = (toRight ? p.left : p.right) - box.left - cx, ey = p.y - box.top - cy;
      if (Math.hypot(ex, ey) < size * 1.02 || (toRight ? ex < 0 : ex > 0)) continue;
      const bend = ex - (toRight ? 1 : -1) * 16, a = Math.atan2(ey, bend), sx = Math.cos(a) * size * 1.01, sy = Math.sin(a) * size * 1.01;
      ctx.strokeStyle = `rgba(${tint},${.5 * base})`; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(bend, ey); ctx.lineTo(ex, ey); ctx.stroke();
      ctx.fillStyle = `rgba(${tint},${base})`;
      ctx.beginPath(); ctx.arc(sx, sy, 3.2, 0, 7); ctx.fill(); ctx.fillRect(ex - 2.5, ey - 2.5, 5, 5);
      if (calm.matches) continue;
      const t = (flow + Math.abs(ey) / 400) % 1;
      ctx.beginPath(); ctx.arc(sx + (bend - sx) * t, sy + (ey - sy) * t, 2, 0, 7); ctx.fill();
    }
  }
  function drawSpokes() {
    ctx.strokeStyle = `rgba(${tint},${.55 * faded})`; ctx.lineWidth = 1.2;
    for (let i = 0; i < spokes; i++) {
      const a = (i / spokes) * 2 * Math.PI - Math.PI / 2;
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * size * .45, Math.sin(a) * size * .45); ctx.lineTo(Math.cos(a) * size * .66, Math.sin(a) * size * .66); ctx.stroke();
    }
  }

  function frame(now) {
    requestAnimationFrame(frame);
    // A riposo bastano 30 immagini al secondo: la finestra resta aperta tutto il giorno.
    if (QUIET.has(mood) && !pulses.length && now - last < 30) return;
    const dt = Math.min((now - last) / 1000, .1); last = now;
    born ||= now;
    // All'apertura gli anelli si accendono dal centro verso l'esterno.
    const age = calm.matches ? 9 : (now - born) / 1000, wake = (from) => Math.min(1, Math.max(0, (age - from) / .6));
    const m = MOODS[mood], ease = 1 - Math.exp(-dt * 6);
    color = color.map((c, i) => c + (m.color[i] - c) * ease);
    spin += ((calm.matches ? 0 : m.spin) - spin) * ease;
    base += (Math.min(1, m.base + (near ? .2 : 0)) - base) * ease;
    faded += ((spokes ? 1 : 0) - faded) * (1 - Math.exp(-dt * 12)); flow = (flow + dt * .35) % 1;
    loud += (Math.min(1, level() * 3.2) - loud) * (1 - Math.exp(-dt * 16));
    angle += spin * dt;
    for (const k in shown) shown[k] += (gauges[k] - shown[k]) * ease;
    ctx.clearRect(0, 0, w, h);
    if (size < 40) return;
    tint = color.map(Math.round).join();
    cold = color.map((c, i) => Math.round(c * .45 + (mood === 'confirm' ? c : ICE[i]) * .55)).join();
    ctx.save(); ctx.translate(cx, cy);
    const rest = 1 - faded * .82;       // col menu aperto gli anelli interni lasciano il posto alle voci
    layer(0, wake(0), core); layer(0, wake(0), name);
    layer(0, wake(.25) * rest, ruler); layer(0, wake(.4) * rest, data);
    layer(-.5, wake(.55) * rest, fourth); layer(0, wake(.6) * rest, frameLine);
    layer(.7, wake(.75) * rest, third); layer(-.9, wake(.9) * rest, squares);
    layer(-.35, wake(.95) * rest, second); layer(1, wake(1.1), outer);
    if (faded > .02) drawSpokes();
    drawLinks();
    drawPulses(dt);
    ctx.restore();
  }
  requestAnimationFrame(frame);
  return {
    spectrum(fn) { spectrum = fn; },
    pulse(bad) { if (!calm.matches) pulses.push({ age: 0, bad }); },
    links(fn) { links = fn; },
    menu(count, text) { spokes = count; label = text; },
    mood(value) { mood = value; },
    level(fn) { level = fn; },
    gauges(values) { Object.assign(gauges, values); },
  };
}
