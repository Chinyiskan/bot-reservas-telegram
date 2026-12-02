"""Persistencia en SQLite y motor de disponibilidad anti-cruce de citas."""

import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from src.config import (
    CLOSED_WEEKDAYS,
    CLOSE_HOUR,
    DB_PATH,
    OPEN_HOUR,
    SERVICES_BY_ID,
    SLOT_INTERVAL_MINUTES,
    now_local,
    today_local,
)


class BookingRepository:
    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = str(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_code TEXT UNIQUE NOT NULL,
                    telegram_user_id INTEGER NOT NULL,
                    telegram_username TEXT DEFAULT '',
                    customer_name TEXT NOT NULL,
                    customer_phone TEXT NOT NULL,
                    service_id TEXT NOT NULL,
                    service_name TEXT NOT NULL,
                    duration_min INTEGER NOT NULL,
                    price_cop INTEGER NOT NULL,
                    appointment_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Confirmada',
                    google_event_id TEXT DEFAULT '',
                    reminder_sent INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_appointments_date_status
                ON appointments (appointment_date, status)
                """
            )

    @staticmethod
    def _to_minutes(hhmm: str) -> int:
        h, m = map(int, hhmm.split(":"))
        return h * 60 + m

    @staticmethod
    def _from_minutes(total_min: int) -> str:
        return f"{total_min // 60:02d}:{total_min % 60:02d}"

    def get_available_dates(self, start_from: date | None = None, count: int = 7) -> list[date]:
        """Devuelve los próximos `count` días hábiles en los que el negocio abre."""
        current = start_from or today_local()
        available: list[date] = []
        while len(available) < count:
            if current.weekday() not in CLOSED_WEEKDAYS:
                available.append(current)
            current += timedelta(days=1)
        return available

    def get_available_slots(
        self,
        target_date: date,
        service_id: str,
        now: datetime | None = None,
    ) -> list[str]:
        """Calcula los horarios libres sin cruces considerando la duración del servicio."""
        if target_date.weekday() in CLOSED_WEEKDAYS:
            return []

        service = SERVICES_BY_ID.get(service_id)
        if not service:
            raise ValueError(f"Servicio no válido: {service_id}")

        date_str = target_date.strftime("%Y-%m-%d")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT start_time, end_time
                FROM appointments
                WHERE appointment_date = ? AND status = 'Confirmada'
                """,
                (date_str,),
            ).fetchall()

        occupied = [(self._to_minutes(r["start_time"]), self._to_minutes(r["end_time"])) for r in rows]

        now_dt = now or now_local()
        min_start_min = OPEN_HOUR * 60
        if target_date == now_dt.date():
            # Dejar al menos 30 minutos de margen si reservan para hoy
            cutoff = now_dt.hour * 60 + now_dt.minute + 30
            min_start_min = max(min_start_min, cutoff)

        close_min = CLOSE_HOUR * 60
        slots: list[str] = []

        cursor = OPEN_HOUR * 60
        while cursor + service.duration_min <= close_min:
            if cursor >= min_start_min:
                candidate_end = cursor + service.duration_min
                has_conflict = any(
                    not (candidate_end <= occ_start or cursor >= occ_end)
                    for occ_start, occ_end in occupied
                )
                if not has_conflict:
                    slots.append(self._from_minutes(cursor))
            cursor += SLOT_INTERVAL_MINUTES

        return slots

    def create_appointment(
        self,
        telegram_user_id: int,
        telegram_username: str,
        customer_name: str,
        customer_phone: str,
        service_id: str,
        appointment_date: date,
        start_time: str,
        now: datetime | None = None,
    ) -> dict:
        """Crea una cita verificando nuevamente que el horario no esté ocupado."""
        service = SERVICES_BY_ID.get(service_id)
        if not service:
            raise ValueError(f"Servicio no válido: {service_id}")

        available = self.get_available_slots(appointment_date, service_id, now=now)
        if start_time not in available:
            raise ValueError("Ese horario acaba de ser ocupado o no está disponible. Elige otra hora.")

        start_min = self._to_minutes(start_time)
        end_time = self._from_minutes(start_min + service.duration_min)
        date_str = appointment_date.strftime("%Y-%m-%d")
        created_at = (now or now_local()).strftime("%Y-%m-%d %H:%M:%S")

        start_min_new = start_min
        end_min_new = start_min + service.duration_min

        with self._connect() as conn:
            # Bloquea escrituras concurrentes y vuelve a verificar el cruce dentro de la transacción
            conn.execute("BEGIN IMMEDIATE")
            taken = conn.execute(
                "SELECT start_time, end_time FROM appointments WHERE appointment_date = ? AND status = 'Confirmada'",
                (date_str,),
            ).fetchall()
            for r in taken:
                if not (end_min_new <= self._to_minutes(r["start_time"]) or start_min_new >= self._to_minutes(r["end_time"])):
                    raise ValueError("Ese horario acaba de ser ocupado o no está disponible. Elige otra hora.")
            cur = conn.execute(
                """
                INSERT INTO appointments (
                    booking_code, telegram_user_id, telegram_username,
                    customer_name, customer_phone, service_id, service_name,
                    duration_min, price_cop, appointment_date, start_time,
                    end_time, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmada', ?)
                """,
                (
                    "TEMP",
                    telegram_user_id,
                    telegram_username or "",
                    customer_name.strip(),
                    customer_phone.strip(),
                    service.id,
                    service.name,
                    service.duration_min,
                    service.price_cop,
                    date_str,
                    start_time,
                    end_time,
                    created_at,
                ),
            )
            row_id = cur.lastrowid
            booking_code = f"CIT-{appointment_date.strftime('%m%d')}-{row_id:03d}"
            conn.execute(
                "UPDATE appointments SET booking_code = ? WHERE id = ?",
                (booking_code, row_id),
            )
            row = conn.execute("SELECT * FROM appointments WHERE id = ?", (row_id,)).fetchone()
            return dict(row)

    def update_google_event_id(self, appointment_id: int, event_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE appointments SET google_event_id = ? WHERE id = ?",
                (event_id, appointment_id),
            )

    def mark_reminder_sent(self, appointment_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE appointments SET reminder_sent = 1 WHERE id = ?",
                (appointment_id,),
            )

    def get_pending_reminders(self, now: datetime | None = None) -> list[dict]:
        """Citas confirmadas, futuras y sin recordatorio enviado (para reprogramar tras un reinicio)."""
        today = (now or now_local()).strftime("%Y-%m-%d")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM appointments
                WHERE status = 'Confirmada' AND reminder_sent = 0 AND appointment_date >= ?
                ORDER BY appointment_date ASC, start_time ASC
                """,
                (today,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_user_appointments(self, telegram_user_id: int, from_date: date | None = None) -> list[dict]:
        cutoff = (from_date or today_local()).strftime("%Y-%m-%d")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM appointments
                WHERE telegram_user_id = ? AND status = 'Confirmada' AND appointment_date >= ?
                ORDER BY appointment_date ASC, start_time ASC
                """,
                (telegram_user_id, cutoff),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_appointments_by_date(self, target_date: date) -> list[dict]:
        date_str = target_date.strftime("%Y-%m-%d")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM appointments
                WHERE appointment_date = ? AND status = 'Confirmada'
                ORDER BY start_time ASC
                """,
                (date_str,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_appointments(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM appointments ORDER BY appointment_date DESC, start_time DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def cancel_appointment(self, booking_code: str, telegram_user_id: int | None = None) -> dict | None:
        with self._connect() as conn:
            if telegram_user_id is not None:
                row = conn.execute(
                    "SELECT * FROM appointments WHERE booking_code = ? AND telegram_user_id = ? AND status = 'Confirmada'",
                    (booking_code, telegram_user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM appointments WHERE booking_code = ? AND status = 'Confirmada'",
                    (booking_code,),
                ).fetchone()

            if not row:
                return None

            conn.execute(
                "UPDATE appointments SET status = 'Cancelada' WHERE id = ?",
                (row["id"],),
            )
            updated = conn.execute("SELECT * FROM appointments WHERE id = ?", (row["id"],)).fetchone()
            return dict(updated)
