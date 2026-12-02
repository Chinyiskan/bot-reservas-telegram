"""Punto de entrada principal del Bot de Telegram para Reservas y Citas."""

import logging
import sys

from telegram.ext import Application, ContextTypes

from src.config import BUSINESS_NAME, TELEGRAM_BOT_TOKEN
from src.database import BookingRepository
from src.google_sync import GoogleSyncService
from src.handlers import build_handlers
from src.reminders import restore_pending_reminders

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
# Evita que httpx escriba el token del bot en los logs (aparece en la URL de cada petición)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Error no controlado: %s", context.error, exc_info=context.error)


def main() -> None:
    if not TELEGRAM_BOT_TOKEN:
        logger.error("Falta TELEGRAM_BOT_TOKEN en tu archivo .env. Copia .env.example a .env y coloca tu token.")
        sys.exit(1)

    repo = BookingRepository()
    google_sync = GoogleSyncService()

    async def post_init(application: Application) -> None:
        restored = restore_pending_reminders(application.job_queue, repo)
        logger.info("Recordatorios pendientes reprogramados: %d", restored)

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).post_init(post_init).build()
    for handler in build_handlers(repo, google_sync):
        app.add_handler(handler)
    app.add_error_handler(on_error)

    logger.info("Bot de reservas iniciado para: %s", BUSINESS_NAME)
    logger.info("Google Sheets activo: %s | Google Calendar activo: %s", google_sync.sheets_enabled, google_sync.calendar_enabled)
    app.run_polling()


if __name__ == "__main__":
    main()
