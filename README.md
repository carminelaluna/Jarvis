# Jarvis

Assistente vocale per Windows ispirato al J.A.R.V.I.S. di Iron Man. Lo chiami per nome, gli parli in italiano o in un'altra lingua, e agisce sul computer.

![La finestra di Jarvis: una sfera ambrata al centro, gli strumenti a sinistra e le attività a destra](docs/schermata.png)

> Progetto amatoriale, non collegato a Marvel, Disney o Google.

## Avviarlo

Servono Windows 10 o 11, [Python 3.11 o 3.12](https://www.python.org/downloads/), Microsoft Edge e una chiave [Google Gemini](https://aistudio.google.com/apikey).

1. Scarica la repo e fai doppio clic su `Avvia Jarvis.bat`. La prima volta installa ciò che serve nella cartella stessa e scarica 48 MB.
2. Incolla la chiave nella finestra che si apre.
3. Consenti il microfono, poi di' «Jarvis» seguito dalla richiesta. In alternativa premi «Parla con Jarvis» o Ctrl+Alt+J.

Chiudendo la finestra, Jarvis si spegne dopo qualche secondo.

## Cosa sa fare

| | Strumenti |
|---|---|
| Computer | app, siti, finestre, musica, volume, luminosità, stato, blocco e spegnimento, comandi PowerShell |
| File | cerca, apre, copia, sposta, rinomina, Cestino, annulla. Solo in Desktop, Documenti, Download, Immagini, Musica, Video |
| Giornata | ora, meteo, timer e promemoria, briefing, memoria, ricerca Google |
| Schermo | lo guarda quando glielo chiedi |

**Chiedono sempre un clic su «Conferma»**: Cestino, chiusura di finestre, sospensione, spegnimento, riavvio, comandi PowerShell, apertura di file che possono eseguire programmi. Il modello non può confermare da solo e la voce non basta.

## Leggere lo schermo

Gli anelli mostrano dati veri. Dal centro: il nucleo segue la voce, i raggi sono le frequenze di chi parla, le tacche sono i secondi, gli archi esterni processore, memoria e batteria. Ambra è Jarvis, azzurro sei tu, rosso aspetta una tua conferma.

## Attivazione a voce

- Vale mentre la finestra è aperta, anche ridotta a icona. Si spegne con l'interruttore in alto.
- Va detto all'italiana, «giàrvis». Una pronuncia inglese marcata non viene riconosciuta, e con molto rumore può mancare.
- Dopo 30 secondi di silenzio la conversazione si chiude e torna in attesa.
- Usa [Vosk](https://alphacephei.com/vosk/) con il modello italiano piccolo (licenza Apache 2.0).

## Privacy e costi

- In attesa della parola «Jarvis» il microfono è aperto, ma l'audio resta sul computer e non viene salvato.
- A Google vanno: la voce durante una conversazione (più 1,6 secondi prima della parola «Jarvis»), i ricordi salvati, i risultati degli strumenti, lo schermo solo su richiesta.
- La città scelta va a [Open-Meteo](https://open-meteo.com/) per il meteo.
- Chiave in `.env`, ricordi, promemoria e log in `data/`: solo su questo computer, esclusi da git, non cifrati.
- L'uso di Gemini segue i prezzi e le condizioni di Google per la tua chiave: [prezzi](https://ai.google.dev/gemini-api/docs/pricing), [condizioni](https://ai.google.dev/gemini-api/terms).

## Impostazioni in `.env`

`GEMINI_API_KEY`, `JARVIS_CITY`, `JARVIS_VOICE`, `JARVIS_MODEL`, `JARVIS_VISION_MODEL`, `JARVIS_GOOGLE_SEARCH` e `JARVIS_WAKE` (1 o 0).

## Per chi sviluppa

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

`jarvis/brain.py` è la voce, `wake.py` la parola di attivazione, `registry.py` il cancello delle conferme, `tools/` gli strumenti, `web/` la finestra.
I test usano un Gemini finto (`tests/fake_live.py`): non consumano la chiave. Se qualcosa non va, guarda `data/jarvis.log`.

## Licenza

[MIT](LICENSE).
