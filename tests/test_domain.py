"""
test_domain.py - Unit tests for the domain classes, with no database and no GUI.

They check the rules in Milestone 1 Sections 5 to 8 directly on the objects.
"""

import unittest
from decimal import Decimal

from pharmacy.domain import (
    Branch,
    ControlledMedicine,
    Medicine,
    OrdinaryMedicine,
    PrescriberRegistry,
    Prescription,
    PrescriptionLine,
    PrescriptionStatus,
    StockItem,
)
from pharmacy.exceptions import (
    InsufficientStockError,
    InvalidPriceError,
    InvalidStatusTransitionError,
    NotFoundError,
    ValidationError,
)


class MedicineRulesTest(unittest.TestCase):
    """Covers TC-03 and TC-04 (price and reorder level) plus the code and name rules."""

    def test_ordinary_describe_matches_design_example(self):
        # Section 5.1 example text.
        medicine = OrdinaryMedicine("para500", "Paracetamol 500mg", "200.00", 20)
        self.assertEqual(medicine.describe(), "Ordinary: PARA500 - Paracetamol 500mg @ 200.00")

    def test_controlled_describe_has_prescriber_notice(self):
        medicine = ControlledMedicine("MORPH10", "Morphine 10mg", "1500.00", 5)
        self.assertEqual(
            medicine.describe(),
            "Controlled: MORPH10 - Morphine 10mg @ 1,500.00 [prescriber check required]",
        )

    def test_medicine_is_abstract_and_cannot_be_created_directly(self):
        # Section 6.2: the abstract base class cannot be instantiated.
        with self.assertRaises(TypeError):
            Medicine("X1", "Test", "1.00", 1)

    def test_code_is_trimmed_and_upper_cased(self):
        self.assertEqual(OrdinaryMedicine("  para500 ", "P", "1", 0).code, "PARA500")

    def test_blank_code_and_name_are_rejected(self):
        with self.assertRaises(ValidationError):
            OrdinaryMedicine("   ", "Paracetamol", "1", 0)
        with self.assertRaises(ValidationError):
            OrdinaryMedicine("PARA500", "  ", "1", 0)

    def test_price_zero_negative_and_text_are_rejected(self):
        # TC-03: prices 0, -5 and "abc" each raise InvalidPriceError.
        for bad_price in [0, -5, "abc", "", "NaN", "Infinity", True, None]:
            with self.subTest(price=bad_price), self.assertRaises(InvalidPriceError):
                OrdinaryMedicine("PARA500", "Paracetamol", bad_price, 1)

    def test_price_accepts_positive_decimal_text(self):
        medicine = OrdinaryMedicine("PARA500", "Paracetamol", "200.50", 1)
        self.assertEqual(medicine.unit_price, Decimal("200.50"))

    def test_price_setter_validates_after_creation(self):
        medicine = OrdinaryMedicine("PARA500", "Paracetamol", "200", 1)
        with self.assertRaises(InvalidPriceError):
            medicine.unit_price = -1
        # The old, valid price is kept after a rejected change.
        self.assertEqual(medicine.unit_price, Decimal("200"))

    def test_reorder_level_negative_fraction_and_bool_are_rejected(self):
        # TC-04: -1 and 2.5 each raise ValidationError. Booleans are rejected as well.
        for bad_level in [-1, 2.5, "2.5", "-3", True, "ten"]:
            with self.subTest(level=bad_level), self.assertRaises(ValidationError):
                OrdinaryMedicine("PARA500", "Paracetamol", "1", bad_level)

    def test_reorder_level_zero_and_text_digits_are_accepted(self):
        self.assertEqual(OrdinaryMedicine("A", "a", "1", 0).reorder_level, 0)
        self.assertEqual(OrdinaryMedicine("A", "a", "1", " 12 ").reorder_level, 12)

    def test_polymorphic_can_dispense(self):
        # Section 8.2: the same call gives the right answer for each subtype.
        registry = PrescriberRegistry(["DR-001"])
        medicines = [
            OrdinaryMedicine("PARA500", "Paracetamol", "200", 1),
            ControlledMedicine("MORPH10", "Morphine", "1500", 1),
        ]
        results = [m.can_dispense("DR-999", registry) for m in medicines]
        self.assertEqual(results, [True, False])   # ordinary ignores the list, controlled checks it
        results = [m.can_dispense("dr-001", registry) for m in medicines]
        self.assertEqual(results, [True, True])    # case-insensitive lookup


class StockItemTest(unittest.TestCase):
    """Covers the quantity rules (INV-06) and the low-stock rule (R7)."""

    def test_add_increases_quantity(self):
        item = StockItem("PARA500", 1, 0)
        item.add(50)
        self.assertEqual(item.quantity, 50)

    def test_add_rejects_zero_negative_and_fractions(self):
        # TC-06: receiving 0 or -3 is rejected.
        item = StockItem("PARA500", 1, 10)
        for bad_amount in [0, -3, 2.5, "x", True]:
            with self.subTest(amount=bad_amount), self.assertRaises(ValidationError):
                item.add(bad_amount)
        self.assertEqual(item.quantity, 10)

    def test_remove_too_much_leaves_quantity_unchanged(self):
        item = StockItem("PARA500", 1, 5)
        with self.assertRaises(InsufficientStockError):
            item.remove(8)
        self.assertEqual(item.quantity, 5)

    def test_quantity_cannot_start_negative(self):
        with self.assertRaises(ValidationError):
            StockItem("PARA500", 1, -1)

    def test_is_low_boundary(self):
        # TC-17 and TC-18 at the domain level: equal to the reorder level is low, one above is not.
        self.assertTrue(StockItem("A", 1, 5).is_low(5))
        self.assertFalse(StockItem("A", 1, 6).is_low(5))


class PrescriptionTest(unittest.TestCase):
    """Covers the prescription rules (INV-09, INV-13, INV-14)."""

    def _lines(self, *pairs):
        return [PrescriptionLine(code, qty) for code, qty in pairs]

    def test_prescription_needs_at_least_one_line(self):
        with self.assertRaises(ValidationError):
            Prescription("PAT-1", 1, "DR-001", [])

    def test_same_medicine_twice_is_rejected(self):
        with self.assertRaises(ValidationError):
            Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1), ("para500", 2)))

    def test_line_quantity_must_be_positive(self):
        with self.assertRaises(ValidationError):
            PrescriptionLine("PARA500", 0)

    def test_lines_returns_a_copy(self):
        prescription = Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1)))
        prescription.lines().clear()
        self.assertEqual(len(prescription.lines()), 1)

    def test_new_prescription_is_pending(self):
        prescription = Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1)))
        self.assertIs(prescription.status, PrescriptionStatus.PENDING)

    def test_dispensed_prescription_cannot_be_dispensed_again(self):
        # FR-13 at the domain level.
        prescription = Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1)))
        prescription.mark_dispensed()
        with self.assertRaises(InvalidStatusTransitionError):
            prescription.mark_dispensed()

    def test_cancelled_prescription_cannot_be_dispensed(self):
        # FR-14 at the domain level.
        prescription = Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1)))
        prescription.mark_cancelled()
        with self.assertRaises(InvalidStatusTransitionError):
            prescription.mark_dispensed()

    def test_dispensed_prescription_cannot_be_cancelled(self):
        prescription = Prescription("PAT-1", 1, "DR-001", self._lines(("PARA500", 1)))
        prescription.mark_dispensed()
        with self.assertRaises(InvalidStatusTransitionError):
            prescription.mark_cancelled()


class PrescriberRegistryTest(unittest.TestCase):
    """Covers the allow-list rule R4."""

    def test_add_and_check_membership(self):
        registry = PrescriberRegistry()
        self.assertEqual(registry.add(" dr-001 "), "DR-001")
        self.assertTrue(registry.is_authorised("DR-001"))
        self.assertFalse(registry.is_authorised("DR-002"))

    def test_blank_code_cannot_be_added(self):
        with self.assertRaises(ValidationError):
            PrescriberRegistry().add("   ")

    def test_remove_missing_code_raises_not_found(self):
        with self.assertRaises(NotFoundError):
            PrescriberRegistry().remove("DR-404")

    def test_none_is_never_authorised(self):
        self.assertFalse(PrescriberRegistry(["DR-001"]).is_authorised(None))


class BranchTest(unittest.TestCase):
    def test_blank_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            Branch("  ")


if __name__ == "__main__":
    unittest.main()
