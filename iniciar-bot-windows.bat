@echo off
cd /d "%~dp0"
if not exist .env (
  copy .env.example .env >nul
  echo Se creo el archivo .env. Pega tu TELEGRAM_BOT_TOKEN, guarda y cierra el Bloc de notas.
  notepad .env
)
if not exist .venv py -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
echo Bot iniciando. Deja esta ventana abierta mientras haces pruebas. Ctrl+C para detenerlo.
python bot.py
pause
