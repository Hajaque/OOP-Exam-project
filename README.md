# Multi-Branch Campus Pharmacy: Inventory, Dispensing and Reporting System

CSC2105 Object-Oriented Programming Using Python, Advent 2026 project-based exam.
This repository contains Milestones 2 and 3. The implementation follows the design in the Milestone 1 report.

## 1. Requirements

Python 3.10 or newer (tested with Python 3.12). No third-party packages are needed. The project uses only the standard library (sqlite3, tkinter, decimal, unittest, argparse), as the exam brief requires. On Linux, install tkinter if it is missing, for example with `sudo apt install python3-tk`.

## 2. Project layout

```
pharmacy_system/
  main.py                  start the desktop application
  requirements.txt         dependency list (none beyond the standard library)
  README.md                this file
  TEST_CHECKLIST.md        manual checklist for the GUI and the live demonstration
  pharmacy/                the core system, with no GUI code
    exceptions.py          domain error hierarchy (Milestone 1, Figure 3.3)
    domain.py              Medicine hierarchy, Branch, StockItem, Prescription, PrescriberRegistry
    schema.py              SQLite CREATE TABLE statements, indexes and status trigger
    repository.py          the only module that runs SQL; manages transactions
    services.py            use cases: InventoryService and DispensingService
    seed.py                fictional sample data
  gui/
    app.py                 tkinter interface with nine screens
  tests/                   automated tests (standard library unittest)
  data/                    the SQLite database file is created here
```

## 3. Creating the database and loading sample data

The database is created automatically the first time the application starts. The schema is created with `CREATE TABLE IF NOT EXISTS`, so starting the application again keeps the existing data. Sample data is loaded only when the database contains no medicines.

To create a fresh database with the sample data, run the following from the project root:

```bash
python main.py --fresh
```

To use a different database file, add `--db path/to/file.db`. The SQL that creates the schema is in `pharmacy/schema.py`, and it matches Milestone 1, Section 9.4.

## 4. Running the application

```bash
python main.py
```

The window has nine tabs. Register Medicine, Branches, Prescribers, Receive Stock, Create Prescription, Dispense, Low Stock, Cancel and Transfer Stock. A status bar at the bottom shows the result of the last action. Every rejected action shows a dialog that explains why.

## 5. Running the tests

Run the tests from the project root:

```bash
python -m unittest discover -s tests -t .
```

The non-GUI tests run without a display. The three GUI smoke tests in `tests/test_gui_smoke.py` run when tkinter and a display are available. On a headless Linux machine, run them under a virtual display:

```bash
xvfb-run -a python -m unittest tests.test_gui_smoke
```

The sample data is fixed, so the expected quantities in the tests are always the same. Each test uses its own in-memory database, which keeps tests independent of each other.

## 6. Architecture and Milestone 1 traceability

The system uses four layers. The GUI calls only the services. The services use domain objects and the repository. The repository is the only code that executes SQL. The domain holds the business rules and has no database or GUI code. The architecture test in `tests/test_architecture.py` checks these boundaries automatically.

| Milestone 1 element | Implemented in |
| --- | --- |
| Medicine (abstract), OrdinaryMedicine, ControlledMedicine (Section 5.1, 6) | `domain.py` |
| Branch, StockItem, PrescriptionLine, Prescription, PrescriptionStatus | `domain.py` |
| PrescriberRegistry (allow-list, rule R4) | `domain.py` |
| Exception hierarchy (Figure 3.3, Section 5.3) | `exceptions.py` |
| Repository, with begin, commit and rollback (Section 5.2, 9.6) | `repository.py` |
| InventoryService, DispensingService (Section 5.2) | `services.py` |
| Schema DDL, indexes and trigger (Section 9) | `schema.py` |
| Low-stock query (Section 9.5) | `repository.py`, `list_low_stock` |
| Atomic dispense flow (Section 4.2, sequence diagram A.5) | `services.py`, `DispensingService.dispense` |
| Nine tkinter screens (Section 10.2) | `gui/app.py` |
| Test cases TC-01 to TC-30 (Section 11.5) | `tests/` for TC-01 to TC-23, TC-25 to TC-28. TC-29 is the manual checklist in `TEST_CHECKLIST.md`. TC-24 (reports) is not implemented, and TC-30 (linter) is not run. See section 9. |

Polymorphism is used in one place. `DispensingService.dispense` calls `medicine.can_dispense(...)` on each line. The service never uses `isinstance()` to check the type. The repository is the only place that chooses the concrete subclass, based on the `is_controlled` column.

## 7. Business rules and where they are enforced

Each rule is enforced in up to three layers. The domain class checks it first and raises a clear error. The service checks rules that cover several objects. SQLite constraints are the last safeguard, so even a coding mistake cannot store invalid data.

| Rule | Domain | Service | SQLite |
| --- | --- | --- | --- |
| Unique medicine code, positive price, non-negative reorder level | `Medicine` setters | `register_medicine` | PRIMARY KEY, CHECK |
| Stock never negative | `StockItem.remove` | stock check before the change | CHECK (quantity >= 0) |
| Atomic dispense | n/a | `dispense` inside begin/commit, rollback on any error | transaction |
| Controlled medicine needs an allowed prescriber | `ControlledMedicine.can_dispense` | allow-list loaded at dispense time | authorised_prescribers table |
| Dispensed or cancelled prescriptions cannot change | `Prescription.ensure_dispensable` | status checked before the transaction | trigger, and the conditional UPDATE |
| Low stock is quantity at or below the reorder level | `StockItem.is_low` | `list_low_stock` | single join query |

## 8. Sample data

Sample data is in `pharmacy/seed.py`. It uses only fictional identifiers. The branches are Main Campus, Kampala Campus and Mbale Campus. The medicines are PARA500, AMOX250, ORS001, MORPH10 and DIAZ5, where MORPH10 and DIAZ5 are controlled. The simulated allow-list contains DR-001 and DR-014. Patient identifiers in the examples are fictional, such as PAT-0007.

## 9. Milestone 3: defects found and improvements made

Milestone 3 requires the defects found after Milestones 1 and 2 to be documented. The defects are listed below, with the evidence that confirms each one and the fix.

| ID | Defect or gap | How it was found | Fix and evidence |
| --- | --- | --- | --- |
| D1 | Branch names were case-sensitive. "Mbale Campus" and "mbale campus" could both be created as separate branches. | Checked the Section 9.4 DDL directly in SQLite. It accepted both rows. | `branches.name` now uses `COLLATE NOCASE`. Tests: `test_fr05_duplicate_branch_name_is_rejected_ignoring_case`, `test_branch_names_are_unique_ignoring_case`. |
| D2 | The design gives `DispensingService` a `PrescriberRegistry` at construction. A prescriber added on the Prescribers screen would not be seen by the dispensing service until the application restarted. | Found while planning how the allow-list would reach the dispense step. | The allow-list is reloaded from SQLite at each dispense. Test: `test_tc19_add_dispense_remove_dispense_again`. |
| D3 | The architecture test flagged the UI text "Select a prescription" as SQL, because it searched for `SELECT` case-insensitively. | Found when the test suite was first run. | Replaced with case-sensitive SQL patterns that match real statements. This was a test defect, not an application defect. |
| D4 | Two dispense requests running at the same time could both pass the "is it pending?" check before either one committed, so a prescription could be dispensed twice. | Found during review of the dispense transaction. | The status update uses `WHERE status = 'pending'` and fails if no row changed. Test: `test_status_update_applies_only_to_pending_rows`. |
| D5 | The GUI used a font family name that does not exist on all systems. | Found during review of the GUI code. | Removed, and the default font is used. |

Limitations that are known and were not implemented:

| Item | Reason |
| --- | --- |
| Unit price is stored as REAL, as in the design DDL. Very precise prices could be affected by binary rounding. | Storing integer minor units would be the proper fix. It was left as the design specifies. |
| User accounts, login and role-based access control (findings F7, F10) | These are described in the Milestone 1 findings but are not among the Milestone 2 and 3 requirements. |
| Dispensed-by and dispensed-at fields and an append-only stock ledger (finding F8) | Not in the Section 9.4 DDL. They are a natural next step. |
| Reports (FR-A3, screen S10), dispensing history and stock valuation | These are Advanced requirements. Cancel and transfer are implemented, and reports are not. |
| The GUI was checked with a scripted stand-in for tkinter in the development environment, and the GUI smoke tests need a real display. Run them on your own machine before the demonstration. | See section 5. |

## 10. AI assistance declaration

Exam instruction 5 requires students to declare any AI assistance used for wording or debugging. The group should complete this section before submission.

[Group to complete: state which parts were written with AI assistance, for example comments or debugging suggestions, and confirm that the group understands and can explain all of the code.]
