"""
gui/app.py - The tkinter desktop interface (Milestone 3, Milestone 1 Section 10).

Rules for this module (Milestone 1, NFR-03 and Section 10.4):
  * It does not import sqlite3 or the repository. It uses only the services
    (which are passed in through the constructor) and the exception classes.
  * It contains no SQL and no business rules. It converts what the user typed
    into text or numbers, and the services and domain classes do the validation.
  * Every service call goes through PharmacyApp.guarded(), which shows one clear
    error dialog for any rejected action (FR-18).

Screens (Milestone 1, Section 10.2):
  Dashboard              S1 Register Medicine   S2 Branches       S3 Prescribers
  S4 Receive Stock       S5 Create Prescription S6 Dispense
  S7 Low Stock           S8 Cancel (Advanced)   S9 Transfer Stock (Advanced)
"""

from __future__ import annotations

import tkinter as tk
import traceback
from tkinter import messagebox, ttk
from typing import Dict, List, Optional, Tuple

from pharmacy.exceptions import PharmacyError

ALL_BRANCHES = "All branches"


# ---------------------------------------------------------------------------
# Small helpers used by several screens
# ---------------------------------------------------------------------------

def make_table(parent, columns: List[Tuple[str, str, int]], height: int = 8):
    """
    Create a read-only table (a ttk.Treeview) with a scrollbar.

    columns is a list of (key, heading, width) tuples. Returns (frame, tree);
    the caller packs the frame.
    """
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(
        frame,
        columns=[key for key, _, _ in columns],
        show="headings",     # hide the empty first column
        height=height,
        selectmode="browse", # one row at a time
    )
    for key, heading, width in columns:
        tree.heading(key, text=heading)
        tree.column(key, width=width, anchor="w")
    scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    return frame, tree


def replace_rows(tree: ttk.Treeview, rows: List[Tuple[object, tuple]]) -> None:
    """Empty a table and fill it with (row_id, values) pairs."""
    for item in tree.get_children():
        tree.delete(item)
    for row_id, values in rows:
        tree.insert("", "end", iid=str(row_id), values=values)


def selected_id(tree: ttk.Treeview) -> Optional[int]:
    """Return the id of the selected row as an int, or None when nothing is selected."""
    selection = tree.selection()
    return int(selection[0]) if selection else None


# Columns shared by the Dispense and Cancel screens.
PENDING_COLUMNS = [
    ("id", "ID", 60),
    ("patient", "Patient", 130),
    ("branch", "Branch", 160),
    ("prescriber", "Prescriber", 120),
    ("lines", "Lines", 70),
]


# ---------------------------------------------------------------------------
# Base class for all screens
# ---------------------------------------------------------------------------

class BaseScreen(ttk.Frame):
    """Common setup for every notebook tab."""

    def __init__(self, master: ttk.Notebook, app: "PharmacyApp") -> None:
        super().__init__(master, padding=12)
        self.app = app
        self.inventory = app.inventory   # the services are injected, never created here
        self.dispensing = app.dispensing

    def refresh(self) -> None:
        """Reload choices and tables from the services. Each screen overrides this."""

    def add_field(self, parent, label: str, row: int, width: int = 30) -> ttk.Entry:
        """Add a label and a text entry on one grid row."""
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
        entry = ttk.Entry(parent, width=width)
        entry.grid(row=row, column=1, sticky="we", pady=3)
        return entry

    def add_combo(self, parent, label: str, row: int, width: int = 34) -> ttk.Combobox:
        """Add a label and a read-only drop-down list on one grid row."""
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
        box = ttk.Combobox(parent, width=width, state="readonly")
        box.grid(row=row, column=1, sticky="we", pady=3)
        return box


# ---------------------------------------------------------------------------
# Dashboard - Stock overview
# ---------------------------------------------------------------------------

class DashboardScreen(BaseScreen):
    """Summarise current stock across every medicine and branch."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        summary = ttk.Frame(self)
        summary.pack(fill="x")
        self._summary_vars = {
            "units": tk.StringVar(value="0"),
            "pairs": tk.StringVar(value="0"),
            "low": tk.StringVar(value="0"),
            "out": tk.StringVar(value="0"),
        }
        for column, (key, title) in enumerate(
            [
                ("units", "Total units"),
                ("pairs", "Branch / medicine pairs"),
                ("low", "Low stock"),
                ("out", "Out of stock"),
            ]
        ):
            card = ttk.LabelFrame(summary, text=title, padding=10)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, 8))
            ttk.Label(
                card, textvariable=self._summary_vars[key], font=("TkDefaultFont", 18, "bold")
            ).pack()
            summary.columnconfigure(column, weight=1)

        controls = ttk.Frame(self)
        controls.pack(fill="x", pady=(12, 0))
        ttk.Label(controls, text="Stock by branch and medicine").pack(side="left")
        ttk.Button(controls, text="Refresh", command=self.refresh).pack(side="right")

        frame, self.table = make_table(
            self,
            [
                ("branch", "Branch", 170),
                ("code", "Code", 100),
                ("name", "Medicine", 250),
                ("quantity", "On hand", 90),
                ("reorder", "Reorder level", 110),
                ("status", "Status", 130),
            ],
            height=14,
        )
        frame.pack(fill="both", expand=True, pady=(8, 0))

    def refresh(self) -> None:
        """Reload every branch/medicine quantity and update the summary."""
        branches = self.inventory.list_branches()
        medicines = self.inventory.list_medicines()
        rows = []
        total_units = low_count = out_count = 0
        index = 0
        for branch in branches:
            for medicine in medicines:
                quantity = self.inventory.current_quantity(medicine.code, branch.branch_id)
                total_units += quantity
                is_low = quantity <= medicine.reorder_level
                low_count += int(is_low)
                out_count += int(quantity == 0)
                status = "Out of stock" if quantity == 0 else "Low stock" if is_low else "In stock"
                rows.append(
                    (
                        index,
                        (
                            branch.name,
                            medicine.code,
                            medicine.name,
                            quantity,
                            medicine.reorder_level,
                            status,
                        ),
                    )
                )
                index += 1

        self._summary_vars["units"].set(str(total_units))
        self._summary_vars["pairs"].set(str(len(rows)))
        self._summary_vars["low"].set(str(low_count))
        self._summary_vars["out"].set(str(out_count))
        replace_rows(self.table, rows)


# ---------------------------------------------------------------------------
# S1 - Register Medicine (FR-01 to FR-04)
# ---------------------------------------------------------------------------

class RegisterMedicineScreen(BaseScreen):
    """Add a medicine to the catalogue, then list everything registered."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)

        form = ttk.LabelFrame(self, text="New medicine", padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        self.code_entry = self.add_field(form, "Code (for example PARA500)", 0)
        self.name_entry = self.add_field(form, "Name", 1)
        self.price_entry = self.add_field(form, "Unit price", 2)

        ttk.Label(form, text="Reorder level").grid(row=3, column=0, sticky="w", pady=3)
        self.reorder_spin = ttk.Spinbox(form, from_=0, to=100000, width=10)
        self.reorder_spin.set(10)
        self.reorder_spin.grid(row=3, column=1, sticky="w", pady=3)

        ttk.Label(form, text="Type").grid(row=4, column=0, sticky="w", pady=3)
        self.kind = tk.StringVar(value="ordinary")
        kinds = ttk.Frame(form)
        kinds.grid(row=4, column=1, sticky="w")
        ttk.Radiobutton(kinds, text="Ordinary", variable=self.kind, value="ordinary").pack(side="left")
        ttk.Radiobutton(
            kinds, text="Controlled (prescriber check)", variable=self.kind, value="controlled"
        ).pack(side="left", padx=(12, 0))

        buttons = ttk.Frame(form)
        buttons.grid(row=5, column=1, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="left")
        ttk.Button(buttons, text="Clear", command=self.clear).pack(side="left", padx=6)

        frame, self.table = make_table(
            self,
            [
                ("code", "Code", 90),
                ("name", "Name", 260),
                ("price", "Unit price", 100),
                ("reorder", "Reorder level", 110),
                ("type", "Type", 130),
            ],
            height=10,
        )
        frame.pack(fill="both", expand=True, pady=(12, 0))

    def save(self) -> None:
        """Send the typed values to the service. The service validates them."""
        controlled = self.kind.get() == "controlled"
        ok, medicine = self.app.guarded(
            lambda: self.inventory.register_medicine(
                self.code_entry.get(),
                self.name_entry.get(),
                self.price_entry.get(),
                self.reorder_spin.get(),
                controlled=controlled,
            )
        )
        if ok:
            self.app.set_status(f"Medicine {medicine.code} registered.")
            self.clear()

    def clear(self) -> None:
        """Reset the form to its starting values."""
        self.code_entry.delete(0, "end")
        self.name_entry.delete(0, "end")
        self.price_entry.delete(0, "end")
        self.reorder_spin.set(10)
        self.kind.set("ordinary")

    def refresh(self) -> None:
        """Show every medicine in the table."""
        rows = []
        for medicine in self.inventory.list_medicines():
            kind = "Controlled" if medicine.is_controlled else "Ordinary"
            rows.append(
                (
                    medicine.code,
                    (
                        medicine.code,
                        medicine.name,
                        f"{medicine.unit_price:,.2f}",
                        medicine.reorder_level,
                        kind,
                    ),
                )
            )
        replace_rows(self.table, rows)


# ---------------------------------------------------------------------------
# S2 - Branches (FR-05)
# ---------------------------------------------------------------------------

class BranchesScreen(BaseScreen):
    """Create a branch and list the existing ones."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)

        form = ttk.LabelFrame(self, text="New branch", padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.name_entry = self.add_field(form, "Branch name", 0)
        ttk.Button(form, text="Add Branch", command=self.add_branch).grid(
            row=1, column=1, sticky="w", pady=(8, 0)
        )

        frame, self.table = make_table(
            self, [("id", "Branch ID", 100), ("name", "Branch name", 320)], height=10
        )
        frame.pack(fill="both", expand=True, pady=(12, 0))

    def add_branch(self) -> None:
        """Create the branch through the service, then clear the entry if it worked."""
        ok, branch = self.app.guarded(lambda: self.inventory.create_branch(self.name_entry.get()))
        if ok:
            self.app.set_status(f"Branch '{branch.name}' created.")
            self.name_entry.delete(0, "end")

    def refresh(self) -> None:
        """Show every branch."""
        replace_rows(
            self.table,
            [(b.branch_id, (b.branch_id, b.name)) for b in self.inventory.list_branches()],
        )


# ---------------------------------------------------------------------------
# S3 - Prescribers (FR-16, rule R4)
# ---------------------------------------------------------------------------

class PrescribersScreen(BaseScreen):
    """Maintain the simulated allow-list of prescribers for controlled medicines."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)

        form = ttk.LabelFrame(self, text="Add prescriber to the allow-list", padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.code_entry = self.add_field(form, "Prescriber code (fictional)", 0)
        ttk.Button(form, text="Add", command=self.add_prescriber).grid(
            row=1, column=1, sticky="w", pady=(8, 0)
        )

        listing = ttk.LabelFrame(self, text="Allow-list", padding=10)
        listing.pack(fill="both", expand=True, pady=(12, 0))
        self.listbox = tk.Listbox(listing, height=10)
        self.listbox.pack(side="left", fill="both", expand=True)
        ttk.Button(listing, text="Remove Selected", command=self.remove_selected).pack(
            side="left", padx=10, anchor="n"
        )

    def add_prescriber(self) -> None:
        """Add the typed code to the allow-list."""
        ok, code = self.app.guarded(lambda: self.inventory.add_prescriber(self.code_entry.get()))
        if ok:
            self.app.set_status(f"Prescriber {code} added to the allow-list.")
            self.code_entry.delete(0, "end")

    def remove_selected(self) -> None:
        """Remove the prescriber highlighted in the list."""
        selection = self.listbox.curselection()
        if not selection:
            messagebox.showwarning(
                "Select a prescriber", "Select a prescriber in the list first.", parent=self
            )
            return
        code = self.listbox.get(selection[0])
        ok, _ = self.app.guarded(lambda: self.inventory.remove_prescriber(code))
        if ok:
            self.app.set_status(f"Prescriber {code} removed from the allow-list.")

    def refresh(self) -> None:
        """Show the current allow-list."""
        self.listbox.delete(0, "end")
        for code in self.inventory.list_prescribers():
            self.listbox.insert("end", code)


# ---------------------------------------------------------------------------
# S4 - Receive Stock (FR-06, FR-07)
# ---------------------------------------------------------------------------

class ReceiveStockScreen(BaseScreen):
    """Add received units to one medicine at one branch."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        # Map the readable labels in the drop-downs to the ids the service needs.
        self._branch_ids: Dict[str, int] = {}
        self._medicine_codes: Dict[str, str] = {}

        form = ttk.LabelFrame(self, text="Receive stock", padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        self.branch_box = self.add_combo(form, "Branch", 0)
        self.medicine_box = self.add_combo(form, "Medicine", 1)
        self.branch_box.bind("<<ComboboxSelected>>", self.show_current)
        self.medicine_box.bind("<<ComboboxSelected>>", self.show_current)

        ttk.Label(form, text="Quantity received").grid(row=2, column=0, sticky="w", pady=3)
        self.qty_spin = ttk.Spinbox(form, from_=1, to=1000000, width=10)
        self.qty_spin.set(1)
        self.qty_spin.grid(row=2, column=1, sticky="w", pady=3)

        ttk.Label(form, text="Units on hand now").grid(row=3, column=0, sticky="w", pady=3)
        self.current_var = tk.StringVar(value="-")
        ttk.Label(form, textvariable=self.current_var).grid(row=3, column=1, sticky="w")

        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=1, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="Receive", command=self.receive).pack(side="left")

    def _selected(self) -> Tuple[Optional[int], Optional[str]]:
        """Return the (branch id, medicine code) chosen in the drop-downs, or None for each."""
        return self._branch_ids.get(self.branch_box.get()), self._medicine_codes.get(self.medicine_box.get())

    def show_current(self, _event=None) -> None:
        """Display the quantity already on hand for the current selection."""
        branch_id, code = self._selected()
        if branch_id is None or code is None:
            self.current_var.set("-")
            return
        self.current_var.set(str(self.inventory.current_quantity(code, branch_id)))

    def receive(self) -> None:
        """Send the quantity to the service. A zero or negative quantity is rejected there."""
        branch_id, code = self._selected()
        if branch_id is None or code is None:
            messagebox.showwarning(
                "Select a branch and a medicine",
                "Select a branch and a medicine before receiving stock.",
                parent=self,
            )
            return
        quantity = self.qty_spin.get()
        ok, stock = self.app.guarded(lambda: self.inventory.receive_stock(code, branch_id, quantity))
        if ok:
            self.app.set_status(f"Received {quantity} units of {code}. On hand now: {stock.quantity}.")
            self.qty_spin.set(1)
            self.show_current()

    def refresh(self) -> None:
        """Reload the branch and medicine lists, keeping any current selection."""
        self._branch_ids = {b.name: b.branch_id for b in self.inventory.list_branches()}
        self._medicine_codes = {f"{m.code} - {m.name}": m.code for m in self.inventory.list_medicines()}
        self.branch_box["values"] = list(self._branch_ids)
        self.medicine_box["values"] = list(self._medicine_codes)
        self.show_current()


# ---------------------------------------------------------------------------
# S5 - Create Prescription (FR-08, FR-09)
# ---------------------------------------------------------------------------

class CreatePrescriptionScreen(BaseScreen):
    """Build a multi-line prescription and save it as pending."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._branch_ids: Dict[str, int] = {}
        self._medicine_codes: Dict[str, str] = {}
        # Lines are kept here until the prescription is saved. Each entry is (code, quantity text).
        self._lines: List[Tuple[str, str]] = []

        header = ttk.LabelFrame(self, text="Patient and prescriber", padding=10)
        header.pack(fill="x")
        header.columnconfigure(1, weight=1)
        self.patient_entry = self.add_field(header, "Patient ID (fictional, for example PAT-0007)", 0)
        self.branch_box = self.add_combo(header, "Branch", 1)
        self.prescriber_entry = self.add_field(header, "Prescriber code", 2)

        lines = ttk.LabelFrame(self, text="Medicines on this prescription", padding=10)
        lines.pack(fill="both", expand=True, pady=(12, 0))
        lines.columnconfigure(1, weight=1)
        self.medicine_box = self.add_combo(lines, "Medicine", 0)
        ttk.Label(lines, text="Quantity").grid(row=1, column=0, sticky="w", pady=3)
        self.qty_spin = ttk.Spinbox(lines, from_=1, to=10000, width=10)
        self.qty_spin.set(1)
        self.qty_spin.grid(row=1, column=1, sticky="w", pady=3)
        line_buttons = ttk.Frame(lines)
        line_buttons.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Button(line_buttons, text="Add Line", command=self.add_line).pack(side="left")
        ttk.Button(line_buttons, text="Remove Line", command=self.remove_line).pack(side="left", padx=6)

        frame, self.lines_table = make_table(
            lines, [("medicine", "Medicine", 400), ("quantity", "Quantity", 100)], height=6
        )
        frame.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        lines.rowconfigure(3, weight=1)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="Save Prescription", command=self.save).pack(side="left")
        ttk.Button(bottom, text="Clear", command=self.clear).pack(side="left", padx=6)

    def add_line(self) -> None:
        """Add the chosen medicine and quantity to the list. Full checks happen when saving."""
        code = self._medicine_codes.get(self.medicine_box.get())
        if code is None:
            messagebox.showwarning("Select a medicine", "Select a medicine first.", parent=self)
            return
        self._lines.append((code, self.qty_spin.get()))
        self.qty_spin.set(1)
        self._show_lines()

    def remove_line(self) -> None:
        """Remove the highlighted line from the list."""
        selection = self.lines_table.selection()
        if not selection:
            return
        del self._lines[int(selection[0])]   # the row id is the line's index
        self._show_lines()

    def _show_lines(self) -> None:
        """Redraw the lines table from the list in memory."""
        replace_rows(
            self.lines_table,
            [(index, (code, quantity)) for index, (code, quantity) in enumerate(self._lines)],
        )

    def save(self) -> None:
        """Send the whole prescription to the service. It checks the patient, branch, prescriber and lines."""
        branch_id = self._branch_ids.get(self.branch_box.get())
        lines = list(self._lines)
        ok, prescription = self.app.guarded(
            lambda: self.dispensing.create_prescription(
                self.patient_entry.get(), branch_id, self.prescriber_entry.get(), lines
            )
        )
        if ok:
            self.app.set_status(f"Prescription #{prescription.prescription_id} saved as pending.")
            self.clear()

    def clear(self) -> None:
        """Reset the form and the line list."""
        self.patient_entry.delete(0, "end")
        self.prescriber_entry.delete(0, "end")
        self.branch_box.set("")
        self._lines = []
        self.qty_spin.set(1)
        self._show_lines()

    def refresh(self) -> None:
        """Reload the branch and medicine drop-downs."""
        self._branch_ids = {b.name: b.branch_id for b in self.inventory.list_branches()}
        self._medicine_codes = {f"{m.code} - {m.name}": m.code for m in self.inventory.list_medicines()}
        self.branch_box["values"] = list(self._branch_ids)
        self.medicine_box["values"] = list(self._medicine_codes)


# ---------------------------------------------------------------------------
# S6 - Dispense (FR-10 to FR-14)
# ---------------------------------------------------------------------------

def fill_pending_table(app: "PharmacyApp", tree: ttk.Treeview) -> None:
    """Fill a table with pending prescriptions and keep the current selection if it still exists."""
    branch_names = {b.branch_id: b.name for b in app.inventory.list_branches()}
    previous = selected_id(tree)
    rows = []
    for prescription in app.dispensing.list_pending_prescriptions():
        rows.append(
            (
                prescription.prescription_id,
                (
                    prescription.prescription_id,
                    prescription.patient_id,
                    branch_names.get(prescription.branch_id, "?"),
                    prescription.prescriber_code,
                    len(prescription.lines()),
                ),
            )
        )
    replace_rows(tree, rows)
    if previous is not None and tree.exists(str(previous)):
        tree.selection_set(str(previous))


class DispenseScreen(BaseScreen):
    """List pending prescriptions, show their lines, and dispense one."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)

        top = ttk.LabelFrame(self, text="Pending prescriptions", padding=8)
        top.pack(fill="both", expand=True)
        frame, self.pending_table = make_table(top, PENDING_COLUMNS, height=6)
        frame.pack(fill="both", expand=True)
        self.pending_table.bind("<<TreeviewSelect>>", self.show_selected)

        detail = ttk.LabelFrame(self, text="Selected prescription", padding=8)
        detail.pack(fill="both", expand=True, pady=(12, 0))
        self.detail_label = ttk.Label(detail, text="Select a prescription to see its lines.")
        self.detail_label.pack(anchor="w")
        frame2, self.detail_table = make_table(
            detail, [("medicine", "Medicine (with type)", 480), ("quantity", "Quantity", 100)], height=6
        )
        frame2.pack(fill="both", expand=True, pady=(6, 0))

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Button(buttons, text="Dispense", command=self.dispense).pack(side="right")

    def show_selected(self, _event=None) -> None:
        """Show the lines of the selected prescription, using each medicine's describe() text."""
        prescription_id = selected_id(self.pending_table)
        rows, header = [], "Select a prescription to see its lines."
        if prescription_id is not None:
            try:
                prescription = self.dispensing.get_prescription(prescription_id)
            except PharmacyError:
                prescription = None   # the row is stale; show the empty state instead
            if prescription is not None:
                header = (
                    f"Prescription #{prescription_id}: patient {prescription.patient_id}, "
                    f"prescriber {prescription.prescriber_code}"
                )
                for index, line in enumerate(prescription.lines()):
                    medicine = self.inventory.get_medicine(line.medicine_code)
                    rows.append((index, (medicine.describe(), line.quantity)))
        self.detail_label.config(text=header)
        replace_rows(self.detail_table, rows)

    def dispense(self) -> None:
        """Ask for confirmation, then dispense the selected prescription."""
        prescription_id = selected_id(self.pending_table)
        if prescription_id is None:
            messagebox.showwarning("Select a prescription", "Select a pending prescription first.", parent=self)
            return
        confirmed = messagebox.askyesno(
            "Confirm dispense",
            f"Dispense prescription #{prescription_id}?\nStock will be reduced. This cannot be undone.",
            parent=self,
        )
        if not confirmed:
            return
        ok, _ = self.app.guarded(lambda: self.dispensing.dispense(prescription_id))
        if ok:
            self.app.set_status(f"Prescription #{prescription_id} dispensed.")
            messagebox.showinfo("Dispensed", f"Prescription #{prescription_id} dispensed.", parent=self)

    def refresh(self) -> None:
        """Reload the pending list and the detail pane."""
        fill_pending_table(self.app, self.pending_table)
        self.show_selected()


# ---------------------------------------------------------------------------
# S7 - Low Stock (FR-15)
# ---------------------------------------------------------------------------

class LowStockScreen(BaseScreen):
    """List every stock item at or below its reorder level, optionally for one branch."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._branch_ids: Dict[str, int] = {}

        controls = ttk.Frame(self)
        controls.pack(fill="x")
        ttk.Label(controls, text="Branch").pack(side="left")
        self.branch_box = ttk.Combobox(controls, width=30, state="readonly")
        self.branch_box.pack(side="left", padx=8)
        self.branch_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(controls, text="Refresh", command=self.refresh).pack(side="left")

        frame, self.table = make_table(
            self,
            [
                ("branch", "Branch", 170),
                ("code", "Code", 100),
                ("name", "Medicine", 250),
                ("quantity", "On hand", 90),
                ("reorder", "Reorder level", 110),
            ],
            height=12,
        )
        frame.pack(fill="both", expand=True, pady=(12, 0))

        self.info_var = tk.StringVar()
        ttk.Label(self, textvariable=self.info_var).pack(anchor="w", pady=(8, 0))

    def refresh(self) -> None:
        """Reload the branch filter and the low-stock rows."""
        self._branch_ids = {b.name: b.branch_id for b in self.inventory.list_branches()}
        self.branch_box["values"] = [ALL_BRANCHES, *self._branch_ids]
        if self.branch_box.get() not in self.branch_box["values"]:
            self.branch_box.set(ALL_BRANCHES)

        chosen = self._branch_ids.get(self.branch_box.get())   # None means all branches
        items = self.inventory.list_low_stock(chosen)
        replace_rows(
            self.table,
            [
                (
                    index,
                    (item.branch_name, item.medicine_code, item.medicine_name, item.quantity, item.reorder_level),
                )
                for index, item in enumerate(items)
            ],
        )
        if items:
            self.info_var.set(f"{len(items)} item(s) at or below their reorder level.")
        else:
            self.info_var.set("No items are at or below reorder level.")


# ---------------------------------------------------------------------------
# S8 - Cancel Prescription (Advanced, FR-A1)
# ---------------------------------------------------------------------------

class CancelPrescriptionScreen(BaseScreen):
    """Cancel a pending prescription. Dispensed prescriptions cannot be cancelled."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        ttk.Label(
            self,
            text="Only pending prescriptions can be cancelled. A dispensed prescription is final.",
        ).pack(anchor="w", pady=(0, 8))
        frame, self.pending_table = make_table(self, PENDING_COLUMNS, height=12)
        frame.pack(fill="both", expand=True)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Refresh", command=self.refresh).pack(side="left")
        ttk.Button(buttons, text="Cancel Prescription", command=self.cancel).pack(side="right")

    def cancel(self) -> None:
        """Ask for confirmation, then cancel the selected prescription."""
        prescription_id = selected_id(self.pending_table)
        if prescription_id is None:
            messagebox.showwarning("Select a prescription", "Select a pending prescription first.", parent=self)
            return
        if not messagebox.askyesno(
            "Confirm cancellation", f"Cancel prescription #{prescription_id}?", parent=self
        ):
            return
        ok, _ = self.app.guarded(lambda: self.dispensing.cancel(prescription_id))
        if ok:
            self.app.set_status(f"Prescription #{prescription_id} cancelled.")

    def refresh(self) -> None:
        """Reload the pending list."""
        fill_pending_table(self.app, self.pending_table)


# ---------------------------------------------------------------------------
# S9 - Transfer Stock (Advanced, FR-A2)
# ---------------------------------------------------------------------------

class TransferStockScreen(BaseScreen):
    """Move stock of one medicine from one branch to another, as one transaction."""

    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self._branch_ids: Dict[str, int] = {}
        self._medicine_codes: Dict[str, str] = {}

        form = ttk.LabelFrame(self, text="Transfer stock between branches", padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.from_box = self.add_combo(form, "From branch", 0)
        self.to_box = self.add_combo(form, "To branch", 1)
        self.medicine_box = self.add_combo(form, "Medicine", 2)
        ttk.Label(form, text="Quantity").grid(row=3, column=0, sticky="w", pady=3)
        self.qty_spin = ttk.Spinbox(form, from_=1, to=1000000, width=10)
        self.qty_spin.set(1)
        self.qty_spin.grid(row=3, column=1, sticky="w", pady=3)
        ttk.Button(form, text="Transfer", command=self.transfer).grid(
            row=4, column=1, sticky="w", pady=(8, 0)
        )

    def transfer(self) -> None:
        """Send the transfer to the service, which checks the stock and makes both changes together."""
        source_name, destination_name = self.from_box.get(), self.to_box.get()
        source = self._branch_ids.get(source_name)
        destination = self._branch_ids.get(destination_name)
        code = self._medicine_codes.get(self.medicine_box.get())
        if source is None or destination is None or code is None:
            messagebox.showwarning(
                "Incomplete transfer",
                "Select a source branch, a destination branch and a medicine.",
                parent=self,
            )
            return
        quantity = self.qty_spin.get()
        ok, _ = self.app.guarded(
            lambda: self.inventory.transfer_stock(code, source, destination, quantity)
        )
        if ok:
            self.app.set_status(f"Moved {quantity} units of {code} from {source_name} to {destination_name}.")
            self.qty_spin.set(1)

    def refresh(self) -> None:
        """Reload the branch and medicine drop-downs."""
        self._branch_ids = {b.name: b.branch_id for b in self.inventory.list_branches()}
        self._medicine_codes = {f"{m.code} - {m.name}": m.code for m in self.inventory.list_medicines()}
        self.from_box["values"] = list(self._branch_ids)
        self.to_box["values"] = list(self._branch_ids)
        self.medicine_box["values"] = list(self._medicine_codes)


# Tabs shown in the notebook, in order. Defined after the classes they refer to.
SCREENS = [
    ("Dashboard", DashboardScreen),
    ("Register Medicine", RegisterMedicineScreen),
    ("Branches", BranchesScreen),
    ("Prescribers", PrescribersScreen),
    ("Receive Stock", ReceiveStockScreen),
    ("Create Prescription", CreatePrescriptionScreen),
    ("Dispense", DispenseScreen),
    ("Low Stock", LowStockScreen),
    ("Cancel", CancelPrescriptionScreen),
    ("Transfer Stock", TransferStockScreen),
]


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class PharmacyApp(tk.Tk):
    """The main window. It holds the notebook of screens and the single error path."""

    def __init__(self, inventory, dispensing) -> None:
        super().__init__()
        # Store the services first, because the screens read them when they are created.
        self.inventory = inventory
        self.dispensing = dispensing

        self.title("Campus Pharmacy - Inventory, Dispensing and Reporting")
        self.geometry("1000x660")
        self.minsize(900, 600)

        self._status = tk.StringVar(value="Ready")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.screens: List[BaseScreen] = []
        for title, screen_class in SCREENS:
            screen = screen_class(self.notebook, self)
            self.notebook.add(screen, text=title)
            self.screens.append(screen)
        # Reload data whenever the user switches tab, so each tab shows current values.
        self.notebook.bind("<<NotebookTabChanged>>", lambda _event: self.refresh_all())

        status_bar = ttk.Label(self, textvariable=self._status, anchor="w", relief="sunken", padding=(8, 2))
        status_bar.pack(fill="x", side="bottom", padx=8, pady=8)

        self.refresh_all()

    def set_status(self, text: str) -> None:
        """Show a message in the status bar at the bottom of the window."""
        self._status.set(text)

    def refresh_all(self) -> None:
        """Ask every screen to reload its data from the services."""
        for screen in self.screens:
            screen.refresh()

    def guarded(self, action):
        """
        Run one service call and handle its outcome in one place (FR-18).

        Returns (True, result) when the call succeeds, or (False, None) after
        showing an error dialog. Domain errors show their own message. Any other
        error is treated as a bug: it is printed to the console and shown as an
        'unexpected' dialog, so the window does not close silently.
        """
        try:
            result = action()
        except PharmacyError as exc:
            self._status.set(f"Rejected: {exc}")
            messagebox.showerror("Cannot complete action", str(exc), parent=self)
            self.refresh_all()
            return False, None
        except Exception as exc:  # noqa: BLE001 - deliberate catch-all for unexpected bugs
            traceback.print_exc()
            self._status.set("Unexpected error - see the console for details.")
            messagebox.showerror("Unexpected error", f"Something went wrong:\n{exc}", parent=self)
            self.refresh_all()
            return False, None
        self.refresh_all()
        return True, result
