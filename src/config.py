"""Configuración centralizada del negocio, catálogo de servicios y horarios."""

import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "reservas.db"

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "Barbería Estilo Urbano")
BUSINESS_ADDRESS = os.getenv("BUSINESS_ADDRESS", "Calle 15 # 4-32, Centro")
BUSINESS_PHONE = os.getenv("BUSINESS_PHONE", "+57 314 000 0000")
TIMEZONE = os.getenv("TIMEZONE", "America/Bogota")


def now_local() -> datetime:
    """Hora actual del negocio (según TIMEZONE), sin zona horaria adjunta."""
    return datetime.now(ZoneInfo(TIMEZONE)).replace(tzinfo=None)


def today_local() -> date:
    return now_local().date()

ADMIN_CHAT_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_CHAT_IDS", "").split(",")
    if x.strip().isdigit()
}

REMINDER_MINUTES_BEFORE = int(os.getenv("REMINDER_MINUTES_BEFORE", "120"))

GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "").strip()
GOOGLE_WORKSHEET_NAME = os.getenv("GOOGLE_WORKSHEET_NAME", "Citas").strip()
GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "").strip()

# Horario de atención: Lunes (0) a Sábado (5). Domingo (6) cerrado.
OPEN_HOUR = 9
CLOSE_HOUR = 19
SLOT_INTERVAL_MINUTES = 30
CLOSED_WEEKDAYS = {6}  # 6 = Domingo


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    duration_min: int
    price_cop: int
    emoji: str

    @property
    def label(self) -> str:
        return f"{self.emoji} {self.name} — ${self.price_cop:,} ({self.duration_min} min)"


SERVICES: list[Service] = [
    Service("corte", "Corte Clásico", 30, 25000, "✂️"),
    Service("corte_barba", "Corte + Barba", 60, 40000, "💈"),
    Service("barba", "Perfilado de Barba", 30, 18000, "🪒"),
    Service("tinte", "Colorimetría / Tinte", 60, 55000, "🎨"),
    Service("limpieza", "Limpieza Facial Express", 30, 30000, "🧖"),
]

SERVICES_BY_ID: dict[str, Service] = {s.id: s for s in SERVICES}

DAYS_ES = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MONTHS_ES = [
    "", "Ene", "Feb", "Mar", "Abr", "May", "Jun",
    "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"
]
