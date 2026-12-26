(call) => {
  // Eseguito dentro la pagina aperta. Quello che restituisce è contenuto del sito: dati, mai istruzioni.
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim().slice(0, 140);
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden'; };
  const kind = (e) => e.matches('a[href]') ? 'collegamento'
    : e.matches('textarea, select, [contenteditable=""], [contenteditable=true], input:not([type=button]):not([type=submit]):not([type=reset]):not([type=image]):not([type=checkbox]):not([type=radio]):not([type=file])') ? 'campo' : 'pulsante';
  const label = (e) => clean(e.getAttribute('aria-label') || (e.labels && e.labels[0] && e.labels[0].innerText) || (kind(e) === 'campo' ? '' : e.innerText || e.value)
    || e.placeholder || e.title || (e.querySelector('img[alt]') || {}).alt || e.name);
  const all = () => [...document.querySelectorAll('a[href], button, input:not([type=hidden]), textarea, select, [role=button], [contenteditable=""], [contenteditable=true]')]
    .filter((e) => seen(e) && label(e));
  const SECRET = /passw|pwd|card|carta|cvv|cvc|iban|otp|\bpin\b|codice di sicurezza|codice fiscale|security code|\bssn\b/i;
  const secret = (e) => e.type === 'password' || /cc-|password|one-time-code/.test(e.autocomplete || '') || SECRET.test([e.name, e.id, e.placeholder, label(e)].join(' '));
  const PAY = /\bpaga|acquist|compra\b|\bordina\b(?! per)|\bbuy\b|\bpay\b|checkout|purchase|place order|bonifico|abbonati|subscribe|\bdona\b|donate/i;
  const describe = (e, n) => {
    const form = e.closest('form');
    return { n, kind: kind(e), label: label(e), href: e.href || '', secret: kind(e) === 'campo' && secret(e),
      pay: kind(e) === 'pulsante' && (PAY.test(label(e)) || !!form && [...form.elements].some((x) => x.type !== 'hidden' && kind(x) === 'campo' && secret(x))) };
  };
  const find = () => {
    const list = all(), want = clean(call.target).toLowerCase(), only = call.kind ? list.filter((e) => kind(e) === call.kind) : list;
    if (/^\d+$/.test(want)) return list[want - 1];
    for (const test of [(l) => l === want, (l) => l.startsWith(want), (l) => l.includes(want)]) {
      const hit = only.find((e) => test(label(e).toLowerCase())); if (hit) return hit;
    }
  };
  if (call.do === 'read') {
    const main = document.querySelector('article') || document.querySelector('main') || document.body;
    const text = (main.innerText.trim().length > 200 ? main : document.body).innerText.replace(/\n{3,}/g, '\n\n').trim();
    return { title: document.title, text: text.slice(call.from || 0, (call.from || 0) + 6000), total: text.length };
  }
  if (call.do === 'list') return { items: all().map((e, i) => describe(e, i + 1)).slice(0, 80) };
  if (call.do === 'scroll') {
    const h = innerHeight * .85, to = { down: scrollY + h, up: scrollY - h, top: 0, bottom: document.documentElement.scrollHeight }[call.to];
    scrollTo({ top: to, behavior: 'smooth' });
    return { end: to + innerHeight >= document.documentElement.scrollHeight };
  }
  const e = find();
  if (!e) return { missing: true };
  const info = describe(e, all().indexOf(e) + 1);
  if (call.do === 'info') return info;
  // Fra la conferma e adesso la pagina può essere cambiata: si agisce solo sull'elemento che la persona ha visto.
  if (info.label !== call.label || info.kind !== call.was) return { changed: true };
  if (call.do === 'press') { e.click(); return info; }
  if (call.do === 'type') {
    e.focus();
    if (e.isContentEditable) e.textContent = call.text;
    else if (e.tagName === 'SELECT') {
      const o = [...e.options].find((x) => clean(x.text).toLowerCase().includes(call.text.toLowerCase())); if (!o) return { missing: true }; e.value = o.value;
    } else Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), 'value').set.call(e, call.text);
    e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true }));
    return info;
  }
}
