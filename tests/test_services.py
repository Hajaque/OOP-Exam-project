"""
test_services.py - Use-case tests through the services and a real (in-memory) SQLite database.

Test IDs (TC-nn) match Milestone 1, Section 11.5. The sample data is fixed
(pharmacy/seed.py), so the expected quantities are known in advance.

Known sample data used below (see seed.py):
  Main Campus:   PARA500 100, AMOX250 12 (low), ORS001 10 (low, equal), MORPH10 20, DIAZ5 6
  Kampala:       PARA500 30, AMOX250 40, ORS001 25
  Mbale Campus:  PARA500 8 (low), AMOX250 15 (low, equal), MORPH10 5 (low, equal); no DIAZ5 row
  Prescribers:   DR-001, DR-014
"""

import unittest

from pharmacy.exceptions import (
    DuplicateCodeError,
    InsufficientStockError,
    InvalidPriceError,
    InvalidStatusTransitionError,
    NotFoundError,
    UnauthorisedPrescriberError,
    ValidationError,
)
from pharmacy.domain import PrescriptionStatus
from tests.support import make_harness


class MedicineAndBranchTest(unittest.TestCase):
    """Milestone 1: FR-01 to FR-05 (medicines and branches)."""

    def setUp(self):
        self.h = make_harness()

    def test_tc01_register_valid_medicine_and_retrieve_it(self):
        self.h.inventory.register_medicine("VITC500", "Vitamin C 500mg", "300", 10)
        medicine = self.h.inventory.get_medicine("vitc500")
        self.assertEqual(medicine.name, "Vitamin C 500mg")
        self.assertFalse(medicine.is_controlled)

    def test_tc02_duplicate_code_is_rejected(self):
        with self.assertRaises(DuplicateCodeError) as ctx:
            self.h.inventory.register_medicine("PARA500", "Another", "10", 1)
        self.assertEqual(str(ctx.exception), "Code 'PARA500' already exists.")

    def test_tc03_invalid_prices_are_rejected(self):
        for price in ["0", "-5", "abc"]:
            with self.subTest(price=price), self.assertRaises(InvalidPriceError):
                self.h.inventory.register_medicine("NEW1", "New", price, 1)

    def test_tc04_invalid_reorder_levels_are_rejected(self):
        for level in ["-1", "2.5"]:
            with self.subTest(level=level), self.assertRaises(ValidationError):
                self.h.inventory.register_medicine("NEW2", "New", "10", level)

    def test_rejected_medicine_is_not_saved(self):
        with self.assertRaises(InvalidPriceError):
            self.h.inventory.register_medicine("NEW3", "New", "0", 1)
        with self.assertRaises(NotFoundError):
            self.h.inventory.get_medicine("NEW3")

    def test_fr05_create_branch_and_list_it(self):
        self.h.inventory.create_branch("Entebbe Satellite")
        names = [b.name for b in self.h.inventory.list_branches()]
        self.assertIn("Entebbe Satellite", names)

    def test_fr05_duplicate_branch_name_is_rejected_ignoring_case(self):
        # Defect D1 fix: UNIQUE with COLLATE NOCASE in the schema.
        with self.assertRaises(DuplicateCodeError):
            self.h.inventory.create_branch("main campus")

    def test_blank_branch_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.h.inventory.create_branch("   ")


class StockTest(unittest.TestCase):
    """Milestone 1: FR-06, FR-07 (stock per branch)."""

    def setUp(self):
        self.h = make_harness()

    def test_tc06_receive_positive_quantity_updates_stock(self):
        branch = self.h.branch_id("Kampala Campus")
        before = self.h.inventory.current_quantity("PARA500", branch)
        self.h.inventory.receive_stock("PARA500", branch, 50)
        self.assertEqual(self.h.inventory.current_quantity("PARA500", branch), before + 50)

    def test_tc06_receiving_zero_or_negative_is_rejected(self):
        branch = self.h.branch_id("Kampala Campus")
        for amount in [0, "-3"]:
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                self.h.inventory.receive_stock("PARA500", branch, amount)

    def test_receive_for_unknown_medicine_or_branch_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.h.inventory.receive_stock("XYZ999", self.h.branch_id("Main Campus"), 5)
        with self.assertRaises(NotFoundError):
            self.h.inventory.receive_stock("PARA500", 9999, 5)

    def test_tc07_quantities_are_independent_per_branch(self):
        # Receive different amounts at two branches and check that each stays separate.
        main, mbale = self.h.branch_id("Main Campus"), self.h.branch_id("Mbale Campus")
        main_before = self.h.inventory.current_quantity("ORS001", main)
        mbale_before = self.h.inventory.current_quantity("ORS001", mbale)
        self.h.inventory.receive_stock("ORS001", mbale, 7)
        self.assertEqual(self.h.inventory.current_quantity("ORS001", main), main_before)
        self.assertEqual(self.h.inventory.current_quantity("ORS001", mbale), mbale_before + 7)

    def test_tc07_unknown_stock_row_reads_as_zero(self):
        self.assertEqual(self.h.inventory.current_quantity("DIAZ5", self.h.branch_id("Mbale Campus")), 0)


class PrescriptionCreationTest(unittest.TestCase):
    """Milestone 1: FR-08, FR-09 (creating prescriptions)."""

    def setUp(self):
        self.h = make_harness()
        self.main = self.h.branch_id("Main Campus")

    def test_tc08_three_line_prescription_is_pending(self):
        prescription = self.h.dispensing.create_prescription(
            "PAT-0100", self.main, "DR-001",
            [("PARA500", 2), ("AMOX250", 1), ("ORS001", 3)],
        )
        self.assertIsNotNone(prescription.prescription_id)
        self.assertIs(prescription.status, PrescriptionStatus.PENDING)
        self.assertEqual(len(prescription.lines()), 3)

    def test_tc09_empty_prescription_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.h.dispensing.create_prescription("PAT-0100", self.main, "DR-001", [])

    def test_tc09_unknown_medicine_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.h.dispensing.create_prescription("PAT-0100", self.main, "DR-001", [("XYZ999", 1)])

    def test_tc09_zero_quantity_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.h.dispensing.create_prescription("PAT-0100", self.main, "DR-001", [("PARA500", 0)])

    def test_tc09_duplicate_medicine_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.h.dispensing.create_prescription(
                "PAT-0100", self.main, "DR-001", [("PARA500", 1), ("PARA500", 2)]
            )
        self.assertEqual(str(ctx.exception), "Medicine already on this prescription.")

    def test_rejected_prescription_writes_nothing(self):
        before = self.h.snapshot()
        with self.assertRaises(ValidationError):
            self.h.dispensing.create_prescription("PAT-0100", self.main, "DR-001", [])
        self.assertEqual(self.h.snapshot(), before)

    def test_missing_branch_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.h.dispensing.create_prescription("PAT-0100", None, "DR-001", [("PARA500", 1)])


class DispensingTest(unittest.TestCase):
    """Milestone 1: FR-10 to FR-14 (atomic dispensing and status rules)."""

    def setUp(self):
        self.h = make_harness()
        self.main = self.h.branch_id("Main Campus")
        self.mbale = self.h.branch_id("Mbale Campus")

    def test_tc10_successful_dispense_reduces_stock_and_sets_status(self):
        prescription = self.h.dispensing.create_prescription(
            "PAT-0001", self.main, "DR-001", [("PARA500", 5), ("AMOX250", 2)]
        )
        dispensed = self.h.dispensing.dispense(prescription.prescription_id)
        self.assertIs(dispensed.status, PrescriptionStatus.DISPENSED)
        self.assertEqual(self.h.inventory.current_quantity("PARA500", self.main), 95)
        self.assertEqual(self.h.inventory.current_quantity("AMOX250", self.main), 10)

    def test_tc11_oversell_on_one_line_rejects_and_stays_pending(self):
        # Mbale has 8 PARA500 and 15 AMOX250, so the MORPH10 line (6, with only 5 in stock) fails last.
        prescription = self.h.dispensing.create_prescription(
            "PAT-0002", self.mbale, "DR-001",
            [("PARA500", 2), ("AMOX250", 3), ("MORPH10", 6)],
        )
        with self.assertRaises(InsufficientStockError) as ctx:
            self.h.dispensing.dispense(prescription.prescription_id)
        self.assertEqual(
            str(ctx.exception),
            "Only 5 units of MORPH10 available at Mbale Campus; 6 requested.",
        )
        stored = self.h.dispensing.get_prescription(prescription.prescription_id)
        self.assertIs(stored.status, PrescriptionStatus.PENDING)

    def test_tc12_failed_dispense_leaves_database_identical(self):
        # Lines PARA500 and AMOX250 are reduced inside the transaction before MORPH10 fails.
        # The rollback must undo both, so every table matches the snapshot taken first.
        prescription = self.h.dispensing.create_prescription(
            "PAT-0002", self.mbale, "DR-001",
            [("PARA500", 2), ("AMOX250", 3), ("MORPH10", 6)],
        )
        before = self.h.snapshot()
        with self.assertRaises(InsufficientStockError):
            self.h.dispensing.dispense(prescription.prescription_id)
        self.assertEqual(self.h.snapshot(), before)

    def test_tc13_unlisted_prescriber_for_controlled_medicine_changes_nothing(self):
        # PARA500 is reduced first (an ordinary line), then MORPH10 is refused, so rollback is tested.
        prescription = self.h.dispensing.create_prescription(
            "PAT-0003", self.main, "DR-999", [("PARA500", 1), ("MORPH10", 1)]
        )
        before = self.h.snapshot()
        with self.assertRaises(UnauthorisedPrescriberError) as ctx:
            self.h.dispensing.dispense(prescription.prescription_id)
        self.assertEqual(
            str(ctx.exception),
            "Prescriber 'DR-999' is not authorised for controlled medicines.",
        )
        self.assertEqual(self.h.snapshot(), before)

    def test_tc14_listed_prescriber_can_dispense_controlled_medicine(self):
        prescription = self.h.dispensing.create_prescription(
            "PAT-0004", self.main, "DR-014", [("MORPH10", 2)]
        )
        self.h.dispensing.dispense(prescription.prescription_id)
        self.assertEqual(self.h.inventory.current_quantity("MORPH10", self.main), 18)

    def test_tc14_ordinary_only_prescription_skips_the_allow_list(self):
        # An unlisted prescriber can dispense ordinary medicines.
        prescription = self.h.dispensing.create_prescription(
            "PAT-0005", self.main, "DR-404", [("AMOX250", 1)]
        )
        self.h.dispensing.dispense(prescription.prescription_id)
        self.assertIs(
            self.h.dispensing.get_prescription(prescription.prescription_id).status,
            PrescriptionStatus.DISPENSED,
        )

    def test_tc15_dispensing_twice_is_rejected_and_stock_not_reduced_again(self):
        prescription = self.h.dispensing.create_prescription("PAT-0006", self.main, "DR-001", [("PARA500", 4)])
        self.h.dispensing.dispense(prescription.prescription_id)
        after_first = self.h.inventory.current_quantity("PARA500", self.main)
        with self.assertRaises(InvalidStatusTransitionError) as ctx:
            self.h.dispensing.dispense(prescription.prescription_id)
        self.assertEqual(
            str(ctx.exception), "This prescription is already dispensed and cannot be changed."
        )
        self.assertEqual(self.h.inventory.current_quantity("PARA500", self.main), after_first)

    def test_tc16_cancelled_prescription_cannot_be_dispensed(self):
        prescription = self.h.dispensing.create_prescription("PAT-0007", self.main, "DR-001", [("PARA500", 1)])
        self.h.dispensing.cancel(prescription.prescription_id)
        with self.assertRaises(InvalidStatusTransitionError):
            self.h.dispensing.dispense(prescription.prescription_id)

    def test_dispense_unknown_prescription_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.h.dispensing.dispense(9999)

    def test_status_update_applies_only_to_pending_rows(self):
        # Defect D4 regression: the status is changed with WHERE status = 'pending'.
        # If a second request already finished the prescription, the change is refused
        # instead of silently overwriting the first request's result.
        prescription = self.h.dispensing.create_prescription("PAT-0011", self.main, "DR-001", [("PARA500", 1)])
        self.h.dispensing.dispense(prescription.prescription_id)
        with self.assertRaises(InvalidStatusTransitionError):
            self.h.repository.update_prescription_status(
                prescription.prescription_id, PrescriptionStatus.CANCELLED
            )
        self.assertIs(
            self.h.dispensing.get_prescription(prescription.prescription_id).status,
            PrescriptionStatus.DISPENSED,
        )

    def test_pending_list_excludes_dispensed_and_cancelled(self):
        kept = self.h.dispensing.create_prescription("PAT-0008", self.main, "DR-001", [("PARA500", 1)])
        done = self.h.dispensing.create_prescription("PAT-0009", self.main, "DR-001", [("PARA500", 1)])
        gone = self.h.dispensing.create_prescription("PAT-0010", self.main, "DR-001", [("PARA500", 1)])
        self.h.dispensing.dispense(done.prescription_id)
        self.h.dispensing.cancel(gone.prescription_id)
        pending_ids = [p.prescription_id for p in self.h.dispensing.list_pending_prescriptions()]
        self.assertIn(kept.prescription_id, pending_ids)
        self.assertNotIn(done.prescription_id, pending_ids)
        self.assertNotIn(gone.prescription_id, pending_ids)


class LowStockTest(unittest.TestCase):
    """Milestone 1: FR-15 (low-stock items per branch)."""

    def setUp(self):
        self.h = make_harness()

    def _listed(self, branch_name=None):
        branch_id = self.h.branch_id(branch_name) if branch_name else None
        return {(i.branch_name, i.medicine_code) for i in self.h.inventory.list_low_stock(branch_id)}

    def test_seeded_low_stock_items_are_listed(self):
        self.assertEqual(
            self._listed(),
            {
                ("Main Campus", "AMOX250"),
                ("Main Campus", "ORS001"),
                ("Mbale Campus", "AMOX250"),
                ("Mbale Campus", "MORPH10"),
                ("Mbale Campus", "PARA500"),
            },
        )

    def test_tc17_quantity_equal_to_reorder_level_is_listed(self):
        self.assertIn(("Mbale Campus", "AMOX250"), self._listed("Mbale Campus"))  # 15 == 15

    def test_tc18_one_above_reorder_level_is_not_listed(self):
        self.assertNotIn(("Main Campus", "DIAZ5"), self._listed("Main Campus"))  # 6 > 5

    def test_missing_stock_row_is_not_listed(self):
        # Assumption A13: DIAZ5 has no row at Mbale, so it is not listed as low stock.
        self.assertNotIn(("Mbale Campus", "DIAZ5"), self._listed("Mbale Campus"))

    def test_filter_by_branch_returns_only_that_branch(self):
        self.assertTrue(all(branch == "Main Campus" for branch, _ in self._listed("Main Campus")))


class PrescriberAllowListTest(unittest.TestCase):
    """Milestone 1: FR-16 (allow-list maintained by the administrator)."""

    def setUp(self):
        self.h = make_harness()
        self.main = self.h.branch_id("Main Campus")

    def test_tc19_add_dispense_remove_dispense_again(self):
        self.h.inventory.add_prescriber("dr-777")
        first = self.h.dispensing.create_prescription("PAT-0020", self.main, "DR-777", [("DIAZ5", 2)])
        self.h.dispensing.dispense(first.prescription_id)            # succeeds while listed

        self.h.inventory.remove_prescriber("DR-777")
        second = self.h.dispensing.create_prescription("PAT-0021", self.main, "DR-777", [("DIAZ5", 1)])
        with self.assertRaises(UnauthorisedPrescriberError):          # rejected once removed
            self.h.dispensing.dispense(second.prescription_id)

    def test_removing_an_unlisted_prescriber_is_not_found(self):
        with self.assertRaises(NotFoundError):
            self.h.inventory.remove_prescriber("DR-404")

    def test_adding_a_prescriber_twice_is_harmless(self):
        self.h.inventory.add_prescriber("DR-777")
        self.h.inventory.add_prescriber("DR-777")
        self.assertEqual(self.h.inventory.list_prescribers().count("DR-777"), 1)


class CancelAndTransferTest(unittest.TestCase):
    """Advanced features: FR-A1 (cancel) and FR-A2 (transfer)."""

    def setUp(self):
        self.h = make_harness()
        self.main = self.h.branch_id("Main Campus")
        self.kampala = self.h.branch_id("Kampala Campus")

    def test_fr_a1_cancel_pending_prescription(self):
        prescription = self.h.dispensing.create_prescription("PAT-0030", self.main, "DR-001", [("PARA500", 1)])
        cancelled = self.h.dispensing.cancel(prescription.prescription_id)
        self.assertIs(cancelled.status, PrescriptionStatus.CANCELLED)

    def test_fr_a1_cancelling_a_dispensed_prescription_is_rejected(self):
        prescription = self.h.dispensing.create_prescription("PAT-0031", self.main, "DR-001", [("PARA500", 1)])
        self.h.dispensing.dispense(prescription.prescription_id)
        with self.assertRaises(InvalidStatusTransitionError):
            self.h.dispensing.cancel(prescription.prescription_id)

    def test_fr_a2_transfer_moves_stock_in_one_step(self):
        # TC-23: transfer 10 units; the source goes down and the destination goes up together.
        self.h.inventory.transfer_stock("PARA500", self.main, self.kampala, 10)
        self.assertEqual(self.h.inventory.current_quantity("PARA500", self.main), 90)
        self.assertEqual(self.h.inventory.current_quantity("PARA500", self.kampala), 40)

    def test_fr_a2_transfer_more_than_available_changes_nothing(self):
        before = self.h.snapshot()
        with self.assertRaises(InsufficientStockError) as ctx:
            self.h.inventory.transfer_stock("AMOX250", self.main, self.kampala, 50)
        self.assertEqual(
            str(ctx.exception), "Only 12 units of AMOX250 available at Main Campus; 50 requested."
        )
        self.assertEqual(self.h.snapshot(), before)

    def test_fr_a2_transfer_to_same_branch_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.h.inventory.transfer_stock("PARA500", self.main, self.main, 1)
        self.assertEqual(str(ctx.exception), "Source and destination must differ.")


if __name__ == "__main__":
    unittest.main()
