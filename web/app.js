import { createOrb } from './orb.js';
import { instruments, showWeather } from './instruments.js';
import { createPanels } from './panels.js';
import { createMenu } from './menu.js';

const $ = (s) => document.querySelector(s);
const token = new URLSearchParams(location.search).get('t') || sessionStorage.getItem('t') || '';
sessionStorage.setItem('t', token);
history.replaceState(null, '', '/');

const STATUS = {
  offline: 'Non collegato', asleep: 'A riposo', waiting: 'Di’ «Jarvis» quando vuoi', connecting: 'Mi collego', reconnecting: 'Collegamento caduto, riprovo',
  listening: 'In ascolto', thinking: 'Ci lavoro', speaking: 'Parla', ready: 'Pronto', confirm: 'Aspetta la tua conferma', dictation: 'Dettatura: scrivo nel programma aperto',
};
const orb = createOrb($('#orb'), $('#core'));
let ws, hasKey = false, saved = null, server = 'asleep', micOn = false, wakeOn = false, dictating = false, thinking = false, retry = 500;

// ---------- Audio

const out = new AudioContext({ sampleRate: 24000 });
const speaker = out.createGain(), outMeter = out.createAnalyser();
speaker.connect(outMeter).connect(out.destination);
let playing = new Set(), playAt = 0;

function play(buffer) {
  const pcm = new Int16Array(buffer), audio = out.createBuffer(1, pcm.length, 24000), data = audio.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) data[i] = pcm[i] / 32768;
  const node = out.createBufferSource();
  node.buffer = audio; node.connect(speaker);
  if (playAt < out.currentTime) playAt = out.currentTime + .06;   // piccolo margine contro gli scatti di rete
  node.start(playAt); playAt += audio.duration;
  playing.add(node);
  node.onended = () => { playing.delete(node); if (!playing.size) render(); };
  thinking = false; render();
}
function hush() { for (const n of playing) { n.onended = null; n.stop(); } playing.clear(); playAt = 0; }

let mic = null;
async function startMic() {
  if (mic) return;
  // La cancellazione dell'eco toglie la voce di Jarvis dal microfono: si può interromperlo anche con le casse.
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  const ctx = new AudioContext({ sampleRate: 16000 });
  await ctx.audioWorklet.addModule('mic-worklet.js');
  const source = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, 'mic'), meter = ctx.createAnalyser();
  source.connect(meter); source.connect(node);
  node.port.onmessage = (e) => { if ((micOn || wakeOn || dictating) && ws?.readyState === 1) ws.send(e.data); };
  stream.getAudioTracks()[0].onended = () => { mic?.ctx.close(); mic = null; note('Il microfono è stato scollegato.', true); send({ type: 'mic', on: false }); };
  mic = { stream, ctx, meter };
}
function stopMic() {
  if (!mic) return;
  mic.stream.getTracks().forEach((t) => t.stop());
  mic.ctx.close(); mic = null;
}
let switching = false;
// Apre il microfono, poi avvisa il programma. Restituisce falso se non è stato possibile.
async function openMic(then) {
  if (switching) return false;
  switching = true;
  try { out.resume(); await startMic(); then?.(); return true; }
  catch (e) {
    stopMic();
    note(e.name === 'NotAllowedError' ? 'Il microfono è bloccato: consentilo a questa finestra e nelle impostazioni privacy di Windows.'
      : e.name === 'NotFoundError' ? 'Non trovo nessun microfono collegato.' : `Microfono non disponibile: ${e.message}`, true);
    return false;
  } finally { switching = false; }
}
function toggleMic() {
  if (!hasKey) return openSettings();
  if (micOn) send({ type: 'mic', on: false }); else openMic(() => send({ type: 'mic', on: true }));
}

const samples = new Float32Array(1024);
function volume(meter) {
  if (!meter) return 0;
  meter.fftSize = 1024; meter.getFloatTimeDomainData(samples);
  let sum = 0; for (const s of samples) sum += s * s;
  return Math.sqrt(sum / samples.length);
}
const bins = new Uint8Array(128);
orb.spectrum(() => {
  const meter = playing.size ? outMeter : micOn || wakeOn || dictating ? mic?.meter : null;
  if (!meter) return bins.fill(0);
  meter.fftSize = 1024; meter.smoothingTimeConstant = .7;
  meter.getByteFrequencyData(bins);
  return bins;
});
orb.level(() => playing.size ? volume(outMeter) : micOn || dictating ? volume(mic?.meter) : 0);

// ---------- Schermata

function render() {
  const mood = $('#confirms').children.length ? 'confirm'
    : playing.size ? 'speaking'
    : server === 'offline' || server === 'connecting' || server === 'reconnecting' ? server
    : dictating ? 'dictation' : thinking ? 'thinking' : micOn ? 'listening' : wakeOn && mic ? 'waiting' : server;
  orb.mood({ dictation: 'listening', connecting: 'thinking', reconnecting: 'thinking' }[mood] || mood);
  const text = STATUS[mood] || '';
  if ($('#status').textContent !== text) $('#status').textContent = text;
}

let fresh = { user: true, jarvis: true };
function caption(who, text) {
  const box = who === 'user' ? $('.heard') : $('.spoken');
  // Con ChatGPT la trascrizione di chi parla può arrivare quando Jarvis sta già rispondendo.
  if (who === 'user' && fresh.user && fresh.jarvis) $('.spoken').textContent = '';
  if (fresh[who]) { box.textContent = ''; fresh[who] = false; }
  box.textContent = (box.textContent + text).slice(-1200);
  if (who === 'jarvis') fresh.user = true;
  $('#caption').scrollTop = $('#caption').scrollHeight;
}

const HOW = { running: 'in corso', progress: 'in corso', done: 'fatto', error: 'non riuscito', cancelled: 'annullato' };
function action({ label, status, text }) {
  $('#empty').hidden = true;
  let li = [...$('#log').children].find((n) => n.dataset.label === label && /running|progress/.test(n.className));
  if (!li || status === 'running') {
    li = document.createElement('li'); li.dataset.label = label;
    li.innerHTML = '<div class="top"><span class="what"></span><span class="how"></span></div><pre hidden></pre>';
    li.querySelector('.what').textContent = label;
    $('#log').prepend(li);
    while ($('#log').children.length > 40) $('#log').lastChild.remove();
  }
  li.className = status;
  li.querySelector('.how').textContent = HOW[status];
  li.querySelector('pre').textContent = text; li.querySelector('pre').hidden = !text;
}
function note(text, bad = false) { action({ label: bad ? 'Problema' : 'Avviso', status: bad ? 'error' : 'done', text }); toast(text, bad); }
// L'elenco delle attività può essere coperto dai pannelli: quello che conta passa anche qui davanti, per qualche secondo.
function toast(text, bad = false) {
  const p = document.createElement('p');
  p.textContent = text; p.className = bad ? 'bad' : '';
  $('#notices').append(p); if ($('#notices').children.length > 3) $('#notices').firstChild.remove();
  setTimeout(() => p.remove(), bad ? 14000 : 8000);
}

function confirmCard({ id, label, text }) {
  const box = document.createElement('section');
  box.className = 'confirm'; box.id = 'c' + id; box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-label', label);
  const what = document.createElement('pre'); what.textContent = text;
  const row = document.createElement('div'); row.className = 'row';
  for (const [name, ok, cls] of [['Annulla', false, 'quiet'], ['Conferma', true, 'danger']]) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = cls; b.textContent = name;
    b.onclick = () => { row.querySelectorAll('button').forEach((x) => { x.disabled = true; }); send({ type: 'confirm', id, ok }); };
    row.append(b);
  }
  box.append(what, row); $('#confirms').append(box);
  row.firstChild.focus();   // il fuoco va su Annulla: un Invio distratto non deve confermare
}

function tone(notes, loud) {
  out.resume();
  notes.forEach((f, i) => {
    const osc = out.createOscillator(), g = out.createGain(), t = out.currentTime + i * .18;
    osc.frequency.value = f; g.gain.setValueAtTime(loud, t); g.gain.exponentialRampToValueAtTime(.001, t + .5);
    osc.connect(g).connect(out.destination); osc.start(t); osc.stop(t + .5);
  });
}

// ---------- Collegamento

const send = (msg) => { if (ws?.readyState === 1) ws.send(JSON.stringify(msg)); };
let menu = null;
const panels = createPanels((msg) => send(msg), () => menu?.refresh());
orb.links(panels.links);
const use = (tool, args) => send({ type: 'use', tool, args });
const isOn = (id) => $(id).getAttribute('aria-checked') === 'true';
const pref = (name, text) => ({ text, on: !!saved?.prefs[name], run: () => use('preference', { name, on: !saved.prefs[name] }) });
menu = createMenu({ orb, levels: {
  main: () => [
    { text: micOn ? 'Fine conversazione' : 'Parla', run: toggleMic },
    { text: 'Pannelli', to: 'panels' },
    { text: 'Routine', run: () => panels.show('routine') },
    { text: dictating ? 'Fine dettatura' : 'Dettatura', run: () => use('dictation', { on: !dictating }) },
    { text: 'Browser', run: () => use('browser', { action: 'new_tab' }) },
    { text: 'Aspetto', to: 'look' },
    { text: 'Carattere', to: 'style' },
    { text: 'Impostazioni', run: () => openSettings() },
  ],
  panels: panels.items,
  look: () => [pref('frames', 'Cornici su tutte le finestre'), { text: 'Colori in tutto Windows', on: isOn('#theme'), run: () => $('#theme').click() },
    { text: 'Rimetti in ordine i pannelli', run: panels.tidy },
    { text: document.fullscreenElement ? 'Esci da schermo intero' : 'Schermo intero', run: () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen() }],
  style: () => ['maggiordomo', 'conciso', 'sarcastico', 'amichevole'].map((style) => ({ text: style[0].toUpperCase() + style.slice(1), on: saved?.style === style, run: () => use('personality', { style }) })),
} });
const on = {
  panel(m) { panels.panel(m); },
  panel_closed(m) { panels.closed(m.name); },
  settings(m) {
    // Con la finestra delle impostazioni aperta non si tocca quello che la persona sta scrivendo.
    if ($('#settings').open) { saved = m; hasKey = m.has_key; showPrefs(); } else useSettings(m);
    menu.refresh(); if (!hasKey) openSettings();
  },
  dictation(m) {
    dictating = m.on;
    if (dictating) { hush(); if (!mic) openMic().then((ok) => { if (!ok) use('dictation', { on: false }); }); } else if (!micOn && !wakeOn) stopMic();
    menu.refresh();
  },
  alert(m) { tone([587, 784], .08); note(m.text); },
  status(m) {
    server = m.value; if (server !== 'ready') thinking = false;
    if (server === 'ready') $('#log .progress') && action({ label: $('#log .progress').dataset.label, status: 'done', text: 'Pronto' });
  },
  mic(m) {
    micOn = m.on; if (!micOn && !wakeOn && !dictating) stopMic();
    $('#mic').setAttribute('aria-pressed', micOn);
    $('#mic span').textContent = micOn ? 'Fine conversazione' : 'Parla con Jarvis';
  },
  wake_word(m) {
    wakeOn = m.on; $('#wake').setAttribute('aria-checked', wakeOn);
    if (wakeOn && !mic) openMic().then(render); else if (!wakeOn && !micOn && !dictating) stopMic();
  },
  woken() { hush(); tone([740], .06); fresh = { user: true, jarvis: true }; },
  caption(m) { caption(m.who, m.text); },
  thinking() { thinking = true; },
  weather: showWeather,
  turn_complete() { thinking = false; fresh.jarvis = fresh.user = true; },
  interrupted() { hush(); fresh.jarvis = fresh.user = true; },
  action(m) { action(m); if (m.status === 'done' || m.status === 'error') orb.pulse(m.status === 'error'); },
  confirm: confirmCard,
  confirm_closed(m) { document.getElementById('c' + m.id)?.remove(); },
  reminder(m) { tone([660, 880], .12); action({ label: 'Promemoria', status: 'done', text: m.text }); toast(m.text); },
  notice(m) { note(m.text); },
  mask_sent() { panels.sent(true); },
  error(m) { panels.sent(false); thinking = false; note(m.text, true); if (m.need_key) openSettings(m.text); },
  hotkey() { toggleMic(); },
  telemetry(m) {
    instruments(m);
    if (isOn('#theme') !== m.theme) { $('#theme').setAttribute('aria-checked', m.theme); menu.refresh(); }
    for (const k of ['cpu', 'ram', 'battery']) {
      const li = $(`[data-gauge=${k}]`);
      li.hidden = m[k] === null;
      li.querySelector('b').textContent = m[k] === null ? '' : `${Math.round(m[k])}%`;
    }
    orb.gauges({ cpu: m.cpu / 100, ram: m.ram / 100, battery: (m.battery ?? 0) / 100 });
  },
};

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws?t=${encodeURIComponent(token)}`);
  ws.binaryType = 'arraybuffer';
  ws.onopen = () => { retry = 500; $('#confirms').replaceChildren(); panels.reset(); server = 'asleep'; render(); };
  ws.onmessage = ({ data }) => {
    if (data instanceof ArrayBuffer) return play(data);
    const msg = JSON.parse(data);
    on[msg.type]?.(msg);
    if (msg.type !== 'telemetry') render();
  };
  ws.onclose = () => {
    server = 'offline'; wakeOn = dictating = false; on.mic({ on: false }); hush(); render();
    setTimeout(connect, retry); retry = Math.min(retry * 2, 8000);
  };
}

$('#mic').onclick = toggleMic;
$('#wake').onclick = () => {
  if (wakeOn) send({ type: 'wake_word', on: false }); else openMic(() => send({ type: 'wake_word', on: true }));
};
$('#bar').onsubmit = (e) => {
  e.preventDefault();
  const text = $('#text').value.trim();
  if (!text) return $('#text').focus();
  if (!hasKey) return openSettings();
  out.resume(); hush(); fresh = { user: true, jarvis: true };
  caption('user', text); fresh.user = true; thinking = true; send({ type: 'text', text }); $('#text').value = ''; render();
};

const ABOUT = {
  gemini: { company: 'Google', where: 'aistudio.google.com/apikey', what: 'Voce in tempo reale. Ha un livello gratuito.',
    privacy: 'Durante una conversazione la tua voce va a Google.' },
  chatgpt: { company: 'OpenAI', where: 'platform.openai.com/api-keys', what: 'Voce in tempo reale. Si paga a consumo: l’abbonamento a ChatGPT non comprende questa chiave.',
    privacy: 'Durante una conversazione la tua voce va a OpenAI.' },
  claude: { company: 'Anthropic', where: 'platform.claude.com/settings/keys', what: 'Ascolto e voce girano sul computer: la prima volta scarica circa 1 GB. Si paga a consumo.',
    privacy: 'La tua voce non esce dal computer: ad Anthropic va solo il testo.' },
};
function useSettings(m) { saved = m; hasKey = m.has_key; $('#city').value = m.city; $('#provider').value = m.provider; showProvider(); showPrefs(); }
const PREFS = [['stay', 'Resta acceso a finestra chiusa', 'Jarvis va vicino all’orologio: tiene i promemoria e, se è attivo «Si attiva con Jarvis», ascolta il suo nome. L’audio resta sul computer finché non lo chiami.'],
  ['autostart', 'Parti insieme a Windows', 'Si avvia in silenzio, solo con l’icona.'],
  ['alerts', 'Avvisi spontanei e buongiorno'], ['duck', 'Abbassa musica e video mentre parliamo'], ['frames', 'Cornice turchese su tutte le finestre'],
  ['diary', 'Ricorda le conversazioni passate', 'Restano su questo computer. All’inizio di una nuova conversazione le ultime vanno al cervello che usi. Spegnendolo si cancellano.'],
  ['masks', 'Apri le app nella maschera di Jarvis', 'La finestra vera resta ridotta a icona. Vale per le app che lasciano leggere i propri comandi.'],
  ['clipboard', 'Cronologia dei testi copiati', 'Solo in memoria: sparisce chiudendo Jarvis.']];
function showPrefs() {
  if (!$('#prefs').children.length) for (const [name, text, hint] of PREFS) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'quiet'; b.textContent = text; b.dataset.pref = name; b.setAttribute('role', 'switch');
    b.onclick = () => use('preference', { name, on: !saved.prefs[name] });
    $('#prefs').append(b);
    if (hint) { const p = document.createElement('p'); p.className = 'hint'; p.textContent = hint; $('#prefs').append(p); }
  }
  for (const b of $('#prefs').querySelectorAll('button')) b.setAttribute('aria-checked', saved.prefs[b.dataset.pref]);
}
function showProvider() {
  const id = $('#provider').value, about = ABOUT[id], { has_key, voices, voice } = saved.providers[id];
  $('#provider-hint').textContent = about.what;
  $('#key-label').textContent = `Chiave ${about.company}`;
  $('#key').value = ''; $('#key').placeholder = has_key ? 'Già salvata: lascia vuoto per tenerla' : 'Incolla qui la chiave';
  $('#key-hint').textContent = `Si crea su ${about.where}. Resta su questo computer, nel file .env.`;
  $('#privacy-hint').textContent = `${about.privacy} In attesa della parola «Jarvis» l’audio resta sempre qui. Lo schermo viene inviato solo quando chiedi a Jarvis di guardarlo.`;
  $('#voice').replaceChildren(...[...new Set([...voices, voice])].filter(Boolean).map((v) => new Option(v)));
  $('#voice').value = voice; $('#voice-row').hidden = !voices.length;
}
$('#provider').onchange = () => { showProvider(); $('#settings-error').textContent = ''; };
function openSettings(problem = '') {
  $('#settings-error').textContent = typeof problem === 'string' ? problem : '';
  if (saved && !$('#settings').open) { useSettings(saved); $('#settings').showModal(); }
  if (!hasKey) $('#key').focus();
}
$('#theme').onclick = () => send({ type: 'use', tool: 'theme', args: { action: $('#theme').getAttribute('aria-checked') === 'true' ? 'windows_off' : 'windows_on' } });
$('#open-settings').onclick = () => openSettings();
$('#close-settings').onclick = () => $('#settings').close();
$('#settings-form').onsubmit = async (e) => {
  e.preventDefault();
  const provider = $('#provider').value;
  const body = { provider, key: $('#key').value.trim(), city: $('#city').value.trim(), voice: $('#voice').value };
  if (!saved.providers[provider].has_key && !body.key) { $('#settings-error').textContent = 'Incolla la chiave per far parlare Jarvis.'; return $('#key').focus(); }
  try {
    const r = await fetch('/settings', { method: 'POST', headers: { 'x-jarvis-token': token }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `errore ${r.status}`);
    useSettings(await r.json()); $('#settings').close(); note('Impostazioni salvate.');
  } catch (err) { $('#settings-error').textContent = `Non salvate: ${err.message}`; }
};

connect();
render();
