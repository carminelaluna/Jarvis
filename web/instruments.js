// La colonna degli strumenti: ora, meteo, andamenti dell'ultimo minuto, disco e prossimo promemoria.
const $ = (s) => document.querySelector(s);
const KEEP = 60;
const history = { cpu: [], ram: [], down: [], up: [] };
let before = null;

const cells = Array.from({ length: 20 }, () => document.createElement('i'));
$('#cells').append(...cells);

const seconds = document.createElement('small');
const hours = document.createTextNode('');
$('#time').append(hours, seconds);
const two = (n) => String(n).padStart(2, '0');
function clock() {
  const now = new Date();
  hours.data = `${two(now.getHours())}:${two(now.getMinutes())}`; seconds.textContent = two(now.getSeconds());
  const day = now.toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' });
  if ($('#date').textContent !== day) $('#date').textContent = day;
  setTimeout(clock, 1000 - now.getMilliseconds());
}
clock();

function speed(bytes) {
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1).replace('.', ',')} MB/s`;
  return `${Math.round(bytes / 1000)} kB/s`;
}

function draw(name, lines, top) {
  const canvas = $(`[data-trace=${name}] canvas`), w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w) return;
  const dpr = Math.min(devicePixelRatio || 1, 2), ctx = canvas.getContext('2d');
  canvas.width = w * dpr; canvas.height = h * dpr; ctx.scale(dpr, dpr);
  for (const { values, color, fill } of lines) {
    const x = (i) => w - 3 - (values.length - 1 - i) * ((w - 3) / (KEEP - 1)), y = (v) => h - 2 - (Math.min(v, top) / top) * (h - 6);
    ctx.beginPath(); values.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.lineJoin = 'round'; ctx.stroke();
    if (fill) { ctx.lineTo(w - 3, h); ctx.lineTo(x(0), h); ctx.globalAlpha = .16; ctx.fillStyle = color; ctx.fill(); ctx.globalAlpha = 1; }
    ctx.beginPath(); ctx.arc(w - 3, y(values.at(-1)), 2.5, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
  }
}

export function instruments(m) {
  const now = performance.now(), keep = (k, v) => { history[k].push(v); if (history[k].length > KEEP) history[k].shift(); };
  keep('cpu', m.cpu); keep('ram', m.ram);
  // Windows dà i byte totali dall'accensione: la velocità è la differenza dal secondo prima.
  if (before) {
    const dt = Math.max(.2, (now - before.at) / 1000);
    keep('down', Math.max(0, m.down - before.down) / dt); keep('up', Math.max(0, m.up - before.up) / dt);
  }
  before = { at: now, down: m.down, up: m.up };

  const css = getComputedStyle(document.documentElement), glow = css.getPropertyValue('--glow'), blue = css.getPropertyValue('--you');
  $('[data-trace=cpu] b').textContent = `${Math.round(m.cpu)}%`;
  $('[data-trace=ram] b').textContent = `${Math.round(m.ram)}%`;
  draw('cpu', [{ values: history.cpu, color: glow, fill: true }], 100);
  draw('ram', [{ values: history.ram, color: glow, fill: true }], 100);
  if (history.down.length) {
    const down = history.down.at(-1), up = history.up.at(-1);
    $('[data-trace=net] b').textContent = `↓ ${speed(down)}  ↑ ${speed(up)}`;
    draw('net', [{ values: history.down, color: glow, fill: true }, { values: history.up, color: blue }],
      Math.max(50_000, ...history.down, ...history.up));
  }
  $('#disk').textContent = `${Math.round(m.disk)}% pieno`;
  cells.forEach((c, i) => c.classList.toggle('full', i < Math.round(m.disk / 5)));

  $('#next').hidden = !m.reminder;
  if (m.reminder) {
    const left = Math.max(0, Math.round((new Date(m.reminder.at) - Date.now()) / 1000));
    const d = Math.floor(left / 86400), h = Math.floor(left / 3600) % 24, min = Math.floor(left / 60) % 60;
    $('#next-text').textContent = m.reminder.text;
    $('#next-in').textContent = d ? `fra ${d} g ${h} h` : h ? `fra ${h} h ${two(min)} min` : `fra ${two(min)}:${two(left % 60)}`;
  }
}

const CLOUD = '<path d="M14 33h21a7 7 0 0 0 1-13.9A10.5 10.5 0 0 0 16 20a6.7 6.7 0 0 0-2 13z"/>';
const SUN = '<circle cx="24" cy="24" r="8"/><path d="M24 7v4M24 37v4M7 24h4M37 24h4M12 12l3 3M33 33l3 3M36 12l-3 3M15 33l-3 3"/>';
const ICONS = [
  [[0, 1], SUN], [[2, 3], CLOUD], [[45, 48], '<path d="M8 17h32M12 24h24M8 31h32"/>'],
  [[71, 73, 75, 77, 85, 86], `${CLOUD}<path class="cool" d="M16 39v.1M24 41v.1M32 39v.1"/>`],
  [[95, 96, 99], `${CLOUD}<path d="M25 34l-4 6h6l-4 6"/>`],
];
const RAIN = `${CLOUD}<path class="cool" d="M17 38l-2 5M25 38l-2 5M33 38l-2 5"/>`;

export const weatherIcon = (code) => (ICONS.find(([codes]) => codes.includes(code)) || [0, RAIN])[1];

export function showWeather(m) {
  $('#sky').hidden = !m.city;
  if (!m.city) return;
  $('#sky svg').innerHTML = m.error ? '' : weatherIcon(m.code);
  $('#sky-temp').textContent = m.error ? '' : `${Math.round(m.temp)}°`;
  $('#sky-text').textContent = m.error ? 'Meteo non disponibile' : m.text;
  $('#sky-more').textContent = m.error ? m.city : `${m.city}, ${Math.round(m.min)}°/${Math.round(m.max)}°`;
}
