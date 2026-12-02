"""Programación de recordatorios automáticos con JobQueue de python-telegram-bot."""

import logging
from datetime import datetime, timedelta

from telegram.ext import ContextTypes, JobQueue
from telegram.helpers import escape_markdown

from src.config import BUSINESS_ADDRESS, BUSINESS_NAME, REMINDER_MINUTES_BEFORE, now_local

logger = logging.getLogger(__name__)


async def send_reminder_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envía el mensaje de recordatorio al cliente antes de su cita."""
    job_data = context.job.data
    appt = job_data["appointment"]
    repo = job_data["repo"]

    text = (
        f"⏰ *Recordatorio de tu cita en {BUSINESS_NAME}*\n\n"
        f"Hola *{escape_markdown(appt['customer_name'], version=1)}*, te recordamos tu reserva:\n"
        f"• *Servicio:* {appt['service_name']}\n"
        f"• *Fecha:* {appt['appointment_date']}\n"
        f"• *Hora:* {appt['start_time']} - {appt['end_time']}\n"
        f"• *Código:* `{appt['booking_code']}`\n"
        f"• *Dirección:* {BUSINESS_ADDRESS}\n\n"
        f"Si necesitas cancelar, usa /miscitas."
    )
    try:
        await context.bot.send_message(
            chat_id=appt["telegram_user_id"],
            text=text,
            parse_mode="Markdown",
        )
        repo.mark_reminder_sent(appt["id"])
    except Exception as exc:
        logger.error("No se pudo enviar recordatorio de %s: %s", appt["booking_code"], exc)


def schedule_appointment_reminder(
    job_queue: JobQueue | None,
    appt: dict,
    repo,
    demo_seconds: int | None = None,
) -> bool:
    """Programa el recordatorio. Si `demo_seconds` se define, se dispara en esos segundos.

    Devuelve True si quedó programado.
    """
    if not job_queue:
        return False

    if demo_seconds is not None:
        delay = max(1, demo_seconds)
    else:
        appt_dt = datetime.strptime(f"{appt['appointment_date']} {appt['start_time']}", "%Y-%m-%d %H:%M")
        reminder_dt = appt_dt - timedelta(minutes=REMINDER_MINUTES_BEFORE)
        delay = (reminder_dt - now_local()).total_seconds()
        if delay <= 0:
            return False

    job_queue.run_once(
        send_reminder_job,
        when=delay,
        name=f"reminder_{appt['booking_code']}",
        data={"appointment": appt, "repo": repo},
    )
    return True


def restore_pending_reminders(job_queue: JobQueue | None, repo) -> int:
    """Reprograma los recordatorios pendientes (los jobs viven en memoria y se pierden al reiniciar)."""
    restored = 0
    for appt in repo.get_pending_reminders():
        if schedule_appointment_reminder(job_queue, appt, repo):
            restored += 1
    return restored
