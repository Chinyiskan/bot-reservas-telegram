"""Sincronización automática con Google Sheets y Google Calendar (opcional)."""

import logging
from pathlib import Path

from src.config import (
    BUSINESS_ADDRESS,
    BUSINESS_NAME,
    GOOGLE_CALENDAR_ID,
    GOOGLE_CREDENTIALS_FILE,
    GOOGLE_SHEET_ID,
    GOOGLE_WORKSHEET_NAME,
    TIMEZONE,
)

logger = logging.getLogger(__name__)

SHEET_HEADERS = [
    "Código",
    "Fecha",
    "Hora Inicio",
    "Hora Fin",
    "Cliente",
    "Teléfono",
    "Servicio",
    "Precio (COP)",
    "Estado",
    "Usuario Telegram",
    "Creado",
]


class GoogleSyncService:
    """Sincroniza citas con Google Sheets y/o Google Calendar si están configurados."""

    def __init__(self):
        self.creds_path = Path(GOOGLE_CREDENTIALS_FILE)
        self.sheets_enabled = bool(GOOGLE_SHEET_ID and self.creds_path.exists())
        self.calendar_enabled = bool(GOOGLE_CALENDAR_ID and self.creds_path.exists())

    def _get_worksheet(self):
        import gspread
        from google.oauth2.service_account import Credentials

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_file(str(self.creds_path), scopes=scopes)
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key(GOOGLE_SHEET_ID)
        try:
            ws = spreadsheet.worksheet(GOOGLE_WORKSHEET_NAME)
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(title=GOOGLE_WORKSHEET_NAME, rows=500, cols=len(SHEET_HEADERS))

        if not ws.row_values(1):
            ws.append_row(SHEET_HEADERS)
        return ws

    def _get_calendar_service(self):
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build

        scopes = ["https://www.googleapis.com/auth/calendar"]
        creds = Credentials.from_service_account_file(str(self.creds_path), scopes=scopes)
        return build("calendar", "v3", credentials=creds)

    def sync_new_appointment(self, appt: dict) -> str:
        """Agrega la cita a Google Sheets y crea el evento en Google Calendar. Devuelve event_id si aplica."""
        event_id = ""

        if self.sheets_enabled:
            try:
                ws = self._get_worksheet()
                ws.append_row([
                    appt["booking_code"],
                    appt["appointment_date"],
                    appt["start_time"],
                    appt["end_time"],
                    appt["customer_name"],
                    appt["customer_phone"],
                    appt["service_name"],
                    appt["price_cop"],
                    appt["status"],
                    f"@{appt['telegram_username']}" if appt["telegram_username"] else str(appt["telegram_user_id"]),
                    appt["created_at"],
                ])
                logger.info("Cita %s sincronizada en Google Sheets.", appt["booking_code"])
            except Exception as exc:
                logger.error("Error sincronizando con Google Sheets: %s", exc)

        if self.calendar_enabled:
            try:
                service = self._get_calendar_service()
                event_body = {
                    "summary": f"{appt['service_name']} — {appt['customer_name']}",
                    "location": f"{BUSINESS_NAME}, {BUSINESS_ADDRESS}",
                    "description": (
                        f"Código: {appt['booking_code']}\n"
                        f"Cliente: {appt['customer_name']}\n"
                        f"Teléfono: {appt['customer_phone']}\n"
                        f"Valor: ${appt['price_cop']:,} COP"
                    ),
                    "start": {
                        "dateTime": f"{appt['appointment_date']}T{appt['start_time']}:00",
                        "timeZone": TIMEZONE,
                    },
                    "end": {
                        "dateTime": f"{appt['appointment_date']}T{appt['end_time']}:00",
                        "timeZone": TIMEZONE,
                    },
                }
                created = service.events().insert(calendarId=GOOGLE_CALENDAR_ID, body=event_body).execute()
                event_id = created.get("id", "")
                logger.info("Cita %s creada en Google Calendar (%s).", appt["booking_code"], event_id)
            except Exception as exc:
                logger.error("Error creando evento en Google Calendar: %s", exc)

        return event_id

    def sync_cancellation(self, appt: dict) -> None:
        """Marca como Cancelada en Google Sheets y elimina el evento en Google Calendar."""
        if self.sheets_enabled:
            try:
                ws = self._get_worksheet()
                cell = ws.find(appt["booking_code"])
                if cell:
                    ws.update_cell(cell.row, 9, "Cancelada")
                    logger.info("Cita %s actualizada a Cancelada en Google Sheets.", appt["booking_code"])
            except Exception as exc:
                logger.error("Error actualizando cancelación en Google Sheets: %s", exc)

        if self.calendar_enabled and appt.get("google_event_id"):
            try:
                service = self._get_calendar_service()
                service.events().delete(
                    calendarId=GOOGLE_CALENDAR_ID,
                    eventId=appt["google_event_id"],
                ).execute()
                logger.info("Evento %s eliminado de Google Calendar.", appt["google_event_id"])
            except Exception as exc:
                logger.error("Error eliminando evento de Google Calendar: %s", exc)
