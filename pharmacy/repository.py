"""
repository.py - The persistence layer (Milestone 1, Section 5.2).

Rules for this module:
  * It is the ONLY module that writes SQL (requirement NFR-03).
  * It turns database rows into domain objects, and domain objects into rows.
  * It translates sqlite3 errors into domain exceptions, so SQLite details
    never reach the services or the GUI.
  * It exposes begin(), commit() and rollback(). The services use these to
    make a whole operation atomic (INV-16).
"""

from __future__ import annotations

import sqlite3
from typing import List, NamedTuple, Optional, Set

from .domain import (
    Branch,
    ControlledMedicine,
    Medicine,
    OrdinaryMedicine,
    Prescription,
    PrescriptionLine,
    PrescriptionStatus,
    StockItem,
    normalise_code,
)
from .exceptions import (
    DuplicateCodeError,
    InvalidStatusTransitionError,
    NotFoundError,
    ValidationError,
)
from .schema import create_schema


class LowStockItem(NamedTuple):
    """One row of the low-stock report (rule R7). A NamedTuple is an immutable record."""

    branch_id: int
    branch_name: str
    medicine_code: str
    medicine_name: str
    quantity: int
    reorder_level: int


def connect(path: str = ":memory:") -> sqlite3.Connection:
    """
    Open a SQLite database, enable foreign keys and create the schema if needed.

    isolation_level=None turns off Python's automatic transactions. The
    Repository then issues BEGIN, COMMIT and ROLLBACK itself, so the boundary of
    each atomic operation is explicit in the code.
    """
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row  # rows can be read by column name
    connection.execute("PRAGMA foreign_keys = ON")
    create_schema(connection)
    return connection


def _medicine_from_row(row: sqlite3.Row) -> Medicine:
    """
    Build the correct Medicine subclass from one row.

    This is the only place where the concrete subtype is chosen (Section 6.4).
    Everything above the repository works through the Medicine interface only.
    """
    subclass = ControlledMedicine if row["is_controlled"] else OrdinaryMedicine
    # str() on the REAL price keeps the value exact enough for a Decimal.
    return subclass(row["code"], row["name"], str(row["unit_price"]), row["reorder_level"])


class Repository:
    """Reads and writes domain objects in SQLite. Holds no business rules."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection

    # ------------------------------------------------------------------
    # Transaction control
    # ------------------------------------------------------------------

    def begin(self) -> None:
        """Start a write transaction. BEGIN IMMEDIATE takes the write lock up front."""
        self._conn.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        """Make every change since begin() permanent."""
        self._conn.execute("COMMIT")

    def rollback(self) -> None:
        """Undo every change since begin(). Does nothing when no transaction is open."""
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")

    # ------------------------------------------------------------------
    # Medicines
    # ------------------------------------------------------------------

    def save_medicine(self, medicine: Medicine) -> None:
        """Insert a new medicine. Raises DuplicateCodeError if the code already exists."""
        try:
            self._conn.execute(
                "INSERT INTO medicines (code, name, unit_price, reorder_level, is_controlled) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    medicine.code,
                    medicine.name,
                    float(medicine.unit_price),
                    medicine.reorder_level,
                    int(medicine.is_controlled),
                ),
            )
        except sqlite3.IntegrityError as exc:
            # Only the UNIQUE constraint can fail for valid domain objects.
            if "UNIQUE" in str(exc):
                raise DuplicateCodeError(f"Code '{medicine.code}' already exists.") from exc
            raise ValidationError(f"Medicine could not be saved: {exc}") from exc

    def get_medicine(self, code: str) -> Medicine:
        """Return the medicine with this code, or raise NotFoundError."""
        normalised = normalise_code(code)
        row = self._conn.execute(
            "SELECT * FROM medicines WHERE code = ?", (normalised,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Medicine '{normalised}' was not found.")
        return _medicine_from_row(row)

    def list_medicines(self) -> List[Medicine]:
        """Return every medicine, sorted by code."""
        rows = self._conn.execute("SELECT * FROM medicines ORDER BY code").fetchall()
        return [_medicine_from_row(row) for row in rows]

    # ------------------------------------------------------------------
    # Branches
    # ------------------------------------------------------------------

    def save_branch(self, branch: Branch) -> int:
        """Insert a branch and return its new id. Raises DuplicateCodeError on a repeated name."""
        try:
            cursor = self._conn.execute("INSERT INTO branches (name) VALUES (?)", (branch.name,))
        except sqlite3.IntegrityError as exc:
            raise DuplicateCodeError(f"Branch '{branch.name}' already exists.") from exc
        return int(cursor.lastrowid)

    def get_branch(self, branch_id: int) -> Branch:
        """Return the branch with this id, or raise NotFoundError."""
        row = self._conn.execute(
            "SELECT branch_id, name FROM branches WHERE branch_id = ?", (branch_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Branch #{branch_id} was not found.")
        return Branch(row["name"], branch_id=row["branch_id"])

    def list_branches(self) -> List[Branch]:
        """Return every branch, sorted by name."""
        rows = self._conn.execute(
            "SELECT branch_id, name FROM branches ORDER BY name"
        ).fetchall()
        return [Branch(row["name"], branch_id=row["branch_id"]) for row in rows]

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------

    def get_stock(self, code: str, branch_id: int) -> StockItem:
        """
        Return the stock item for a medicine at a branch.

        If there is no row yet, a zero-quantity item is returned, so the caller
        can add to it without a special case (Section 5.2).
        """
        normalised = normalise_code(code)
        row = self._conn.execute(
            "SELECT quantity FROM stock WHERE medicine_code = ? AND branch_id = ?",
            (normalised, branch_id),
        ).fetchone()
        quantity = row["quantity"] if row is not None else 0
        return StockItem(normalised, branch_id, quantity)

    def save_stock(self, item: StockItem) -> None:
        """
        Insert or update the stock row for this medicine and branch (an "upsert").

        The ON CONFLICT clause means an existing pair is updated, never duplicated (INV-07).
        """
        try:
            self._conn.execute(
                """
                INSERT INTO stock (medicine_code, branch_id, quantity)
                VALUES (?, ?, ?)
                ON CONFLICT (medicine_code, branch_id)
                DO UPDATE SET quantity = excluded.quantity
                """,
                (item.medicine_code, item.branch_id, item.quantity),
            )
        except sqlite3.IntegrityError as exc:
            # A foreign key failed, meaning the medicine or branch does not exist.
            raise NotFoundError("The medicine or branch for this stock was not found.") from exc

    def list_low_stock(self, branch_id: Optional[int] = None) -> List[LowStockItem]:
        """
        Return every stock row at or below its medicine's reorder level (rule R7).

        Pass branch_id to filter to one branch, or None for all branches.
        This is the query from Milestone 1, Section 9.5. The idx_stock_branch
        index keeps it fast (NFR-05).
        """
        rows = self._conn.execute(
            """
            SELECT b.branch_id      AS branch_id,
                   b.name           AS branch_name,
                   m.code           AS medicine_code,
                   m.name           AS medicine_name,
                   s.quantity       AS quantity,
                   m.reorder_level  AS reorder_level
            FROM stock s
            JOIN medicines m ON m.code = s.medicine_code
            JOIN branches  b ON b.branch_id = s.branch_id
            WHERE s.quantity <= m.reorder_level
              AND (? IS NULL OR s.branch_id = ?)
            ORDER BY b.name, m.code
            """,
            (branch_id, branch_id),
        ).fetchall()
        return [LowStockItem(**dict(row)) for row in rows]

    # ------------------------------------------------------------------
    # Prescriptions
    # ------------------------------------------------------------------

    def save_prescription(self, prescription: Prescription) -> int:
        """
        Insert a prescription header and all its lines, and return the new id.

        Call this inside begin() and commit() so the header and lines are saved together.
        """
        try:
            cursor = self._conn.execute(
                "INSERT INTO prescriptions (patient_id, branch_id, prescriber_code, status) "
                "VALUES (?, ?, ?, ?)",
                (
                    prescription.patient_id,
                    prescription.branch_id,
                    prescription.prescriber_code,
                    prescription.status.value,
                ),
            )
            new_id = int(cursor.lastrowid)
            for line in prescription.lines():
                self._conn.execute(
                    "INSERT INTO prescription_lines (prescription_id, medicine_code, quantity) "
                    "VALUES (?, ?, ?)",
                    (new_id, line.medicine_code, line.quantity),
                )
        except sqlite3.IntegrityError as exc:
            message = str(exc)
            if "UNIQUE" in message:
                raise ValidationError("Medicine already on this prescription.") from exc
            # A foreign key failed: the branch or a medicine does not exist.
            raise NotFoundError("The branch or a medicine on this prescription was not found.") from exc
        return new_id

    def get_prescription(self, prescription_id: int) -> Prescription:
        """Load a prescription and its lines, or raise NotFoundError."""
        header = self._conn.execute(
            "SELECT * FROM prescriptions WHERE prescription_id = ?", (prescription_id,)
        ).fetchone()
        if header is None:
            raise NotFoundError(f"Prescription #{prescription_id} was not found.")
        line_rows = self._conn.execute(
            "SELECT medicine_code, quantity FROM prescription_lines "
            "WHERE prescription_id = ? ORDER BY line_id",
            (prescription_id,),
        ).fetchall()
        lines = [PrescriptionLine(row["medicine_code"], row["quantity"]) for row in line_rows]
        return Prescription(
            patient_id=header["patient_id"],
            branch_id=header["branch_id"],
            prescriber_code=header["prescriber_code"],
            lines=lines,
            prescription_id=header["prescription_id"],
            status=header["status"],
        )

    def list_pending_prescriptions(self, branch_id: Optional[int] = None) -> List[Prescription]:
        """Return all pending prescriptions, optionally for one branch, oldest first."""
        ids = self._conn.execute(
            "SELECT prescription_id FROM prescriptions "
            "WHERE status = 'pending' AND (? IS NULL OR branch_id = ?) "
            "ORDER BY prescription_id",
            (branch_id, branch_id),
        ).fetchall()
        return [self.get_prescription(row["prescription_id"]) for row in ids]

    def update_prescription_status(self, prescription_id: int, status: PrescriptionStatus) -> None:
        """
        Change a prescription's status, but only from PENDING (INV-13).

        The WHERE clause checks the current status inside the UPDATE itself. If
        another change happened between our read and this write, zero rows match
        and we refuse the change. This protects against two users dispensing the
        same prescription at once.
        """
        cursor = self._conn.execute(
            "UPDATE prescriptions SET status = ? WHERE prescription_id = ? AND status = 'pending'",
            (status.value, prescription_id),
        )
        if cursor.rowcount == 0:
            raise InvalidStatusTransitionError(
                "This prescription is no longer pending, so its status cannot change."
            )

    # ------------------------------------------------------------------
    # Prescriber allow-list
    # ------------------------------------------------------------------

    def load_allowed_prescribers(self) -> Set[str]:
        """Return the full allow-list as a set of codes."""
        rows = self._conn.execute(
            "SELECT prescriber_code FROM authorised_prescribers"
        ).fetchall()
        return {row["prescriber_code"] for row in rows}

    def add_prescriber(self, code: str) -> None:
        """Add a code to the allow-list. Adding a code that is already there does nothing."""
        self._conn.execute(
            "INSERT OR IGNORE INTO authorised_prescribers (prescriber_code) VALUES (?)",
            (normalise_code(code, "Prescriber code"),),
        )

    def remove_prescriber(self, code: str) -> None:
        """Remove a code from the allow-list, or raise NotFoundError if it is not there."""
        normalised = normalise_code(code, "Prescriber code")
        cursor = self._conn.execute(
            "DELETE FROM authorised_prescribers WHERE prescriber_code = ?", (normalised,)
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"Prescriber '{normalised}' was not found.")
