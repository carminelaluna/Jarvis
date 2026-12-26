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

  // Discord e Claude: ogni zona ha il suo riquadro. Server, canali e conversazione; per Claude, elenco e conversazione.
  let talk = null, talkTitle = '', waiting = null, listOpen = false;
  const lists = new Map();
  const TINTS = 6;
  const tint = (name) => [...name].reduce((n, c) => (n * 31 + c.codePointAt(0)) >>> 0, 7) % TINTS;
  const initials = (name) => (name.replace(/[^\p{L}\p{N} ]/gu, '').trim().split(/\s+/).slice(0, 2).map((w) => [...w][0] || '').join('') || '?').toUpperCase();
  const badge = (name, cls) => el('span', { cls: `${cls} tint${name === 'Claude' ? 0 : tint(name)}`, 'aria-hidden': 'true' }, initials(name));

  function runs(list) { return list.map(([style, text]) => style === 'code' ? el('code', {}, text) : style === 'link' ? el('span', { cls: 'to' }, text) : text); }
  function content(blocks) {
    const out = [];
    for (const b of blocks) {
      const last = out.at(-1);
      if (b.t === 'li') { if (last?.tagName !== 'UL') out.push(el('ul', {})); out.at(-1).append(el('li', {}, ...runs(b.runs))); }
      else if (b.t === 'tr') {
        if (!last?.classList.contains('sheet')) out.push(el('div', { cls: 'sheet', tabIndex: 0 }, el('table', {})));
        const table = out.at(-1).firstChild, cell = table.children.length ? 'td' : 'th';
        table.append(el('tr', {}, ...b.runs.map((r) => el(cell, {}, r[1]))));
      } else if (b.t === 'act') {
        if (!last?.classList.contains('acts')) out.push(el('div', { cls: 'acts' }));
        out.at(-1).append(el('p', {}, b.runs.map((r) => r[1]).join('')));
      } else if (b.t === 'code') out.push(el('pre', { tabIndex: 0 }, b.runs[0][1]));
      else out.push(el(b.t === 'h' ? 'h4' : 'p', {}, ...runs(b.runs)));
    }
    return out;
  }

  const clock = (when) => { const at = when.match(/^(.*?)[\s,]*(\d{1,2}[:.]\d{2}(?:\s?[AP]M)?)$/i); return at ? [at[1] || 'Oggi', at[2]] : ['', when]; };

  // I messaggi di fila della stessa persona stanno nello stesso riquadro.
  function turns(messages) {
    const out = []; let who = null, day = '', card = null;
    for (const m of messages) {
      const [date, time] = clock(m.when);
      if (m.when && date && date !== day) { day = date; who = null; out.push(el('p', { cls: 'day' }, el('span', {}, day))); }
      if (m.who !== who || !card) {
        who = m.who; card = el('div', { cls: 'said' });
        out.push(el('article', { cls: m.mine ? 'mine' : '' }, who ? badge(who, 'face') : el('span'), el('div', { cls: 'turn' }, el('p', { cls: 'who' }, el('b', {}, who || 'Messaggio'), time ? el('span', { cls: 'fine' }, time) : null), card)));
      }
      card.append(el('div', { cls: 'one' }, ...content(m.blocks)));
    }
    return out;
  }

  function chat(d) {
    const low = !talk?.isConnected || talkTitle !== d.title || talk.scrollHeight - talk.scrollTop - talk.clientHeight < 60, at = talk?.scrollTop || 0;
    const sameTalk = talkTitle === d.title;
    talkTitle = d.title;
    const discord = d.kind === 'discord', stop = d.keys.find((k) => k.stop), keys = d.keys.filter((k) => !k.stop);
    const press = (k) => { const b = button(k.label, () => act('press', k.id), { disabled: !k.enabled }); if (k.on !== null) b.setAttribute('aria-pressed', k.on); return b; };
    const pane = (p, square) => {
      const list = el('ul', { cls: 'places' }, ...p.rows.map((r) => {
        const b = button('', () => { listOpen = false; act('press', r.id); }, { cls: `place${r.new ? ' new' : ''}`, title: r.label });
        b.append(...[square ? badge(r.label, 'square') : null, el('span', {}, r.label), r.new ? el('i', { role: 'img', 'aria-label': 'nuovi messaggi' }) : null].filter(Boolean));
        if (r.on) b.setAttribute('aria-current', 'true');
        return el('li', {}, b);
      }));
      const key = `${d.kind}:${p.title}`;
      list.onscroll = () => lists.set(key, list.scrollTop);
      requestAnimationFrame(() => { list.scrollTop = lists.get(key) || 0; });
      return list;
    };
    const chips = keys.length ? el('div', { cls: 'chips pane-foot' }, ...keys.map(press)) : null;
    const section = (title, cls, ...rest) => el('section', { cls: `pane ${cls}`, 'aria-label': title }, el('h3', {}, title), ...rest);
    const named = d.places.filter((p) => p.title), tops = d.places.filter((p) => !p.title).flatMap((p) => p.rows);
    const sides = discord
      ? [...named].reverse().map((p, i, all) => section(p.title, all.length > 1 && i === 0 ? 'servers' : 'channels', pane(p, p.title === 'Server'), i === all.length - 1 ? chips : null))
      : [section('Conversazioni', 'channels', keys.length ? el('div', { cls: 'chips modes' }, ...keys.map(press)) : null,
        tops.length ? el('div', { cls: 'chips starts' }, ...tops.map((r) => button(r.label, () => act('press', r.id)))) : null,
        ...named.flatMap((p) => [el('h4', {}, p.title), pane(p, false)]))];

    talk = el('div', { cls: 'talk', role: 'log', tabIndex: 0, 'aria-label': `Messaggi: ${d.title}` },
      d.older ? button('Messaggi precedenti', () => act('press', d.older)) : null, ...turns(d.messages),
      d.messages.length ? null : el('p', { cls: 'fine none' }, 'Scegli una conversazione dall’elenco.'),
      d.newer ? button('Vai agli ultimi messaggi', () => { talkTitle = ''; act('latest'); }) : null);
    const view = talk;
    requestAnimationFrame(() => { view.scrollTop = low ? view.scrollHeight : at; });

    const key = `chat:${d.title}`;
    if (waiting && waiting.sent) { drafts.delete(waiting.key); waiting = null; }
    let form = null;
    if (d.entry && !d.asks) {
      const busy = waiting?.key === key, room = d.title.split(' · ')[0];
      form = writer(key, d.entry.draft, { lines: true, rows: 2, disabled: busy, maxLength: 15000, placeholder: discord ? `Scrivi in ${room}` : 'Scrivi a Claude', 'aria-label': `Messaggio in ${d.title}` },
        (text) => {
          if (!text.trim()) return;
          drafts.set(key, { text, was: '' }); waiting = { key }; act('send', '', text, d.title);
          form.querySelectorAll('textarea, button').forEach((x) => { x.disabled = true; }); form.querySelector('button').textContent = 'Invio in corso';
        }, busy ? 'Invio in corso' : 'Invia');
      form.querySelector('button').disabled = busy;
      form.querySelector('textarea').onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
    }
    const [name, ...where] = d.title.split(' · ');
    const root = el('div', { cls: `mask chat ${d.kind}${listOpen ? ' listing' : ''}` });
    const toggle = button('Elenco', () => { listOpen = !listOpen; root.classList.toggle('listing', listOpen); toggle.setAttribute('aria-expanded', listOpen); }, { cls: 'quiet toggle' });
    toggle.setAttribute('aria-expanded', listOpen);
    root.append(...sides, el('section', { cls: 'pane room', 'aria-label': 'Conversazione' },
      el('header', {}, el('div', { cls: 'whom' }, el('h3', { title: name }, name), where.length ? el('p', { cls: 'fine' }, where.join(' · ')) : null), toggle, button('Mostra l’app vera', () => act('real'))),
      talk,
      d.busy ? el('div', { cls: 'strip', role: 'status' }, el('p', {}, 'Claude sta lavorando.'), stop ? press(stop) : null) : null,
      d.asks ? el('div', { cls: 'strip asks' }, el('p', {}, 'Claude ti chiede un permesso. Leggilo e rispondi nella sua finestra.'), button('Apri Claude', () => act('real'))) : null,
      form));
    if (!sameTalk) root.classList.add('fresh');
    return root;
  }
  const draw = (d) => d.kind === 'spotify' ? spotify(d) : d.kind === 'generica' ? generic(d) : chat(d);
  draw.sent = (ok) => { if (!waiting) return; if (ok) waiting.sent = true; else waiting = null; };
  return draw;
}
