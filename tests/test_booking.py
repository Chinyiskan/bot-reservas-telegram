"""Pruebas automatizadas del motor de reservas y prevención de cruces de horario."""

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from src.database import BookingRepository


class TestBookingRepository(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = BookingRepository(Path(self.tmp.name) / "test_reservas.db")
        self.monday = date(2026, 12, 7)
        self.sunday = date(2026, 12, 6)
        self.ref_now = datetime(2026, 12, 6, 10, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_closed_on_sunday(self):
        slots = self.repo.get_available_slots(self.sunday, "corte", now=self.ref_now)
        self.assertEqual(slots, [])

    def test_booking_blocks_overlapping_slots(self):
        appt = self.repo.create_appointment(
            telegram_user_id=101,
            telegram_username="cliente1",
            customer_name="Andrés López",
            customer_phone="3105551234",
            service_id="corte_barba",
            appointment_date=self.monday,
            start_time="10:00",
            now=self.ref_now,
        )
        self.assertEqual(appt["end_time"], "11:00")
        self.assertTrue(appt["booking_code"].startswith("CIT-1207-"))

        slots_30 = self.repo.get_available_slots(self.monday, "corte", now=self.ref_now)
        self.assertNotIn("10:00", slots_30)
        self.assertNotIn("10:30", slots_30)
        self.assertIn("09:30", slots_30)
        self.assertIn("11:00", slots_30)

        slots_60 = self.repo.get_available_slots(self.monday, "corte_barba", now=self.ref_now)
        self.assertNotIn("09:30", slots_60)
        self.assertIn("09:00", slots_60)

    def test_double_booking_raises_error(self):
        self.repo.create_appointment(
            telegram_user_id=101,
            telegram_username="c1",
            customer_name="Carlos",
            customer_phone="3001112233",
            service_id="corte",
            appointment_date=self.monday,
            start_time="14:00",
            now=self.ref_now,
        )
        with self.assertRaises(ValueError):
            self.repo.create_appointment(
                telegram_user_id=202,
                telegram_username="c2",
                customer_name="Miguel",
                customer_phone="3009998877",
                service_id="corte",
                appointment_date=self.monday,
                start_time="14:00",
                now=self.ref_now,
            )

    def test_cancel_appointment_frees_slot(self):
        appt = self.repo.create_appointment(
            telegram_user_id=101,
            telegram_username="c1",
            customer_name="Juan Pérez",
            customer_phone="3123456789",
            service_id="corte",
            appointment_date=self.monday,
            start_time="15:00",
            now=self.ref_now,
        )
        self.assertNotIn("15:00", self.repo.get_available_slots(self.monday, "corte", now=self.ref_now))

        cancelled = self.repo.cancel_appointment(appt["booking_code"], telegram_user_id=101)
        self.assertIsNotNone(cancelled)
        self.assertEqual(cancelled["status"], "Cancelada")
        self.assertIn("15:00", self.repo.get_available_slots(self.monday, "corte", now=self.ref_now))


if __name__ == "__main__":
    unittest.main()
