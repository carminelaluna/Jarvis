# Jarvis

Assistente vocale per Windows ispirato al J.A.R.V.I.S. di Iron Man. Lo chiami per nome, gli parli in italiano o in un'altra lingua, e agisce sul computer.

![La finestra di Jarvis: anelli turchesi con il nome al centro, gli strumenti a sinistra e le attività a destra](docs/schermata.png)

> Progetto amatoriale, non collegato a Marvel, Disney, Google, OpenAI o Anthropic.

## Avviarlo

Servono Windows 10 o 11, [Python 3.11 o 3.12](https://www.python.org/downloads/), Microsoft Edge e la chiave di un servizio a scelta.

1. Scarica la repo e fai doppio clic su `Avvia Jarvis.bat`. La prima volta installa ciò che serve nella cartella stessa e scarica 48 MB.
2. Nella finestra che si apre scegli il cervello e incolla la sua chiave.
3. Consenti il microfono, poi di' «Jarvis» seguito dalla richiesta. In alternativa premi «Parla con Jarvis» o Ctrl+Alt+J.

Chiudendo la finestra, Jarvis resta acceso vicino all'orologio.

## Sempre pronto

- **L'icona** dice cosa fa il microfono: turchese aspetta «Jarvis», blu ti ascolta, grigia è spento o non disponibile. Un clic apre la finestra; il tasto destro ha «Ascolta la parola "Jarvis"» ed «Esci». Windows può nasconderla dietro la freccetta.
- **A finestra chiusa** puoi chiamarlo: la finestra si riapre e la richiesta arriva intera. Promemoria e avvisi diventano notifiche, e si ripetono quando riapri.
- **Promemoria ricorrenti:** «ogni lunedì alle 9 ricordami la spazzatura». Anche ogni giorno, dal lunedì al venerdì, ogni mese.
- **In Impostazioni:** «Parti insieme a Windows», spento finché non lo accendi, e «Resta acceso a finestra chiusa». Spegnendo quest'ultimo, Jarvis si chiude con la finestra.
- Dopo un aggiornamento scegli «Esci» dall'icona e riapri: chiudere la finestra non basta.

## Scegliere il cervello

Si cambia quando vuoi in Impostazioni; ogni servizio tiene la sua chiave. Gli strumenti e le conferme sono gli stessi.

| | Gemini | ChatGPT | Claude |
|---|---|---|---|
| Chiave | [Google](https://aistudio.google.com/apikey) | [OpenAI](https://platform.openai.com/api-keys) | [Anthropic](https://platform.claude.com/settings/keys) |
| Voce | in tempo reale | in tempo reale | sul computer: [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) ascolta, [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) parla |
| La tua voce va a | Google | OpenAI | nessuno: esce solo il testo |
| Prontezza | alta | alta | un po' più lento |
| Da scaricare | niente | niente | circa 1 GB, la prima volta |
| Modello | `gemini-live-1` | `gpt-realtime-2.1-mini` | `claude-opus-5-6` |

Gli abbonamenti a ChatGPT e Claude sono separati dall'uso con chiave, che si paga a consumo.
Con Claude, Jarvis parla italiano, inglese, spagnolo, francese e portoghese.

## Cosa sa fare

| | Strumenti |
|---|---|
| Pannelli | promemoria, note, meteo della settimana, notizie, mappa, musica, file, finestre, programmi, dischi, routine, appunti |
| Di sua iniziativa | buongiorno con il riepilogo, batteria scarica, disco o memoria pieni, pioggia in arrivo |
| Routine | più azioni con un comando: «crea la modalità lavoro: apri Word e Spotify, affiancali e metti il volume al 30» |
| Avvisami quando | un programma si chiude, uno scaricamento finisce, la batteria arriva a un livello, una pagina web cambia |
| Dettatura | scrive quello che dici nel programma che hai davanti. Ctrl+Alt+D, oppure «fine dettatura» per smettere |
| Maschera sulle app | le app che apre compaiono dentro Jarvis: «apri Spotify», «metti Bohemian Rhapsody», «quanto fa 7 per 8 con la calcolatrice» |
| Browser | apre, cerca, legge, scorre, segue collegamenti, gestisce le schede |
| Computer | app, finestre, tema, musica, volume, luminosità, stato, blocco e spegnimento, comandi PowerShell |
| File | cerca, apre, copia, sposta, rinomina, Cestino, annulla. Solo in Desktop, Documenti, Download, Immagini, Musica, Video |
| Giornata | ora, meteo, timer e promemoria, briefing, memoria, conversazioni passate, ricerca sul web |
| Carattere | maggiordomo, conciso, sarcastico, amichevole: «sii più conciso» |
| Schermo | lo guarda quando glielo chiedi |

**Chiedono sempre un clic su «Conferma»**: Cestino, chiusura di finestre, sospensione, spegnimento, riavvio, comandi PowerShell, apertura di file che possono eseguire programmi, scrivere o premere pulsanti in una pagina web. Il modello non può confermare da solo e la voce non basta.

## Il menu degli anelli

![Il menu aperto attorno agli anelli](docs/menu.png)

Clicca gli anelli: le voci si aprono in cerchio, il centro torna indietro o chiude. Funziona anche da tastiera, con frecce ed Esc.

## Pannelli

![Quattro pannelli aperti: note, meteo, notizie e musica](docs/pannelli.png)

Si aprono a voce, scrivendo o dal menu degli anelli: «mostra le note», «fammi vedere la mappa di Roma», «ingrandisci le notizie», «chiudi tutti i pannelli». Trascinali dal titolo per spostarli: Jarvis ricorda dove li lasci. «Rimetti in ordine i pannelli» è nel menu, sotto Aspetto.

Le notizie arrivano da ANSA, o dalla BBC se le chiedi in inglese.

## Le app nella maschera

![La Calcolatrice ridisegnata da Jarvis, con i suoi tasti e il risultato](docs/maschera.png)

Quando apri un'app, Jarvis ne ridisegna comandi e testi nel suo stile. L'app vera lavora ridotta a icona, o dietro alle altre finestre se da ridotta si addormenta. «Mostra l'app vera» la riporta davanti.

- **Spotify** ha una maschera sua: copertina, comandi, ricerca, libreria e playlist. Se era già aperto senza Jarvis, va riavviato una volta con il pulsante nella maschera. I nomi dei comandi sono riconosciuti in italiano e in inglese.
- **Discord e Claude** hanno riquadri separati: server e conversazioni a sinistra, messaggi e casella a destra. Le risposte di Claude tengono titoli, elenchi, tabelle e codice. In una finestra stretta l'elenco si apre con «Elenco». «Scrivi a questa chat: arrivo alle nove» parte solo dopo la tua conferma, e solo se la conversazione è ancora quella. Se scrivi tu nella casella, Invio spedisce subito. Per inviare, la finestra vera passa davanti per mezzo secondo, trasparente: in quel momento non scrivere altrove.
- **I permessi che Claude chiede** li leggi e li dai tu, nella sua finestra. Jarvis non può premerli.
- **Le altre app** passano da una maschera generica, che legge l'app come fanno i lettori di schermo per non vedenti. Se un'app non espone i suoi comandi resta la finestra vera.
- **Si aprono sempre come sono** Office, editor di codice, grafica e video, altri browser, terminali, Steam, gestori di password e app di banche.
- **I tuoi clic partono subito.** Quando preme Jarvis, chiede conferma per inviare, eliminare, pubblicare, installare, sostituire un testo e per i pulsanti che non riconosce. Password, pagamenti e abbonamenti li fai sempre tu.
- Si spegne in Impostazioni. Per una volta sola: «apri la finestra vera di Spotify».

![La maschera di Discord, con persone inventate](docs/discord.png)

![La maschera di Claude, con una conversazione inventata](docs/claude.png)

## Il browser

![Il browser di Jarvis con la pagina iniziale](docs/browser.png)

Si apre con «apri ansa.it» o «cerca una ricetta». Poi: «leggimi la pagina», «vai giù», «apri il secondo collegamento», «torna indietro», «chiudi la scheda». Usa il motore di Edge, con accessi separati. I siti chiari vengono scuriti; qualche riquadro può restare chiaro. Il pulsante accanto all'indirizzo, o «rimetti i siti chiari», lo spegne.

Password, carte e pagamenti li fai sempre tu, a mano: Jarvis rifiuta i campi e i pulsanti che riconosce come tali. Per usare il browser di sempre, di' «aprilo nel mio browser».

## Il tema nelle altre app

- Finché Jarvis è aperto, tutte le finestre prendono bordo turchese e barra blu notte. Chiudendolo tornano normali. Si spegne in Impostazioni. Serve Windows 11. Le app che si disegnano la barra da sole mostrano solo il bordo.
- «Colori di Jarvis in tutto Windows», nelle Impostazioni, attiva modo scuro e turchese per tutto il sistema. Spegnendolo tornano i colori di prima.
- L'interno delle app di altri non si può ridisegnare: decide ogni app se seguire i colori di Windows.

## Leggere lo schermo

Il cerchio al centro si gonfia con la voce. I blocchetti attorno sono dati veri: a sinistra il processore, in alto a destra la memoria, in basso la batteria. Le tacche segnano i secondi. Gli anelli esterni girano più in fretta quando Jarvis lavora. Turchese è Jarvis, blu sei tu, corallo aspetta una tua conferma.

## Attivazione a voce

- Vale anche a finestra chiusa. Si spegne con l'interruttore in alto o dall'icona vicino all'orologio.
- Va detto all'italiana, «giàrvis». Una pronuncia inglese marcata non viene riconosciuta, e con molto rumore può mancare.
- Dopo 30 secondi di silenzio la conversazione si chiude e torna in attesa.
- Usa [Vosk](https://alphacephei.com/vosk/) con il modello italiano piccolo (licenza Apache 2.0).

## Privacy e costi

- In attesa della parola «Jarvis» il microfono è aperto, anche a finestra chiusa, ma l'audio resta sul computer e non viene salvato.
- Al servizio scelto vanno: la voce durante una conversazione, più 1,6 secondi prima della parola «Jarvis» (con Claude solo il testo di ciò che dici), i ricordi salvati, i risultati degli strumenti, lo schermo solo su richiesta.
- Le conversazioni passate restano in `data/conversations.json`, al massimo quindici. All'inizio di una nuova, le ultime vanno allo stesso servizio con cui le hai avute. Spegnendo «Ricorda le conversazioni passate» si cancellano.
- La dettatura gira sul computer con Parakeet: la prima volta scarica circa 660 MB. L'audio non esce.
- La cronologia dei testi copiati è spenta finché non la accendi. Sta solo in memoria e salta ciò che i gestori di password segnano come riservato. Va al servizio scelto se chiedi a Jarvis di leggerla.
- Il contenuto di un'app nella maschera va al servizio scelto solo quando chiedi a Jarvis di leggerla o comandarla. Le stringhe che sembrano chiavi di accesso vengono nascoste, ma il riconoscimento non è infallibile.
- Le chat di Discord contengono parole di altre persone: vanno al servizio scelto solo se chiedi a Jarvis di leggerle.
- «Avvisami quando» su una pagina web la scarica ogni tre minuti. Accetta solo siti pubblici.
- La città scelta va a [Open-Meteo](https://open-meteo.com/) per il meteo. I luoghi cercati sulla mappa vanno a [OpenStreetMap](https://www.openstreetmap.org/), solo quando apri quel pannello.
- Il testo di una pagina va al servizio scelto quando chiedi a Jarvis di leggerla o di agire al suo interno. Anche i dati dei pannelli aperti a voce o scrivendo. Cronologia e accessi del browser restano in `data/browser`.
- Cambiando servizio, la conversazione in corso non passa a quello nuovo. I ricordi salvati sì.
- Anthropic conserva per 30 giorni le richieste a Claude Opus 5.6. Se un suo filtro rifiuta una richiesta, può rispondere un altro modello Claude.
- Chiavi in `.env`, ricordi, promemoria e log in `data/`: solo su questo computer, esclusi da git, non cifrati.
- Prezzi: [Gemini](https://ai.google.dev/gemini-api/docs/pricing), [OpenAI](https://openai.com/api/pricing/), [Claude](https://claude.com/pricing#api).

## Impostazioni in `.env`

- Comuni: `JARVIS_PROVIDER` (`gemini`, `chatgpt`, `claude`), `JARVIS_CITY`, `JARVIS_STYLE`; con 1 o 0: `JARVIS_WEB_SEARCH`, `JARVIS_WAKE`, `JARVIS_ALERTS`, `JARVIS_FRAMES`, `JARVIS_DIARY`, `JARVIS_DUCK`, `JARVIS_MASKS`, `JARVIS_CLIPBOARD`, `JARVIS_STAY`. L'avvio con Windows si cambia solo dalle Impostazioni.
- Gemini: `GEMINI_API_KEY`, `JARVIS_VOICE`, `JARVIS_MODEL`, `JARVIS_VISION_MODEL`.
- ChatGPT: `OPENAI_API_KEY`, `JARVIS_OPENAI_VOICE`, `JARVIS_OPENAI_MODEL`, `JARVIS_OPENAI_TEXT_MODEL` (schermo e ricerca).
- Claude: `ANTHROPIC_API_KEY`, `JARVIS_CLAUDE_MODEL`.

## Per chi sviluppa

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

`jarvis/brain.py` tiene la conversazione, `gemini.py`, `chatgpt.py` e `claude.py` i collegamenti, `speech.py` ascolto e voce locali, `wake.py` la parola di attivazione, `tray.py` l'icona, `away.py` ed `ears.py` la vita a finestra chiusa, `alerts.py` gli avvisi, `dictation.py` la dettatura, `masks.py`, `chats.py`, `keys.py` e `uia.py` le maschere, `panels.py` i pannelli, `window.py` il browser, `registry.py` il cancello delle conferme, `tools/` gli strumenti, `web/` la finestra.
I test usano servizi finti: non consumano le chiavi. Se qualcosa non va, guarda `data/jarvis.log`.

## Licenza

[MIT](LICENSE). I modelli scaricati hanno la loro: Parakeet TDT 0.6B v3 di NVIDIA, convertito da istupakov, CC BY 4.0; Kokoro e Vosk Apache 2.0; Silero VAD MIT.
