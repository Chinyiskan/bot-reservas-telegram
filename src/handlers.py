"""Flujos conversacionales, menús con botones inline y comandos de administrador."""

import asyncio
import csv
import io
import logging
from datetime import date, timedelta
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.helpers import escape_markdown
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from src.config import (
    ADMIN_CHAT_IDS,
    BUSINESS_ADDRESS,
    BUSINESS_NAME,
    BUSINESS_PHONE,
    DAYS_ES,
    MONTHS_ES,
    SERVICES,
    SERVICES_BY_ID,
    today_local,
)
from src.database import BookingRepository
from src.google_sync import GoogleSyncService
from src.reminders import schedule_appointment_reminder

logger = logging.getLogger(__name__)

_ADMIN_ONLY_MSG = "🔒 Este comando es solo para el administrador del negocio."
_ADMIN_NOT_CONFIGURED_MSG = (
    "🔒 El panel de administrador está desactivado: define ADMIN_CHAT_IDS en el archivo .env "
    "con tu ID de Telegram y reinicia el bot."
)


def _md(value) -> str:
    """Escapa caracteres de Markdown en textos escritos por usuarios (nombre, teléfono...)."""
    return escape_markdown(str(value or ""), version=1)


# Estados de la conversación de agendamiento
CHOOSE_SERVICE, CHOOSE_DATE, CHOOSE_TIME, ENTER_NAME, ENTER_PHONE, CONFIRM = range(6)


def _format_date_button(d: date) -> str:
    return f"{DAYS_ES[d.weekday()]} {d.day} {MONTHS_ES[d.month]}"


def _main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Agendar nueva cita", callback_data="menu:book")],
        [
            InlineKeyboardButton("📋 Mis citas", callback_data="menu:my_bookings"),
            InlineKeyboardButton("💈 Servicios y precios", callback_data="menu:services"),
        ],
    ])


def build_handlers(repo: BookingRepository, google_sync: GoogleSyncService):
    """Construye y devuelve todos los handlers del bot."""

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user_first = _md(update.effective_user.first_name or "cliente")
        welcome = (
            f"👋 ¡Hola, *{user_first}*! Bienvenido a *{BUSINESS_NAME}*.\n\n"
            f"Aquí puedes agendar tu cita en menos de 1 minuto, sin esperas ni cruces de horario.\n"
            f"📍 {BUSINESS_ADDRESS}\n"
            f"📞 {BUSINESS_PHONE}\n\n"
            f"¿Qué deseas hacer hoy?"
        )
        await update.message.reply_text(welcome, parse_mode="Markdown", reply_markup=_main_menu_keyboard())
        return ConversationHandler.END

    async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        lines = [f"💈 *Servicios y Precios — {BUSINESS_NAME}*\n"]
        for s in SERVICES:
            lines.append(f"• {s.emoji} *{s.name}* — ${s.price_cop:,} COP ({s.duration_min} min)")
        lines.append("\nUsa /agendar para reservar tu horario.")
        text = "\n".join(lines)
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=_main_menu_keyboard())
        else:
            await update.message.reply_text(text, parse_mode="Markdown", reply_markup=_main_menu_keyboard())

    async def start_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        buttons = [
            [InlineKeyboardButton(s.label, callback_data=f"srv:{s.id}")]
            for s in SERVICES
        ]
        buttons.append([InlineKeyboardButton("❌ Cancelar", callback_data="cancel_flow")])
        markup = InlineKeyboardMarkup(buttons)
        text = "✂️ *Paso 1 de 4 — Elige el servicio que deseas agendar:*"

        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
        else:
            await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)
        return CHOOSE_SERVICE

    async def choose_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        service_id = query.data.split(":", 1)[1]
        service = SERVICES_BY_ID[service_id]
        context.user_data["service_id"] = service_id

        dates = repo.get_available_dates(count=6)
        buttons = []
        row = []
        for d in dates:
            row.append(InlineKeyboardButton(_format_date_button(d), callback_data=f"date:{d.isoformat()}"))
            if len(row) == 2:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("❌ Cancelar", callback_data="cancel_flow")])

        await query.edit_message_text(
            f"✅ Servicio elegido: *{service.name}* (${service.price_cop:,} COP)\n\n"
            f"📅 *Paso 2 de 4 — Selecciona el día:*",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return CHOOSE_DATE

    async def choose_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        date_iso = query.data.split(":", 1)[1]
        chosen_date = date.fromisoformat(date_iso)
        context.user_data["appointment_date"] = date_iso

        service_id = context.user_data["service_id"]
        slots = repo.get_available_slots(chosen_date, service_id)

        if not slots:
            await query.edit_message_text(
                f"😕 No quedan horarios disponibles para el *{_format_date_button(chosen_date)}*.\n"
                f"Usa /agendar para elegir otro día.",
                parse_mode="Markdown",
            )
            return ConversationHandler.END

        buttons = []
        row = []
        for slot in slots:
            row.append(InlineKeyboardButton(f"🕐 {slot}", callback_data=f"time:{slot}"))
            if len(row) == 3:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("❌ Cancelar", callback_data="cancel_flow")])

        await query.edit_message_text(
            f"📅 Día elegido: *{_format_date_button(chosen_date)}*\n\n"
            f"⏰ *Paso 3 de 4 — Elige una hora disponible:*",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return CHOOSE_TIME

    async def choose_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()
        chosen_time = query.data.split(":", 1)[1]
        context.user_data["start_time"] = chosen_time

        await query.edit_message_text(
            f"⏰ Hora elegida: *{chosen_time}*\n\n"
            f"👤 *Paso 4 de 4 — Escribe tu nombre completo* para registrar la reserva:",
            parse_mode="Markdown",
        )
        return ENTER_NAME

    async def enter_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        name = (update.message.text or "").strip()
        if len(name) < 2:
            await update.message.reply_text("Por favor escribe un nombre válido:")
            return ENTER_NAME
        context.user_data["customer_name"] = name
        await update.message.reply_text("📱 Ahora escribe tu *número de celular / WhatsApp*:", parse_mode="Markdown")
        return ENTER_PHONE

    async def enter_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        phone = (update.message.text or "").strip()
        if len(phone) < 7:
            await update.message.reply_text("Por favor ingresa un número de teléfono válido:")
            return ENTER_PHONE
        context.user_data["customer_phone"] = phone

        service = SERVICES_BY_ID[context.user_data["service_id"]]
        chosen_date = date.fromisoformat(context.user_data["appointment_date"])
        start_time = context.user_data["start_time"]

        summary = (
            f"📋 *Confirma los datos de tu cita:*\n\n"
            f"• *Servicio:* {service.emoji} {service.name}\n"
            f"• *Valor:* ${service.price_cop:,} COP ({service.duration_min} min)\n"
            f"• *Fecha:* {_format_date_button(chosen_date)} ({chosen_date.isoformat()})\n"
            f"• *Hora:* {start_time}\n"
            f"• *Cliente:* {_md(context.user_data['customer_name'])}\n"
            f"• *Teléfono:* {_md(phone)}\n\n"
            f"¿Confirmamos tu reserva?"
        )
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Confirmar cita", callback_data="confirm:yes"),
                InlineKeyboardButton("❌ Cancelar", callback_data="cancel_flow"),
            ]
        ])
        await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=keyboard)
        return CONFIRM

    async def confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        query = update.callback_query
        await query.answer()

        user = update.effective_user
        try:
            appt = repo.create_appointment(
                telegram_user_id=user.id,
                telegram_username=user.username or "",
                customer_name=context.user_data["customer_name"],
                customer_phone=context.user_data["customer_phone"],
                service_id=context.user_data["service_id"],
                appointment_date=date.fromisoformat(context.user_data["appointment_date"]),
                start_time=context.user_data["start_time"],
            )
        except ValueError as exc:
            await query.edit_message_text(f"⚠️ {exc}\n\nUsa /agendar para intentar de nuevo.")
            return ConversationHandler.END

        event_id = await asyncio.to_thread(google_sync.sync_new_appointment, appt)
        if event_id:
            repo.update_google_event_id(appt["id"], event_id)

        schedule_appointment_reminder(context.job_queue, appt, repo)

        confirmation = (
            f"🎉 *¡Cita confirmada con éxito!*\n\n"
            f"• *Código:* `{appt['booking_code']}`\n"
            f"• *Servicio:* {appt['service_name']} (${appt['price_cop']:,} COP)\n"
            f"• *Fecha:* {appt['appointment_date']}\n"
            f"• *Horario:* {appt['start_time']} - {appt['end_time']}\n"
            f"• *Dirección:* {BUSINESS_ADDRESS}\n\n"
            f"⏰ Te enviaremos un recordatorio automático antes de tu cita.\n"
            f"Para ver o cancelar tus citas, escribe /miscitas."
        )
        await query.edit_message_text(confirmation, parse_mode="Markdown")

        for admin_id in ADMIN_CHAT_IDS:
            if admin_id != user.id:
                try:
                    await context.bot.send_message(
                        chat_id=admin_id,
                        text=(
                            f"📥 *Nueva cita agendada*\n"
                            f"• `{appt['booking_code']}` | {appt['appointment_date']} {appt['start_time']}\n"
                            f"• Cliente: {_md(appt['customer_name'])} ({_md(appt['customer_phone'])})\n"
                            f"• Servicio: {appt['service_name']}"
                        ),
                        parse_mode="Markdown",
                    )
                except Exception as exc:
                    logger.warning("No se pudo avisar al administrador %s: %s", admin_id, exc)

        context.user_data.clear()
        return ConversationHandler.END

    async def cancel_flow(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data.clear()
        msg = "Operación cancelada. Cuando quieras agendar, usa /agendar."
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return ConversationHandler.END

    async def my_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = update.effective_user.id
        appts = repo.get_user_appointments(user_id)

        if not appts:
            text = "📋 No tienes citas próximas agendadas.\nUsa /agendar para reservar un espacio."
            if update.callback_query:
                await update.callback_query.answer()
                await update.callback_query.edit_message_text(text, reply_markup=_main_menu_keyboard())
            else:
                await update.message.reply_text(text, reply_markup=_main_menu_keyboard())
            return

        lines = ["📋 *Tus próximas citas:*\n"]
        buttons = []
        for a in appts:
            lines.append(
                f"• `{a['booking_code']}` — *{a['appointment_date']}* a las *{a['start_time']}*\n"
                f"  {a['service_name']} (${a['price_cop']:,} COP)"
            )
            buttons.append([
                InlineKeyboardButton(
                    f"🗑️ Cancelar {a['booking_code']} ({a['appointment_date']} {a['start_time']})",
                    callback_data=f"cancel_appt:{a['booking_code']}",
                )
            ])

        markup = InlineKeyboardMarkup(buttons)
        text = "\n".join(lines)
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
        else:
            await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)

    async def handle_cancel_appointment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        booking_code = query.data.split(":", 1)[1]
        cancelled = repo.cancel_appointment(booking_code, telegram_user_id=update.effective_user.id)

        if not cancelled:
            await query.edit_message_text("No se encontró esa cita o ya estaba cancelada.")
            return

        await asyncio.to_thread(google_sync.sync_cancellation, cancelled)
        await query.edit_message_text(
            f"❌ Tu cita `{booking_code}` ({cancelled['appointment_date']} {cancelled['start_time']}) fue cancelada.\n"
            f"El horario quedó liberado automáticamente.",
            parse_mode="Markdown",
        )

    async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = update.effective_user.id
        if user_id not in ADMIN_CHAT_IDS:
            await update.message.reply_text(_ADMIN_ONLY_MSG if ADMIN_CHAT_IDS else _ADMIN_NOT_CONFIGURED_MSG)
            return

        today = today_local()
        tomorrow = today + timedelta(days=1)
        today_list = repo.get_appointments_by_date(today)
        tomorrow_list = repo.get_appointments_by_date(tomorrow)

        def _fmt(items: list[dict], title: str) -> str:
            if not items:
                return f"*{title}:* Sin citas registradas."
            rows = [f"*{title} ({len(items)}):*"]
            for a in items:
                rows.append(f"• {a['start_time']} — {_md(a['customer_name'])} ({a['service_name']}) `{a['booking_code']}`")
            return "\n".join(rows)

        text = (
            f"🛠️ *Panel del Dueño — {BUSINESS_NAME}*\n\n"
            f"{_fmt(today_list, f'Hoy {today.isoformat()}')}\n\n"
            f"{_fmt(tomorrow_list, f'Mañana {tomorrow.isoformat()}')}\n\n"
            f"Comandos útiles:\n"
            f"• /exportar — Descargar toda la agenda en CSV\n"
            f"• /demo_recordatorio — Enviar un recordatorio de prueba en 5 seg (modo demo)"
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    async def export_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = update.effective_user.id
        if user_id not in ADMIN_CHAT_IDS:
            await update.message.reply_text(_ADMIN_ONLY_MSG if ADMIN_CHAT_IDS else _ADMIN_NOT_CONFIGURED_MSG)
            return

        appts = repo.get_all_appointments()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Codigo", "Fecha", "Inicio", "Fin", "Cliente", "Telefono", "Servicio", "Precio_COP", "Estado"])
        for a in appts:
            writer.writerow([
                a["booking_code"], a["appointment_date"], a["start_time"], a["end_time"],
                a["customer_name"], a["customer_phone"], a["service_name"], a["price_cop"], a["status"],
            ])

        bio = io.BytesIO(output.getvalue().encode("utf-8-sig"))
        bio.name = f"agenda_{today_local().isoformat()}.csv"
        await update.message.reply_document(document=bio, caption="📊 Agenda exportada lista para Excel / Google Sheets.")

    async def demo_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Modo demo: envía en 5 segundos el recordatorio de la próxima cita del usuario."""
        appts = repo.get_user_appointments(update.effective_user.id)
        if not appts:
            await update.message.reply_text("Primero agenda una cita con /agendar para probar el recordatorio.")
            return
        schedule_appointment_reminder(context.job_queue, appts[0], repo, demo_seconds=5)
        await update.message.reply_text("⏱️ Recordatorio de demostración programado: llegará en 5 segundos.")

    booking_conv = ConversationHandler(
        entry_points=[
            CommandHandler("agendar", start_booking),
            CallbackQueryHandler(start_booking, pattern="^menu:book$"),
        ],
        states={
            CHOOSE_SERVICE: [CallbackQueryHandler(choose_service, pattern="^srv:")],
            CHOOSE_DATE: [CallbackQueryHandler(choose_date, pattern="^date:")],
            CHOOSE_TIME: [CallbackQueryHandler(choose_time, pattern="^time:")],
            ENTER_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, enter_name)],
            ENTER_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, enter_phone)],
            CONFIRM: [CallbackQueryHandler(confirm_booking, pattern="^confirm:yes$")],
        },
        fallbacks=[
            CallbackQueryHandler(cancel_flow, pattern="^cancel_flow$"),
            CommandHandler("cancelar", cancel_flow),
        ],
        allow_reentry=True,
    )

    return [
        CommandHandler("start", start),
        CommandHandler("servicios", show_services),
        CommandHandler("miscitas", my_appointments),
        CommandHandler("admin", admin_panel),
        CommandHandler("exportar", export_csv),
        CommandHandler("demo_recordatorio", demo_reminder),
        CallbackQueryHandler(show_services, pattern="^menu:services$"),
        CallbackQueryHandler(my_appointments, pattern="^menu:my_bookings$"),
        CallbackQueryHandler(handle_cancel_appointment, pattern="^cancel_appt:"),
        booking_conv,
    ]
