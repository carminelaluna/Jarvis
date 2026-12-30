// I pannelli: Jarvis li apre a voce, i pulsanti in alto fanno la stessa cosa. Il contenuto arriva dal programma.
import { weatherIcon } from './instruments.js';
import { createMask } from './mask.js';

const NAMES = [['agenda', 'Promemoria'], ['note', 'Note'], ['meteo', 'Meteo'], ['notizie', 'Notizie'], ['mappa', 'Mappa'],
  ['musica', 'Musica'], ['file', 'File'], ['finestre', 'Finestre'], ['programmi', 'Programmi'], ['dischi', 'Dischi'],
  ['routine', 'Routine'], ['appunti', 'Appunti']];

// Tutto passa da textContent: titoli di notizie, file e finestre non possono diventare codice.
function el(tag, props = {}, ...children) {
  const { cls, ...rest } = props, node = document.createElement(tag);
  if (cls) node.className = cls;
  for (const [k, v] of Object.entries(rest)) k.startsWith('aria') || k === 'role' ? node.setAttribute(k, v) : node[k] = v;
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const button = (text, onclick, props = {}) => el('button', { type: 'button', cls: 'quiet', onclick, ...props }, text);
const empty = (text) => el('p', { cls: 'fine' }, text);
const list = (items, row, none) => items.length ? el('ul', { cls: 'rows' }, ...items.map((i) => el('li', {}, ...[row(i)].flat()))) : empty(none);
const bar = (percent, label) => {
  const cells = el('div', { cls: 'cells', role: 'img', 'aria-label': label });
  for (let i = 0; i < 20; i++) cells.append(el('i', { cls: i < Math.round(percent / 5) ? 'full' : '' }));
  return cells;
};
const day = (d, today = 'oggi') => {
  const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
  return diff === 0 ? today : diff === 1 ? 'domani' : diff === -1 ? 'ieri' : new Date(d).toLocaleDateString('it-IT', { weekday: 'short', day: 'numeric', month: 'short' });
};
const time = (d) => new Date(d).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });
const minutes = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

// Dove la persona ha trascinato i pannelli: in frazioni della finestra, così vale a ogni misura.
const places = JSON.parse(localStorage.getItem('places') || '{}');
const keepPlaces = () => localStorage.setItem('places', JSON.stringify(places));

const EVERY = { day: ', ogni giorno', weekdays: ', dal lunedì al venerdì', week: ', ogni settimana', month: ', ogni mese' };
export function createPanels(send, changed) {
  const deck = document.querySelector('#deck'), [left, right] = deck.children, open = new Map();
  const calm = matchMedia('(prefers-reduced-motion: reduce)'), narrow = matchMedia('(max-width: 1040px)');
  const use = (tool, args) => send({ type: 'use', tool, args });
  const show = (name, about = '', big = false) => send({ type: 'panel', name, on: true, about, big });
  const close = (name) => send({ type: 'panel', name, on: false });

  const ask = (label, placeholder, run) => {
    const input = el('input', { placeholder, maxLength: 200, 'aria-label': label });
    return el('form', { cls: 'ask', autocomplete: 'off', onsubmit: (e) => { e.preventDefault(); if (run(input.value.trim()) !== false) input.value = ''; } },
      input, el('button', { cls: 'quiet', type: 'submit' }, label));
  };
  const FORMS = {
    note: () => ask('Aggiungi', 'Una cosa da fare', (text) => text ? use('notes', { action: 'add', kind: 'todo', text }) : false),
    file: () => ask('Cerca', 'Nome del file', (text) => show('file', text, open.get('file').big)),
    mappa: () => ask('Mostra', 'Un luogo o un indirizzo', (text) => text ? show('mappa', text, open.get('mappa').big) : false),
    notizie: () => el('div', { cls: 'chips' }, ...[['', 'Prime'], ['mondo', 'Mondo'], ['economia', 'Economia'], ['sport', 'Sport'], ['tecnologia', 'Tecnologia'], ['cultura', 'Cultura']]
      .map(([about, text]) => button(text, () => show('notizie', about, open.get('notizie').big)))),
  };
  const DRAW = {
    app: createMask({ el, button, bar, minutes, send }),
    agenda: (d) => el('div', { cls: 'stack' }, list(d.items, (r) => [el('span', { cls: 'main' }, r.text), el('span', { cls: 'fine' }, `${day(r.at)}, ${time(r.at)}${EVERY[r.every] || ''}`),
      button('Togli', () => use('reminder', { action: 'cancel', id: r.id }), { 'aria-label': `Togli ${r.text}` })], 'Nessun promemoria. Di’ «ricordami di…» oppure «timer di dieci minuti».'),
      d.watching.length ? el('div', {}, el('p', { cls: 'fine' }, 'Ti avviso'), list(d.watching, (w) => [el('span', { cls: 'main' }, w.label),
        button('Smetti', () => use('watch', { action: 'cancel', id: w.id }), { 'aria-label': `Non avvisarmi ${w.label}` })])) : null),
    routine: (d) => list(d.items, (r) => [el('div', { cls: 'main' }, el('b', {}, r.name), el('p', { cls: 'fine' }, r.steps.join(', '))),
      button('Avvia', () => use('routine', { action: 'run', name: r.name }), { 'aria-label': `Avvia ${r.name}` }),
      button('Togli', () => use('routine', { action: 'remove', name: r.name }), { 'aria-label': `Togli ${r.name}` })],
      'Ancora nessuna. Di’ per esempio «crea la modalità lavoro: apri Word e Spotify e metti il volume al 30».'),
    appunti: (d) => !d.on ? el('div', { cls: 'stack' }, empty('Tiene gli ultimi testi copiati finché Jarvis è aperto. Non conserva quello che i gestori di password segnano come riservato.'),
      button('Accendi', () => use('preference', { name: 'clipboard', on: true })))
      : list(d.items, (c) => [button(c.text, () => use('clipboard', { action: 'copy', id: c.id }), { cls: 'link clip', title: 'Copia di nuovo' }), el('span', { cls: 'fine' }, time(c.at))], 'Ancora niente. Copia un testo e lo ritrovi qui.'),
    note: (d) => list(d.items, (n) => [
      n.kind === 'todo' ? el('input', { type: 'checkbox', checked: n.done, onchange: () => use('notes', { action: n.done ? 'reopen' : 'done', id: n.id }), 'aria-label': `Fatta: ${n.text}` }) : null,
      el('span', { cls: n.done ? 'main done' : 'main' }, n.text),
      button('Togli', () => use('notes', { action: 'remove', id: n.id }), { 'aria-label': `Togli ${n.text}` })], 'Ancora niente. Scrivi qui sotto, o di’ «aggiungi il latte alle cose da fare».'),
    meteo(d) {
      const low = Math.min(...d.days.map((x) => x.min)), high = Math.max(...d.days.map((x) => x.max)), span = Math.max(1, high - low);
      return el('div', {}, el('p', { cls: 'fine' }, d.place), el('ul', { cls: 'days' }, ...d.days.map((x) => {
        const range = el('i'); range.style.left = `${(x.min - low) / span * 100}%`; range.style.right = `${(high - x.max) / span * 100}%`;
        const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        icon.setAttribute('viewBox', '0 0 48 48'); icon.setAttribute('role', 'img'); icon.setAttribute('aria-label', x.text); icon.innerHTML = weatherIcon(x.code);
        return el('li', { title: x.text }, el('span', {}, day(`${x.day}T12:00`)), icon, el('span', { cls: 'cool' }, x.rain ? `${x.rain}%` : ''),
          el('span', { cls: 'num fine' }, `${Math.round(x.min)}°`), el('span', { cls: 'range' }, range), el('span', { cls: 'num' }, `${Math.round(x.max)}°`));
      })));
    },
    programmi: (d) => el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Programma'), el('th', {}, 'Processore'), el('th', {}, 'Memoria'))),
      el('tbody', {}, ...d.items.map((p) => el('tr', {}, el('td', {}, p.name), el('td', {}, `${Math.round(p.cpu)}%`), el('td', {}, p.mb >= 1000 ? `${(p.mb / 1000).toFixed(1).replace('.', ',')} GB` : `${p.mb} MB`))))),
    finestre: (d) => list(d.items, (title) => [button(title, () => use('windows', { action: 'focus', title }), { cls: 'link', title: 'Porta davanti' }),
      button('Chiudi', () => use('windows', { action: 'close', title }), { 'aria-label': `Chiudi ${title}` })], 'Nessuna finestra aperta.'),
    dischi: (d) => el('div', { cls: 'stack' }, ...d.items.map((x) => el('div', {}, el('p', { cls: 'pair' }, el('b', {}, x.name), el('span', { cls: 'fine' }, `${x.free} GB liberi su ${x.total}`)), bar(x.percent, `${Math.round(x.percent)}% pieno`))),
      el('p', { cls: 'pair' }, el('b', {}, 'Rete'), el('span', { cls: 'fine' }, `↓ ${d.down} GB  ↑ ${d.up} GB`.replaceAll('.', ',')))),
    musica(d) {
      const keys = el('div', { cls: 'chips' }, button('Precedente', () => use('media', { action: 'previous' })), button(d.playing ? 'Pausa' : 'Riproduci', () => use('media', { action: 'play_pause' })),
        button('Successivo', () => use('media', { action: 'next' })));
      const level = d.volume === null ? null : el('div', { cls: 'pair' }, el('span', { cls: 'fine' }, `Volume ${d.volume}%`), el('span', { cls: 'chips' },
        button('−', () => use('volume', { action: 'down' }), { 'aria-label': 'Abbassa il volume' }), button('+', () => use('volume', { action: 'up' }), { 'aria-label': 'Alza il volume' })));
      if (!d.title) return el('div', { cls: 'stack' }, empty('Non c’è niente in riproduzione. Avvia Spotify, YouTube o un altro lettore.'), level);
      return el('div', { cls: 'stack' }, el('div', {}, el('p', { cls: 'track' }, d.title), el('p', { cls: 'fine' }, d.artist || '')),
        d.len > 0 ? el('div', {}, bar(d.pos / d.len * 100, 'Avanzamento'), el('p', { cls: 'pair fine' }, el('span', {}, minutes(d.pos)), el('span', {}, minutes(d.len)))) : null, keys, level);
    },
    file: (d) => list(d.items, (f) => [button(f.name, () => use('open_file', { path: f.path }), { cls: 'link', title: f.path }), el('span', { cls: 'fine' }, `${f.folder}, ${day(f.at)}`)], 'Nessun file con questo nome.'),
    notizie: (d) => el('div', {}, list(d.items, (n) => button(n.title, () => use('open_website', { url: n.url }), { cls: 'link' }), 'Nessuna notizia.'), el('p', { cls: 'fine' }, `Fonte: ${d.source}`)),
    mappa(d) {
      const src = `https://www.openstreetmap.org/export/embed.html?bbox=${d.box.join('%2C')}&layer=mapnik&marker=${d.lat}%2C${d.lon}`;
      const map = el('iframe', { src, title: `Mappa: ${d.place}` }); map.setAttribute('sandbox', 'allow-scripts allow-same-origin');
      return el('div', { cls: 'map' }, el('p', { cls: 'fine' }, d.place), map);
    },
  };

  // Sposta un pannello trascinandone il titolo; da lì in poi si riapre dove è stato lasciato.
  function movable(name, box, header) {
    header.onpointerdown = (e) => {
      if (e.button || e.target.closest('button') || box.classList.contains('big') || narrow.matches) return;
      const area = deck.getBoundingClientRect(), from = box.getBoundingClientRect(), dx = e.clientX - from.left, dy = e.clientY - from.top;
      let moved = false;
      header.setPointerCapture(e.pointerId);
      header.onpointermove = (m) => {
        if (!moved && Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < 5) return;
        moved = true; box.classList.add('dragging');
        const clamp = (v, max) => Math.min(Math.max(0, v), Math.max(0, max));
        places[name] = { x: clamp(m.clientX - area.left - dx, area.width - from.width) / area.width,
          y: clamp(m.clientY - area.top - dy, area.height - 60) / area.height, w: from.width / area.width };
        place(name, box);
      };
      header.onpointerup = header.onpointercancel = () => {
        header.onpointermove = header.onpointerup = header.onpointercancel = null; box.classList.remove('dragging');
        if (moved) { keepPlaces(); refresh(); } else if (box.classList.contains('folded')) unfold(name);
      };
    };
  }
  function place(name, box) {
    const p = places[name];
    box.classList.toggle('free', !!p);
    Object.assign(box.style, p ? { left: `${p.x * 100}%`, top: `${p.y * 100}%`, width: `${p.w * 100}%`, maxHeight: `${(1 - p.y) * 100}%` } : { left: '', top: '', width: '', maxHeight: '' });
  }
  function unfold(name) { const v = open.get(name); open.delete(name); open.set(name, v); refresh(); }

  function build(name, title) {
    const box = el('section', { cls: 'panel', 'aria-label': title }), body = el('div', { cls: 'body' });
    const grow = button('', () => { const v = open.get(name); if (box.classList.contains('folded')) unfold(name); else show(name, v.arg, !v.big); });
    const header = el('header', {}, el('h2', {}, title), grow, button('×', () => close(name), { title: 'Chiudi', 'aria-label': `Chiudi ${title}` }));
    box.append(header, body);
    if (FORMS[name]) box.append(FORMS[name]());
    box.dataset.name = name;
    place(name, box); movable(name, box, header);
    const count = (col) => col.querySelectorAll('.panel:not(.free)').length;
    (count(right) <= count(left) ? right : left).append(box);
    if (!calm.matches) box.animate([{ opacity: 0, transform: 'scale(.86)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
    return { box, body, grow };
  }
  function refresh() {
    document.body.classList.toggle('with-panels', open.size > 0); deck.hidden = !open.size;
    // Se una colonna è piena i pannelli più vecchi si riducono al titolo; un clic li riapre.
    const room = Math.max(1, Math.floor(deck.clientHeight / 190)), newest = [...open.values()].reverse();
    for (const [col, side] of [[left, 'left-busy'], [right, 'right-busy']]) {
      const mine = newest.filter((v) => v.box.parentNode === col && !places[v.box.dataset.name]);
      document.body.classList.toggle(side, mine.length > 0);
      mine.forEach((v, i) => v.box.classList.toggle('folded', i >= room && !v.big && !narrow.matches));
    }
    for (const [name, v] of open) {
      if (places[name]) v.box.classList.remove('folded');
      const [sign, text] = v.box.classList.contains('folded') ? ['+', 'Apri'] : v.big ? ['−', 'Riduci'] : ['□', 'Ingrandisci'];
      v.grow.textContent = sign; v.grow.title = text; v.grow.setAttribute('aria-label', `${text} ${v.box.getAttribute('aria-label')}`);
    }
    changed();
  }
  addEventListener('resize', refresh);

  return {
    panel(m) {
      let v = open.get(m.name);
      const isNew = !v;
      if (isNew) { v = build(m.name, m.title); open.set(m.name, v); }
      const grew = m.big && !v.big;
      Object.assign(v, { arg: m.arg, big: m.big });
      v.box.classList.toggle('big', m.big);
      const key = JSON.stringify([m.data, m.error]);
      if (m.name === 'app' && m.arg) { v.box.querySelector('h2').textContent = m.arg; v.box.setAttribute('aria-label', m.arg); }
      if (key !== v.key) {
        const field = document.activeElement, from = field?.selectionStart, to = field?.selectionEnd;
        const at = [...v.body.querySelectorAll('button, input, textarea')].indexOf(field), top = v.body.scrollTop;
        v.body.replaceChildren(m.error ? el('p', { cls: 'bad' }, m.error) : m.data ? DRAW[m.name](m.data) : empty('Un momento'));
        v.key = key; v.body.scrollTop = top;
        const again = at >= 0 ? v.body.querySelectorAll('button, input, textarea')[at] : null;
        again?.focus({ preventScroll: true });
        if (again && from != null && again.tagName === field.tagName && again.setSelectionRange && again.type !== 'checkbox') again.setSelectionRange(from, to);
      }
      if (grew) { open.delete(m.name); open.set(m.name, v); }
      if (isNew || grew || v.wasBig !== m.big) refresh();
      v.wasBig = m.big;
      if (isNew || grew) v.box.scrollIntoView({ block: 'nearest' });
    },
    closed(name) {
      const box = open.get(name)?.box;
      open.delete(name); box?.remove(); refresh();
    },
    items: () => NAMES.map(([name, text]) => ({ text, on: open.has(name), run: () => open.has(name) ? close(name) : show(name) })),
    show,
    sent(ok) { DRAW.app.sent(ok); const v = open.get('app'); if (v) v.key = ''; },
    tidy() { for (const k of Object.keys(places)) delete places[k]; keepPlaces(); for (const [name, v] of open) place(name, v.box); refresh(); },
    // Il punto di ogni pannello più vicino agli anelli, per le linee che li collegano.
    links() {
      return narrow.matches ? [] : [...open.values()].filter((v) => !v.big).map((v) => {
        const r = v.box.getBoundingClientRect();
        return { left: r.left, right: r.right, y: r.top + 22 };
      });
    },
    reset() { for (const v of open.values()) v.box.remove(); open.clear(); refresh(); },
  };
}
