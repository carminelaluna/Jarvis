// La maschera di un'app: comandi e testi veri, disegnati da Jarvis. L'app lavora ridotta a icona.
const ICONS = [
  '<path d="M4 8h4l9 12h5M4 20h4l2.5-3.300M14.500 11.300 17 8h5M19 5l3 3-3 3M19 17l3 3-3 3"/>',
  '<path d="M7 6v14M20 6v14L9 13z"/>', '<path d="M8 5v16l13-8z"/>', '<path d="M19 6v14M6 6v14l11-7z"/>',
  '<path d="M5 12V9a2 2 0 0 1 2-2h13M17 4l3 3-3 3M21 14v3a2 2 0 0 1-2 2H6M9 22l-3-3 3-3"/>'];
const PAUSE = '<path d="M9 5v16M17 5v16"/>';

function icon(paths) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 26 26'); svg.setAttribute('aria-hidden', 'true'); svg.innerHTML = paths;
  return svg;
}

export function createMask({ el, button, bar, minutes, send }) {
  const drafts = new Map(), cover = new Image();   // le bozze sopravvivono agli aggiornamenti dell'app
  cover.alt = '';
  const act = (what, id, text, was) => send({ type: 'mask', do: what, id, text, was });
  const top = (d) => el('div', { cls: 'mask-top' }, el('p', { cls: 'fine' }, 'L’app vera lavora sullo sfondo'), button('Mostra l’app vera', () => act('real')));
  const writer = (id, value, props, run, go) => {
    const { lines, ...rest } = props;
    const input = el(lines ? 'textarea' : 'input', { value: drafts.get(id)?.text ?? value, ...rest });
    input.oninput = () => drafts.set(id, { text: input.value, was: drafts.get(id)?.was ?? value });
    return el('form', { cls: lines ? 'ask lines' : 'ask', autocomplete: 'off', onsubmit: (e) => { e.preventDefault(); const was = drafts.get(id)?.was ?? value; drafts.delete(id); run(input.value, was); } }, input, el('button', { cls: 'quiet', type: 'submit' }, go));
  };

  function spotify(d) {
    const now = d.now;
    if (now.cover && cover.src !== now.cover) cover.src = now.cover;
    const keys = el('div', { cls: 'keys' }, ...d.keys.map((k, i) => {
      const b = button('', () => act('press', k.id), { cls: i === 2 ? 'key main' : 'key', disabled: !k.enabled, title: k.label, 'aria-label': k.label });
      if (k.on !== null) b.setAttribute('aria-pressed', k.on);
      b.append(icon(i === 2 && now.playing ? PAUSE : ICONS[i])); return b;
    }));
    const rows = (list) => el('ul', { cls: 'rows' }, ...list.map((r) => {
      const play = button('', () => act('press', r.play), { cls: 'key', 'aria-label': `Riproduci ${r.title}`, title: 'Riproduci' });
      play.append(icon(ICONS[2])); play.classList.toggle('gone', !r.play); play.disabled = !r.play;
      return el('li', {}, play, el('div', { cls: 'main' }, r.open ? button(r.title, () => act('press', r.open), { cls: 'link' }) : el('span', {}, r.title), r.sub ? el('p', { cls: 'fine' }, r.sub) : null));
    }));
    return el('div', { cls: 'mask' }, top(d),
      el('section', { cls: 'now' }, now.cover ? cover : el('div', { cls: 'no-cover' }),
        el('div', { cls: 'stack' }, el('div', {}, el('p', { cls: 'track' }, now.title || 'Niente in riproduzione'), el('p', { cls: 'fine' }, now.artist || '')),
          now.len > 0 ? el('div', {}, bar(now.pos / now.len * 100, 'Avanzamento'), el('p', { cls: 'pair fine' }, el('span', {}, minutes(now.pos)), el('span', {}, minutes(now.len)))) : null, keys)),
      d.limited ? el('div', { cls: 'stack' }, el('p', {}, 'Spotify è stato aperto senza Jarvis, quindi non ne vedo brani e playlist. Riavviandolo la musica si ferma per qualche secondo.'),
        el('div', {}, button('Riavvia Spotify', () => act('restart'))))
        : writer('search', '', { placeholder: 'Un brano, un artista, un album', maxLength: 120, 'aria-label': 'Cerca in Spotify' }, (t) => t.trim() && act('search', '', t), 'Cerca'),
      el('div', { cls: 'split' }, el('div', {}, ...d.sections.map((s) => el('section', {}, el('h3', {}, s.title || 'Brani'), rows(s.rows)))),
        d.library.length ? el('section', {}, el('h3', {}, 'La tua libreria'), rows(d.library)) : null));
  }

  function leaf(x) {
    if (x.secret) return el('p', { cls: 'fine' }, `${x.label || 'Password'}: scrivila nell’app vera.`);
    if (x.write && x.kind !== 'item') {
      return el('div', { cls: 'field' }, x.label ? el('span', { cls: 'fine' }, x.label) : null,
        writer(x.id, x.value, { lines: x.lines, 'aria-label': x.label || 'Testo' }, (t, was) => act('write', x.id, t, was), x.lines ? 'Scrivi nell’app' : 'Scrivi'));
    }
    if (x.kind === 'text' || x.kind === 'document' || x.kind === 'field') return el('p', { cls: 'said' }, x.value && x.value !== x.label ? `${x.label} ${x.value}`.trim() : x.label);
    const b = button(x.short || x.label || '•', () => act('press', x.id), { cls: x.short ? 'quiet sign' : 'quiet', disabled: !x.enabled, title: x.label, 'aria-label': x.label || 'Pulsante senza nome' });
    if (x.on !== null) b.setAttribute('aria-pressed', x.on);
    if (x.value && x.value !== x.label) b.append(` ${x.value}`);
    return b;
  }
  const isPad = (r) => r.length > 1 && r.every((x) => x.kind === 'button' && (x.short || x.label).length < 5);
  const block = (b) => el('section', { cls: 'block' }, b.title ? el('h3', {}, b.title) : null, ...b.rows.map((r) => el('div', { cls: isPad(r) ? 'pad' : 'line' }, ...r.map(leaf))));
  function generic(d) {
    // Con un tastierino, i tasti e i risultati stanno davanti; i comandi secondari di fianco.
    if (!d.blocks.some((b) => b.rows.filter(isPad).length > 2)) return el('div', { cls: 'mask' }, top(d), ...d.blocks.map(block));
    const aside = (b) => b.rows.flat().every((x) => x.kind === 'button' && !x.short);
    return el('div', { cls: 'mask keypad' }, top(d), el('div', { cls: 'split' }, el('div', {}, ...d.blocks.filter((b) => !aside(b)).map(block)), el('div', {}, ...d.blocks.filter(aside).map(block))));
  }

  // Discord e Claude: conversazioni a sinistra, messaggi e casella a destra.
  let talk = null, talkTitle = '', waiting = null;
  function chat(d) {
    const low = !talk?.isConnected || talkTitle !== d.title || talk.scrollHeight - talk.scrollTop - talk.clientHeight < 60, at = talk?.scrollTop || 0;
    talkTitle = d.title;
    const place = (r) => {
      const b = button(r.label, () => act('press', r.id), { cls: 'link', title: r.label });
      if (r.on) b.setAttribute('aria-pressed', true);
      return el('li', { cls: r.new ? 'new' : '' }, b, r.new ? el('span', { cls: 'fine' }, 'nuovi') : null);
    };
    talk = el('div', { cls: 'talk', role: 'log', tabIndex: 0, 'aria-label': `Messaggi: ${d.title}` },
      d.older ? button('Messaggi precedenti', () => act('press', d.older)) : null,
      ...d.messages.map((m, i) => el('article', { cls: m.mine ? 'mine' : '' },
        m.who !== d.messages[i - 1]?.who || m.when ? el('p', { cls: 'who' }, el('b', {}, m.who), m.when ? el('span', { cls: 'fine' }, ` ${m.when}`) : null) : null, el('p', { cls: 'said' }, m.text))),
      d.messages.length ? null : el('p', { cls: 'fine' }, 'Scegli una conversazione.'));
    if (d.newer) talk.append(button('Vai agli ultimi messaggi', () => { talkTitle = ''; act('latest'); }));
    const view = talk;
    requestAnimationFrame(() => { view.scrollTop = low ? view.scrollHeight : at; });
    const key = `chat:${d.title}`;
    if (waiting && waiting.sent) { drafts.delete(waiting.key); waiting = null; }
    let form = null;
    if (d.entry && !d.asks) {
      const busy = waiting?.key === key;
      form = writer(key, d.entry.draft, { lines: true, rows: 2, disabled: busy, maxLength: 15000, placeholder: d.entry.label, 'aria-label': `Messaggio in ${d.title}` },
        (text) => { if (!text.trim()) return; drafts.set(key, { text, was: '' }); waiting = { key }; act('send', '', text, d.title); form.querySelectorAll('textarea, button').forEach((x) => { x.disabled = true; }); }, busy ? 'Invio in corso' : 'Invia');
      form.querySelector('button').disabled = busy;
      form.querySelector('textarea').onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
    }
    const keys = d.keys.length ? el('div', { cls: 'chips' }, ...d.keys.map((k) => { const b = button(k.label, () => act('press', k.id), { disabled: !k.enabled }); if (k.on !== null) b.setAttribute('aria-pressed', k.on); return b; })) : null;
    return el('div', { cls: 'mask chat' }, top(d), el('div', { cls: 'rooms' }, keys, ...d.places.map((p) => el('section', {}, p.title ? el('h3', {}, p.title) : null, el('ul', { cls: 'rows' }, ...p.rows.map(place))))),
      el('div', { cls: 'room' }, el('h3', {}, d.title), talk, d.busy ? el('p', { cls: 'fine', role: 'status' }, 'Claude sta lavorando.') : null,
        d.asks ? el('div', { cls: 'asks' }, el('p', {}, 'Claude ti chiede un permesso. Leggilo e rispondi nella sua finestra.'), button('Apri Claude', () => act('real'))) : null, form));
  }
  const draw = (d) => d.kind === 'spotify' ? spotify(d) : d.kind === 'generica' ? generic(d) : chat(d);
  draw.sent = (ok) => { if (!waiting) return; if (ok) waiting.sent = true; else waiting = null; };
  return draw;
}
