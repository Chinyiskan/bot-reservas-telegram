"""Pruebas de seguridad y robustez de los handlers y del motor de reservas."""

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from telegram.ext import CommandHandler, ConversationHandler

from src.database import BookingRepository
from src.handlers import ENTER_PHONE, build_handlers
from src.reminders import restore_pending_reminders


def _fake_update(user_id=1, text="", first_name="Ana"):
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, first_name=first_name, username="ana"),
        message=SimpleNamespace(text=text, reply_text=AsyncMock(), reply_document=AsyncMock()),
        callback_query=None,
    )


class HandlerTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = BookingRepository(Path(self.tmp.name) / "t.db")
        self.handlers = build_handlers(self.repo, MagicMock())

    def tearDown(self):
        self.tmp.cleanup()

    def _command(self, name):
        for h in self.handlers:
            if isinstance(h, CommandHandler) and name in h.commands:
                return h.callback
        raise AssertionError(f"No existe el comando {name}")

    def _conversation(self):
        return next(h for h in self.handlers if isinstance(h, ConversationHandler))


class TestAdminAccess(HandlerTestCase):
    async def test_admin_commands_denied_when_no_admin_configured(self):
        """Sin ADMIN_CHAT_IDS nadie debe poder ver ni exportar la agenda (antes quedaba abierto a todos)."""
        with patch("src.handlers.ADMIN_CHAT_IDS", set()):
            for cmd in ("admin", "exportar"):
                update = _fake_update(user_id=999)
                await self._command(cmd)(update, SimpleNamespace(user_data={}))
                update.message.reply_document.assert_not_called()
                sent = update.message.reply_text.call_args.args[0]
                self.assertIn("ADMIN_CHAT_IDS", sent)

    async def test_admin_commands_denied_to_other_users(self):
        with patch("src.handlers.ADMIN_CHAT_IDS", {42}):
            update = _fake_update(user_id=7)
            await self._command("exportar")(update, SimpleNamespace(user_data={}))
            update.message.reply_document.assert_not_called()
            self.assertIn("administrador", update.message.reply_text.call_args.args[0])

    async def test_admin_can_export(self):
        with patch("src.handlers.ADMIN_CHAT_IDS", {42}):
            update = _fake_update(user_id=42)
            await self._command("exportar")(update, SimpleNamespace(user_data={}))
            update.message.reply_document.assert_called_once()


class TestMarkdownEscaping(HandlerTestCase):
    async def test_customer_name_is_escaped_in_summary(self):
        enter_phone = self._conversation().states[ENTER_PHONE][0].callback
        context = SimpleNamespace(user_data={
            "service_id": "corte",
            "appointment_date": "2026-12-07",
            "start_time": "10:00",
            "customer_name": "Juan_*[Pérez]",
        })
        update = _fake_update(text="3105551234")
        await enter_phone(update, context)
        summary = update.message.reply_text.call_args.args[0]
        self.assertIn("Juan\\_\\*\\[Pérez]", summary)


class TestBookingRobustness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = BookingRepository(Path(self.tmp.name) / "t.db")
        self.monday = date(2026, 12, 7)
        self.ref_now = datetime(2026, 12, 6, 10, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def _book(self, user_id, start="10:00", service="corte"):
        return self.repo.create_appointment(
            telegram_user_id=user_id, telegram_username="u", customer_name="Cliente",
            customer_phone="3001112233", service_id=service,
            appointment_date=self.monday, start_time=start, now=self.ref_now,
        )

    def test_conflict_is_rejected_inside_transaction_even_if_slot_list_is_stale(self):
        """Simula dos clientes que vieron el mismo horario libre: el segundo debe fallar en la base de datos."""
        self._book(1)
        all_slots = ["10:00", "10:30"]
        with patch.object(self.repo, "get_available_slots", return_value=all_slots):
            with self.assertRaises(ValueError):
                self._book(2)
        self.assertEqual(len(self.repo.get_appointments_by_date(self.monday)), 1)

    def test_pending_reminders_are_restored_after_restart(self):
        a1 = self._book(1, "10:00")
        a2 = self._book(2, "11:00")
        self.repo.mark_reminder_sent(a2["id"])

        pending = self.repo.get_pending_reminders(now=self.ref_now)
        self.assertEqual([p["booking_code"] for p in pending], [a1["booking_code"]])

        job_queue = MagicMock()
        with patch("src.reminders.now_local", return_value=self.ref_now):
            restored = restore_pending_reminders(job_queue, self.repo)
        self.assertEqual(restored, 1)
        job_queue.run_once.assert_called_once()


if __name__ == "__main__":
    unittest.main()
