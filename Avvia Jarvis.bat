@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Prima preparazione, qualche minuto...
  py -3.11 -m venv .venv || python -m venv .venv
  .venv\Scripts\python -m pip install -q -r requirements.txt || (rmdir /s /q .venv & echo Installazione non riuscita: controlla la connessione. & pause & exit /b 1)
  copy /y requirements.txt .venv >nul
)
fc /b requirements.txt .venv\requirements.txt >nul 2>&1 || (
  echo Aggiorno le librerie, qualche minuto...
  .venv\Scripts\python -m pip install -q -r requirements.txt && copy /y requirements.txt .venv >nul || echo Aggiornamento non riuscito: ChatGPT, Claude o il browser potrebbero non funzionare.
)
if not exist models\vosk-model-small-it-0.22 .venv\Scripts\python -m jarvis.wake || echo Attivazione a voce non scaricata: il resto funziona lo stesso.
start "" .venv\Scripts\pythonw.exe -m jarvis
