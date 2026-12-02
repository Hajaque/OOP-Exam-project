"""
test_persistence.py - SQLite storage tests.

Covers:
  * TC-20 / FR-17: data survives closing and reopening the database file.
  * TC-25 / NFR-01: the database rejects invalid rows even when written with raw SQL.
  * INV-13 / INV-14: the status trigger blocks changes to finished prescriptions.
  * TC-28 / NFR-05: the low-stock query stays fast with 10,000 stock rows.
"""

import os
import sqlite3
import tempfile
import time
import unittest

from pharmacy.domain import PrescriptionStatus
from pharmacy.repository import Repository, connect
from pharmacy.seed import load_sample_data
from pharmacy.services import DispensingService, InventoryService


class RestartTest(unittest.TestCase):
    """Data written in one session must be readable in the next (FR-17, TC-20)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "pharmacy_test.db")

    def tearDown(self):
        self.tmp.cleanup()

    def _open(self):
        """Open the database file the same way main.py does."""
        connection = connect(self.path)
        repository = Repository(connection)
        return connection, InventoryService(repository), DispensingService(repository)

    def test_tc20_data_survives_restart(self):
        # Session 1: load data, dispense one prescription, then close.
        connection, inventory, dispensing = self._open()
        load_sample_data(inventory)
        main = next(b.branch_id for b in inventory.list_branches() if b.name == "Main Campus")
        prescription = dispensing.create_prescription("PAT-0050", main, "DR-001", [("PARA500", 7)])
        dispensing.dispense(prescription.prescription_id)
        connection.close()

        # Session 2: reopen the file and check that nothing was lost.
        connection, inventory, dispensing = self._open()
        try:
            self.assertEqual(len(inventory.list_medicines()), 5)
            self.assertEqual(inventory.current_quantity("PARA500", main), 93)
            stored = dispensing.get_prescription(prescription.prescription_id)
            self.assertIs(stored.status, PrescriptionStatus.DISPENSED)
            self.assertEqual(stored.patient_id, "PAT-0050")
        finally:
            connection.close()

    def test_reopening_does_not_reload_sample_data(self):
        connection, inventory, _ = self._open()
        load_sample_data(inventory)
        connection.close()

        connection, inventory, _ = self._open()
        try:
            self.assertFalse(load_sample_data(inventory))   # already populated, so nothing is added
            self.assertEqual(len(inventory.list_medicines()), 5)
        finally:
            connection.close()


class DatabaseConstraintTest(unittest.TestCase):
    """The database is the last line of defence (layer D, NFR-01). Raw SQL must be rejected too."""

    def setUp(self):
        self.connection = connect(":memory:")
        self.connection.execute(
            "INSERT INTO medicines (code, name, unit_price, reorder_level, is_controlled) "
            "VALUES ('PARA500', 'Paracetamol', 200, 20, 0)"
        )
        self.connection.execute("INSERT INTO branches (name) VALUES ('Main Campus')")

    def tearDown(self):
        self.connection.close()

    def test_duplicate_medicine_code_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO medicines (code, name, unit_price, reorder_level) "
                "VALUES ('PARA500', 'Again', 10, 1)"
            )

    def test_zero_or_negative_price_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO medicines (code, name, unit_price, reorder_level) VALUES ('X1', 'x', 0, 1)"
            )

    def test_negative_reorder_level_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO medicines (code, name, unit_price, reorder_level) VALUES ('X2', 'x', 5, -1)"
            )

    def test_negative_stock_quantity_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO stock (medicine_code, branch_id, quantity) VALUES ('PARA500', 1, -4)"
            )

    def test_stock_for_unknown_medicine_is_rejected_by_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO stock (medicine_code, branch_id, quantity) VALUES ('NOPE', 1, 1)"
            )

    def test_unknown_status_value_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO prescriptions (patient_id, branch_id, prescriber_code, status) "
                "VALUES ('PAT-1', 1, 'DR-001', 'lost')"
            )

    def test_zero_quantity_prescription_line_is_rejected(self):
        self.connection.execute(
            "INSERT INTO prescriptions (patient_id, branch_id, prescriber_code) VALUES ('PAT-1', 1, 'DR-001')"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO prescription_lines (prescription_id, medicine_code, quantity) "
                "VALUES (1, 'PARA500', 0)"
            )

    def test_status_of_a_dispensed_prescription_cannot_change(self):
        # INV-14: the trigger refuses to change a finished prescription.
        self.connection.execute(
            "INSERT INTO prescriptions (patient_id, branch_id, prescriber_code, status) "
            "VALUES ('PAT-1', 1, 'DR-001', 'dispensed')"
        )
        with self.assertRaises(sqlite3.DatabaseError):
            self.connection.execute("UPDATE prescriptions SET status = 'pending' WHERE prescription_id = 1")

    def test_branch_names_are_unique_ignoring_case(self):
        # Defect D1 fix.
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute("INSERT INTO branches (name) VALUES ('MAIN CAMPUS')")


class LowStockPerformanceTest(unittest.TestCase):
    """TC-28 / NFR-05: the low-stock query returns in under one second with 10,000 stock rows."""

    def test_low_stock_query_with_10000_rows_is_under_one_second(self):
        connection = connect(":memory:")
        try:
            connection.execute("INSERT INTO branches (name) VALUES ('Main Campus')")
            connection.execute("BEGIN")
            # Create 10,000 medicines, each with one stock row. Every other one is low.
            connection.executemany(
                "INSERT INTO medicines (code, name, unit_price, reorder_level) VALUES (?, ?, 10, 10)",
                [(f"MED{i:05d}", f"Medicine {i}") for i in range(10_000)],
            )
            connection.executemany(
                "INSERT INTO stock (medicine_code, branch_id, quantity) VALUES (?, 1, ?)",
                [(f"MED{i:05d}", 5 if i % 2 else 50) for i in range(10_000)],
            )
            connection.execute("COMMIT")

            repository = Repository(connection)
            started = time.perf_counter()
            items = repository.list_low_stock()
            elapsed = time.perf_counter() - started

            self.assertEqual(len(items), 5_000)     # every odd-numbered row is low
            self.assertLess(elapsed, 1.0, f"low-stock query took {elapsed:.3f}s")
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
