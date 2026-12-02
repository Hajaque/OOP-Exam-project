"""
services.py - Use cases of the pharmacy system (Milestone 1, Section 5.2).

The GUI calls these two classes and nothing else in the domain.

  * InventoryService  : medicines, branches, stock, low-stock list, allow-list,
                        and the Advanced stock transfer.
  * DispensingService : prescriptions, the atomic dispense, and the Advanced cancel.

Services coordinate the domain objects and the repository. They enforce rules
that span several objects (for example, checking stock for every line of a
prescription). Each rule for a single object lives in the domain class itself.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .domain import (
    Branch,
    ControlledMedicine,
    Medicine,
    OrdinaryMedicine,
    PrescriberRegistry,
    Prescription,
    PrescriptionLine,
    PrescriptionStatus,
    StockItem,
    normalise_code,
    positive_quantity,
)
from .exceptions import (
    InsufficientStockError,
    UnauthorisedPrescriberError,
    ValidationError,
)
from .repository import LowStockItem, Repository


def _shortage_error(code: str, branch_name: str, available: int, requested: int) -> InsufficientStockError:
    """Build the friendly stock-shortage message from Milestone 1, Section 5.3."""
    return InsufficientStockError(
        f"Only {available} units of {code} available at {branch_name}; {requested} requested."
    )


# ---------------------------------------------------------------------------
# Inventory service
# ---------------------------------------------------------------------------

class InventoryService:
    """Use cases for the medicine catalogue, branches, stock and the prescriber allow-list."""

    def __init__(self, repository: Repository) -> None:
        self._repo = repository

    # --- medicines ---------------------------------------------------------

    def register_medicine(
        self,
        code: str,
        name: str,
        unit_price,
        reorder_level,
        controlled: bool = False,
    ) -> Medicine:
        """
        Create and save a medicine.

        The domain class validates the fields first (price, reorder level, code),
        then the repository checks that the code is unique.
        """
        # Pick the subclass from the flag. This is the polymorphic choice in Section 6.
        subclass = ControlledMedicine if controlled else OrdinaryMedicine
        medicine = subclass(code, name, unit_price, reorder_level)  # domain validation
        self._repo.save_medicine(medicine)                          # uniqueness check
        return medicine

    def get_medicine(self, code: str) -> Medicine:
        """Return one medicine, or raise NotFoundError."""
        return self._repo.get_medicine(code)

    def list_medicines(self) -> List[Medicine]:
        """Return every medicine."""
        return self._repo.list_medicines()

    # --- branches ----------------------------------------------------------

    def create_branch(self, name: str) -> Branch:
        """Create a branch with a unique name and return the stored record."""
        branch = Branch(name)                       # blank names are rejected here
        new_id = self._repo.save_branch(branch)     # duplicate names are rejected here
        return self._repo.get_branch(new_id)

    def list_branches(self) -> List[Branch]:
        """Return every branch, sorted by name."""
        return self._repo.list_branches()

    # --- stock -------------------------------------------------------------

    def receive_stock(self, code: str, branch_id: int, quantity) -> StockItem:
        """
        Increase the stock of one medicine at one branch by a positive amount (FR-06).

        Existence is checked first, so the user gets 'not found' rather than a
        database error. Then StockItem.add() validates the quantity.
        """
        medicine = self._repo.get_medicine(code)
        branch = self._repo.get_branch(branch_id)
        stock = self._repo.get_stock(medicine.code, branch.branch_id)
        stock.add(quantity)                 # rejects zero, negative and non-integer amounts
        self._repo.save_stock(stock)
        return stock

    def current_quantity(self, code: str, branch_id: int) -> int:
        """Return the units on hand for one medicine at one branch (0 if none)."""
        return self._repo.get_stock(code, branch_id).quantity

    def list_low_stock(self, branch_id: Optional[int] = None) -> List[LowStockItem]:
        """Return items at or below their reorder level, for one branch or for all branches (FR-15)."""
        return self._repo.list_low_stock(branch_id)

    def transfer_stock(self, code: str, from_branch_id: int, to_branch_id: int, quantity) -> None:
        """
        Move stock from one branch to another (Advanced FR-A2).

        Both changes happen in one transaction. If the source has too little
        stock, neither side changes.
        """
        if from_branch_id == to_branch_id:
            raise ValidationError("Source and destination must differ.")
        amount = positive_quantity(quantity)
        medicine = self._repo.get_medicine(code)
        source_branch = self._repo.get_branch(from_branch_id)
        destination_branch = self._repo.get_branch(to_branch_id)

        self._repo.begin()
        try:
            source = self._repo.get_stock(medicine.code, source_branch.branch_id)
            if source.quantity < amount:
                raise _shortage_error(medicine.code, source_branch.name, source.quantity, amount)
            source.remove(amount)

            destination = self._repo.get_stock(medicine.code, destination_branch.branch_id)
            destination.add(amount)

            self._repo.save_stock(source)
            self._repo.save_stock(destination)
            self._repo.commit()
        except BaseException:
            # BaseException (not Exception) so that even a Ctrl+C mid-transfer rolls back.
            self._repo.rollback()
            raise

    # --- prescriber allow-list (rule R4) -----------------------------------

    def list_prescribers(self) -> List[str]:
        """Return the allow-list as sorted codes."""
        return PrescriberRegistry(self._repo.load_allowed_prescribers()).codes()

    def add_prescriber(self, code: str) -> str:
        """Add a prescriber to the allow-list and return the normalised code (FR-16)."""
        registry = PrescriberRegistry(self._repo.load_allowed_prescribers())
        normalised = registry.add(code)   # validates: blank codes are rejected
        self._repo.add_prescriber(normalised)
        return normalised

    def remove_prescriber(self, code: str) -> None:
        """Remove a prescriber from the allow-list (FR-16). Raises NotFoundError if absent."""
        registry = PrescriberRegistry(self._repo.load_allowed_prescribers())
        registry.remove(code)             # raises NotFoundError if the code is not listed
        self._repo.remove_prescriber(normalise_code(code, "Prescriber code"))


# ---------------------------------------------------------------------------
# Dispensing service
# ---------------------------------------------------------------------------

class DispensingService:
    """Use cases for prescriptions: create, dispense (atomic), cancel."""

    def __init__(self, repository: Repository) -> None:
        self._repo = repository

    # --- creating prescriptions (FR-08, FR-09) -----------------------------

    def create_prescription(
        self,
        patient_id: str,
        branch_id: Optional[int],
        prescriber_code: str,
        lines: Sequence[Tuple[str, object]],
    ) -> Prescription:
        """
        Save a new pending prescription.

        lines is a sequence of (medicine_code, quantity) pairs. Every input is
        validated before anything is written.
        """
        if branch_id is None:
            raise ValidationError("Select a branch.")
        branch = self._repo.get_branch(branch_id)

        # Build the line objects first. Each one validates its own quantity.
        built_lines = [PrescriptionLine(code, quantity) for code, quantity in lines]

        # Build the prescription. This checks that there is at least one line and no duplicates.
        prescription = Prescription(patient_id, branch.branch_id, prescriber_code, built_lines)

        # Every medicine must exist in the catalogue (INV-11).
        for line in built_lines:
            self._repo.get_medicine(line.medicine_code)

        self._repo.begin()
        try:
            new_id = self._repo.save_prescription(prescription)
            self._repo.commit()
        except BaseException:
            self._repo.rollback()
            raise
        return self._repo.get_prescription(new_id)

    def get_prescription(self, prescription_id: int) -> Prescription:
        """Return one prescription with its lines, or raise NotFoundError."""
        return self._repo.get_prescription(prescription_id)

    def list_pending_prescriptions(self, branch_id: Optional[int] = None) -> List[Prescription]:
        """Return pending prescriptions, optionally for one branch."""
        return self._repo.list_pending_prescriptions(branch_id)

    # --- dispensing (FR-10 to FR-14) ---------------------------------------

    def dispense(self, prescription_id: int) -> Prescription:
        """
        Dispense a pending prescription atomically.

        Steps (Milestone 1, Section 4.2):
          1. Check that the status is PENDING. Nothing is written if it is not.
          2. Load the current allow-list.
          3. BEGIN.
          4. For each line: check authorisation (polymorphic), check stock, reduce stock.
          5. Set the status to DISPENSED.
          6. COMMIT. If any step fails, ROLLBACK and re-raise, so the database
             is exactly as it was before (NFR-02).

        Returns the dispensed prescription as stored.
        """
        prescription = self._repo.get_prescription(prescription_id)

        # Step 1: fail fast. A dispensed or cancelled prescription never opens a transaction (FR-13, FR-14).
        prescription.ensure_dispensable()

        # Step 2: read the allow-list fresh from the database, so a change made on
        # the Prescribers screen is seen straight away.
        registry = PrescriberRegistry(self._repo.load_allowed_prescribers())

        # Step 3: open the transaction. Every write below belongs to it.
        self._repo.begin()
        try:
            for line in prescription.lines():
                # Polymorphic dispatch: the repository returns the right subclass,
                # and can_dispense() does the right check without any isinstance().
                medicine = self._repo.get_medicine(line.medicine_code)
                if not medicine.can_dispense(prescription.prescriber_code, registry):
                    raise UnauthorisedPrescriberError(
                        f"Prescriber '{prescription.prescriber_code}' is not authorised "
                        "for controlled medicines."
                    )

                # Stock check for this line at the prescription's branch.
                stock = self._repo.get_stock(line.medicine_code, prescription.branch_id)
                if stock.quantity < line.quantity:
                    branch_name = self._repo.get_branch(prescription.branch_id).name
                    raise _shortage_error(line.medicine_code, branch_name, stock.quantity, line.quantity)

                stock.remove(line.quantity)
                self._repo.save_stock(stock)

            # Step 5: change the status. The UPDATE only matches a pending row.
            prescription.mark_dispensed()
            self._repo.update_prescription_status(prescription_id, PrescriptionStatus.DISPENSED)

            # Step 6: make every change permanent at once.
            self._repo.commit()
        except BaseException:
            # BaseException also covers KeyboardInterrupt, so nothing half-done is kept.
            self._repo.rollback()
            raise

        return self._repo.get_prescription(prescription_id)

    # --- cancelling (Advanced FR-A1) ---------------------------------------

    def cancel(self, prescription_id: int) -> Prescription:
        """Cancel a pending prescription. A dispensed one cannot be cancelled."""
        prescription = self._repo.get_prescription(prescription_id)
        prescription.mark_cancelled()   # raises InvalidStatusTransitionError unless pending
        self._repo.update_prescription_status(prescription_id, PrescriptionStatus.CANCELLED)
        return self._repo.get_prescription(prescription_id)
