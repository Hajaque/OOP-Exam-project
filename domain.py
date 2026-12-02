"""
domain.py - Core business objects of the pharmacy system.

Implements the class specifications in Milestone 1, Section 5.1 and the
inheritance plan in Section 6.

Design rules followed in this module:
  * No SQL and no tkinter here. The domain can be tested on its own.
  * Every attribute is "private" (leading underscore). Values are changed only
    through validated properties or guarded methods (Section 8.1).
  * Medicine is an abstract base class. OrdinaryMedicine and ControlledMedicine
    override can_dispense() and describe(), which is the polymorphism the
    assessment asks for (Section 8.2).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Iterable, List, Optional, Set

from .exceptions import (
    InsufficientStockError,
    InvalidPriceError,
    InvalidStatusTransitionError,
    NotFoundError,
    ValidationError,
)

# Message shown when a price is rejected. Kept in one place so every screen
# and every test uses the same wording (Section 5.3 user-facing message).
PRICE_MESSAGE = "Unit price must be a number greater than zero."


# ---------------------------------------------------------------------------
# Shared validation helpers
# ---------------------------------------------------------------------------

def require_text(value, field_name: str) -> str:
    """Return the trimmed text, or raise ValidationError when it is blank."""
    text = "" if value is None else str(value).strip()
    if not text:
        raise ValidationError(f"{field_name} is required.")
    return text


def normalise_code(value, field_name: str = "Medicine code") -> str:
    """Trim and upper-case a code, so 'para500 ' and 'PARA500' are the same code."""
    return require_text(value, field_name).upper()


def coerce_int(value, field_name: str) -> int:
    """
    Convert user input to an int.

    Accepts an int, or text made only of digits such as "12" or " 7 ".
    Rejects booleans (True is technically an int in Python), decimals such as
    "2.5", and any other text.
    """
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a whole number.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        # Allow one optional leading sign, then require only decimal digits.
        digits = text[1:] if text[:1] in ("+", "-") else text
        if digits.isdecimal():
            return int(text)
    raise ValidationError(f"{field_name} must be a whole number.")


def positive_quantity(value, field_name: str = "Quantity") -> int:
    """Return the value as an int that is greater than zero, or raise ValidationError."""
    number = coerce_int(value, field_name)
    if number <= 0:
        raise ValidationError(f"{field_name} must be a whole number greater than zero.")
    return number


def coerce_price(value) -> Decimal:
    """
    Convert a price to a Decimal and check that it is finite and above zero.

    Decimal is used instead of float so that money is not affected by
    binary rounding errors.
    """
    if isinstance(value, bool):
        raise InvalidPriceError(PRICE_MESSAGE)
    try:
        price = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise InvalidPriceError(PRICE_MESSAGE) from None
    # is_finite() rejects 'NaN' and 'Infinity', which Decimal would otherwise accept.
    if not price.is_finite() or price <= 0:
        raise InvalidPriceError(PRICE_MESSAGE)
    return price


# ---------------------------------------------------------------------------
# Prescriber allow-list
# ---------------------------------------------------------------------------

class PrescriberRegistry:
    """
    The simulated allow-list of prescribers who may dispense controlled medicines.

    The list is loaded from SQLite by the service layer and passed in here.
    This class holds the rule ("is this code on the list?") but not the storage.
    """

    def __init__(self, codes: Iterable[str] = ()) -> None:
        # Store codes in normalised form so lookups ignore case and spacing.
        self._allowed_codes: Set[str] = set()
        for code in codes:
            self._allowed_codes.add(normalise_code(code, "Prescriber code"))

    def add(self, code: str) -> str:
        """Add a prescriber code and return its normalised form. Blank codes are rejected."""
        normalised = normalise_code(code, "Prescriber code")
        self._allowed_codes.add(normalised)
        return normalised

    def remove(self, code: str) -> None:
        """Remove a prescriber code. Raises NotFoundError if it is not on the list."""
        normalised = normalise_code(code, "Prescriber code")
        if normalised not in self._allowed_codes:
            raise NotFoundError(f"Prescriber '{normalised}' was not found.")
        self._allowed_codes.remove(normalised)

    def is_authorised(self, code: Optional[str]) -> bool:
        """Return True when the code is on the list. This is a plain membership test."""
        normalised = str(code or "").strip().upper()
        return normalised in self._allowed_codes

    def codes(self) -> List[str]:
        """Return the allow-list as a sorted list (a copy, so callers cannot edit it)."""
        return sorted(self._allowed_codes)


# ---------------------------------------------------------------------------
# Medicines (abstract base and two subtypes)
# ---------------------------------------------------------------------------

class Medicine(ABC):
    """
    Abstract base class for every medicine.

    It holds the rules that are the same for all medicines: code, name, price
    and reorder level. The two methods marked @abstractmethod must be written
    by every subclass. This is how Milestone 1 Section 6.2 forces each type to
    state its own dispensing rule.
    """

    # Subclasses set this flag. The repository stores it in the is_controlled column.
    IS_CONTROLLED: bool = False

    def __init__(self, code: str, name: str, unit_price, reorder_level) -> None:
        self._code = normalise_code(code)
        self._name = require_text(name, "Medicine name")
        # The setters below run validation, so an invalid value never gets stored.
        self.unit_price = unit_price
        self.reorder_level = reorder_level

    # --- read-only identity -------------------------------------------------

    @property
    def code(self) -> str:
        """Unique medicine code, for example 'PARA500'."""
        return self._code

    @property
    def name(self) -> str:
        """Human-readable name."""
        return self._name

    @property
    def is_controlled(self) -> bool:
        """True for controlled medicines (read from the class attribute)."""
        return self.IS_CONTROLLED

    # --- validated properties ----------------------------------------------

    @property
    def unit_price(self) -> Decimal:
        """Price per unit. Always greater than zero."""
        return self._unit_price

    @unit_price.setter
    def unit_price(self, value) -> None:
        """Validate and store a new price (rule INV-03)."""
        self._unit_price = coerce_price(value)

    @property
    def reorder_level(self) -> int:
        """Stock level at or below which the item counts as low stock."""
        return self._reorder_level

    @reorder_level.setter
    def reorder_level(self, value) -> None:
        """Validate and store a reorder level. It must be a whole number, 0 or more (INV-04)."""
        number = coerce_int(value, "Reorder level")
        if number < 0:
            raise ValidationError("Reorder level must be a whole number, 0 or more.")
        self._reorder_level = number

    # --- polymorphic contract ----------------------------------------------

    @abstractmethod
    def can_dispense(self, prescriber_code: str, registry: PrescriberRegistry) -> bool:
        """Return True when this medicine may be dispensed for this prescriber."""

    @abstractmethod
    def describe(self) -> str:
        """Return a one-line label for display in the GUI."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self._code!r}, price={self._unit_price})"


class OrdinaryMedicine(Medicine):
    """A medicine with no prescriber restriction (Section 5.1)."""

    IS_CONTROLLED = False

    def can_dispense(self, prescriber_code: str, registry: PrescriberRegistry) -> bool:
        """Ordinary medicines never need the allow-list check, so this always returns True."""
        return True

    def describe(self) -> str:
        """Plain summary, e.g. 'Ordinary: PARA500 - Paracetamol 500mg @ 200.00'."""
        return f"Ordinary: {self.code} - {self.name} @ {self.unit_price:,.2f}"


class ControlledMedicine(Medicine):
    """A medicine that may be dispensed only for an allow-listed prescriber (rule R4)."""

    IS_CONTROLLED = True

    def can_dispense(self, prescriber_code: str, registry: PrescriberRegistry) -> bool:
        """Dispensing is allowed only when the prescriber code is on the allow-list."""
        return registry.is_authorised(prescriber_code)

    def describe(self) -> str:
        """Summary with a warning that a prescriber check is needed."""
        return (
            f"Controlled: {self.code} - {self.name} @ {self.unit_price:,.2f} "
            "[prescriber check required]"
        )


# ---------------------------------------------------------------------------
# Branch
# ---------------------------------------------------------------------------

class Branch:
    """One dispensing point, for example Main Campus (Section 5.1)."""

    def __init__(self, name: str, branch_id: Optional[int] = None) -> None:
        # branch_id is None until SQLite assigns one on save.
        self._branch_id = branch_id
        self._name = require_text(name, "Branch name")

    @property
    def branch_id(self) -> Optional[int]:
        """Database id, or None if the branch has not been saved yet."""
        return self._branch_id

    @property
    def name(self) -> str:
        """Branch name, unique across the system."""
        return self._name

    def __repr__(self) -> str:
        return f"Branch(id={self._branch_id}, name={self._name!r})"


# ---------------------------------------------------------------------------
# Stock
# ---------------------------------------------------------------------------

class StockItem:
    """
    The quantity of one medicine at one branch (rules INV-06 and INV-07).

    A stock item is identified by the pair (medicine_code, branch_id).
    The quantity has no public setter. It can change only through add() and
    remove(), which keeps it from becoming negative.
    """

    def __init__(self, medicine_code: str, branch_id: int, quantity: int = 0) -> None:
        self._medicine_code = normalise_code(medicine_code)
        self._branch_id = branch_id
        number = coerce_int(quantity, "Quantity")
        if number < 0:
            raise ValidationError("Stock quantity cannot be negative.")
        self._quantity = number

    @property
    def medicine_code(self) -> str:
        """Medicine this stock belongs to."""
        return self._medicine_code

    @property
    def branch_id(self) -> int:
        """Branch that holds the stock."""
        return self._branch_id

    @property
    def quantity(self) -> int:
        """Units on hand. Read-only."""
        return self._quantity

    def add(self, amount) -> None:
        """Increase the quantity by a positive whole number."""
        self._quantity += positive_quantity(amount)

    def remove(self, amount) -> None:
        """
        Decrease the quantity.

        The check happens before the change, so if the request is too large the
        quantity stays exactly as it was (rule INV-06).
        """
        number = positive_quantity(amount)
        if number > self._quantity:
            raise InsufficientStockError(
                f"Only {self._quantity} units available; {number} requested."
            )
        self._quantity -= number

    def is_low(self, reorder_level: int) -> bool:
        """True when the quantity is at or below the reorder level (rule R7)."""
        return self._quantity <= reorder_level


# ---------------------------------------------------------------------------
# Prescriptions
# ---------------------------------------------------------------------------

class PrescriptionStatus(str, Enum):
    """
    The three legal prescription states (Section 5.1).

    Subclassing str lets the repository store the plain value ('pending') in SQLite.
    """

    PENDING = "pending"
    DISPENSED = "dispensed"
    CANCELLED = "cancelled"


class PrescriptionLine:
    """One medicine and the quantity requested on a prescription."""

    def __init__(self, medicine_code: str, quantity) -> None:
        self._medicine_code = normalise_code(medicine_code)
        self._quantity = positive_quantity(quantity)

    @property
    def medicine_code(self) -> str:
        """The medicine requested, as a code."""
        return self._medicine_code

    @property
    def quantity(self) -> int:
        """Units requested. Always a positive whole number."""
        return self._quantity


class Prescription:
    """
    A patient request for one or more medicines (aggregate root).

    It owns its lines and its status lifecycle. Status changes go through
    mark_dispensed() and mark_cancelled(), so an illegal change is impossible
    to make by accident.
    """

    def __init__(
        self,
        patient_id: str,
        branch_id: int,
        prescriber_code: str,
        lines: Iterable[PrescriptionLine],
        prescription_id: Optional[int] = None,
        status: PrescriptionStatus | str = PrescriptionStatus.PENDING,
    ) -> None:
        # prescription_id is None until saved. status is passed in only when loading from the DB.
        self._prescription_id = prescription_id
        self._patient_id = require_text(patient_id, "Patient ID")
        self._branch_id = branch_id
        self._prescriber_code = normalise_code(prescriber_code, "Prescriber code")
        self._status = PrescriptionStatus(status)
        self._lines: List[PrescriptionLine] = list(lines)

        # INV-09: a prescription needs at least one line.
        if not self._lines:
            raise ValidationError("Add at least one line.")
        # The database forbids duplicates too (UNIQUE constraint). This check gives a clearer message.
        codes = [line.medicine_code for line in self._lines]
        if len(set(codes)) != len(codes):
            raise ValidationError("Medicine already on this prescription.")

    # --- read-only properties ----------------------------------------------

    @property
    def prescription_id(self) -> Optional[int]:
        """Database id, or None before the prescription is saved."""
        return self._prescription_id

    @property
    def patient_id(self) -> str:
        """Fictional patient identifier (privacy rule, exam section 6)."""
        return self._patient_id

    @property
    def branch_id(self) -> int:
        """Branch where the prescription was written and where stock is taken from."""
        return self._branch_id

    @property
    def prescriber_code(self) -> str:
        """Code of the prescriber who wrote the prescription."""
        return self._prescriber_code

    @property
    def status(self) -> PrescriptionStatus:
        """Current status. Read-only."""
        return self._status

    def lines(self) -> List[PrescriptionLine]:
        """Return a copy of the lines, so callers cannot change this prescription's contents."""
        return list(self._lines)

    # --- status lifecycle ---------------------------------------------------

    def ensure_dispensable(self) -> None:
        """Raise InvalidStatusTransitionError unless the prescription is pending (FR-13, FR-14)."""
        if self._status is PrescriptionStatus.DISPENSED:
            raise InvalidStatusTransitionError(
                "This prescription is already dispensed and cannot be changed."
            )
        if self._status is PrescriptionStatus.CANCELLED:
            raise InvalidStatusTransitionError(
                "This prescription was cancelled and cannot be dispensed."
            )

    def mark_dispensed(self) -> None:
        """Move from PENDING to DISPENSED. Any other starting state is illegal (INV-13)."""
        self.ensure_dispensable()
        self._status = PrescriptionStatus.DISPENSED

    def mark_cancelled(self) -> None:
        """Move from PENDING to CANCELLED (Advanced FR-A1). Any other starting state is illegal."""
        if self._status is not PrescriptionStatus.PENDING:
            raise InvalidStatusTransitionError(
                f"Only pending prescriptions can be cancelled. This one is {self._status.value}."
            )
        self._status = PrescriptionStatus.CANCELLED

    def __repr__(self) -> str:
        return (
            f"Prescription(id={self._prescription_id}, status={self._status.value}, "
            f"lines={len(self._lines)})"
        )
