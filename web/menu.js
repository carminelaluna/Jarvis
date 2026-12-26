// Il menu che si apre cliccando gli anelli: le voci si dispongono in cerchio, il centro torna indietro o chiude.
export function createMenu({ orb, levels }) {
  const core = document.querySelector('#core'), box = document.querySelector('#menu'), opener = document.querySelector('#open-menu');
  let path = [];

  function draw(focus = -1) {
    const isOpen = path.length > 0, items = isOpen ? levels[path.at(-1)]() : [];
    // Con poco spazio e tante voci, una griglia al posto del cerchio.
    const list = items.length > 8 && core.clientWidth < 460;
    if (list) items.push({ text: 'Indietro', run: back, stay: true });
    document.body.classList.toggle('menu-open', isOpen); box.hidden = !isOpen;
    core.setAttribute('aria-expanded', isOpen); opener.setAttribute('aria-expanded', isOpen);
    core.setAttribute('aria-label', !isOpen ? 'Apri il menu di Jarvis' : path.length > 1 ? 'Torna indietro' : 'Chiudi il menu');
    orb.menu(list ? 0 : items.length, !isOpen ? '' : path.length > 1 ? 'Indietro' : 'Chiudi');
    box.classList.toggle('list', list);
    box.replaceChildren(...items.map(({ text, run, to, on, stay }, i) => {
      const b = document.createElement('button'), a = (i / items.length) * 2 * Math.PI - Math.PI / 2;
      b.type = 'button'; b.textContent = text;
      b.style.left = `${50 + Math.cos(a) * 37}%`; b.style.top = `${50 + Math.sin(a) * 37}%`; b.style.animationDelay = `${i * 22}ms`;
      if (on !== undefined) b.setAttribute('aria-pressed', on);
      b.onclick = () => { if (to) { path.push(to); draw(0); } else { run(); if (on === undefined && !stay) close(); } };
      return b;
    }));
    box.classList.toggle('still', focus < 0);
    box.children[focus]?.focus();
  }
  const open = () => { path = ['main']; draw(0); };
  const close = () => { path = []; draw(); };
  const back = () => { const inside = path.length > 1; path.pop(); draw(inside ? 0 : -1); if (!inside) core.focus(); };

  core.onclick = () => path.length ? back() : open();
  opener.onclick = () => path.length ? close() : open();
  addEventListener('keydown', (e) => {
    if (!path.length || document.querySelector('dialog[open]')) return;
    const all = [...box.children], at = all.indexOf(document.activeElement);
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (e.key === 'Escape') { e.preventDefault(); back(); }
    else if (step && at >= 0) { e.preventDefault(); all[(at + step + all.length) % all.length].focus(); }
  });
  return {
    close,
    // Lo stato di una voce è cambiato (pannello aperto, interruttore): si ridisegna senza spostare il fuoco.
    refresh() { if (path.length) draw([...box.children].indexOf(document.activeElement)); },
  };
}
