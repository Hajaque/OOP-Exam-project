# Multi-Branch Campus Pharmacy Inventory, Dispensing and Reporting System

A desktop application for managing medicine stock, prescriptions and dispensing across the Uganda Christian University (UCU) campus pharmacy branches. It is built with Python, Tkinter and SQLite, and it works without an internet connection.

- **Course unit:** CSC2105 Object-Oriented Programming Using Python
- **Programme:** BSDS 2:1
- **Project:** Advent 2026 project-based exam (Milestones 2 and 3 implementation)
- **Institution:** Faculty of Engineering, Design and Technology, Department of Computing and Technology, Uganda Christian University, Mukono
- **Repository:** https://github.com/Hajaque/OOP-Exam-project

## Group members

1. Bulima Ezekiel (M25B38/028, B32918)
2. Aponi Allan Daniel (M25B38/029, B32919)
3. Ajak Deng Garang (M25B38/031, B32921)
4. Kasujja John Baker (M25B38/042, B32880)
5. Mubale Wilson (M25B38/027, B27012)

## Contents

1. What the system does
2. Requirements
3. Project layout
4. Getting started
5. Running the tests
6. Architecture
7. Milestone 1 traceability
8. Business rules
9. Sample data
10. Milestone 3: defects found and fixed
11. Known limitations
12. AI assistance declaration

---

## 1. What the system does

The system follows the design in our Milestone 1 report, which was based on a visit to Allan Galpin Health Centre at the UCU Main Campus. It supports:

- Registering medicines (ordinary or controlled) with a unique code, price and reorder level.
- Creating branches. Branch names must be unique, ignoring letter case.
- Managing the list of authorised prescribers for controlled medicines.
- Receiving stock into a branch. Quantities are kept separately for each medicine and branch.
- Viewing a dashboard of current stock levels, low-stock items and out-of-stock items across branches.
- Creating prescriptions with one or more lines.
- Dispensing a prescription in one atomic step, so a failed dispense changes nothing.
- Listing low-stock items, meaning stock at or below the reorder level.
- Cancelling a pending prescription.
- Transferring stock from one branch to another.

Reports (dispensing history and stock valuation) were designed but are **not implemented**. See section 11.

## 2. Requirements

- Python 3.10 or newer. The code was tested with Python 3.12.
- No third-party packages. The project uses only the standard library: `sqlite3`, `tkinter`, `decimal`, `unittest`, `argparse` and `pathlib`.
- On Linux, install Tkinter if it is missing:

```bash
sudo apt install python3-tk
```

Because there are no external dependencies, there is no `requirements.txt` file and nothing to install with `pip`.

## 3. Project layout

```
pharmacy_system/
  main.py                  starts the desktop application
  README.md                this file
  TEST_CHECKLIST.md        manual checklist for the GUI and the live demonstration
  .gitignore               ignores database files and Python cache files
  pharmacy/                the core system, with no GUI code
    __init__.py            package description
    exceptions.py          domain error hierarchy
    domain.py              Medicine hierarchy, Branch, StockItem, Prescription, PrescriberRegistry
    schema.py              CREATE TABLE statements, indexes and the status trigger
    repository.py          the only module that runs SQL; manages transactions
    services.py            use cases: InventoryService and DispensingService
    seed.py                fictional sample data
  gui/
    app.py                 Tkinter interface with ten screens
  tests/                   automated tests (standard library unittest)
  data/                    the SQLite database file is created here
```

## 4. Getting started

Run every command from the project root, which is the folder that contains `main.py`.

**Start the application**

```bash
python main.py
```

The database is created automatically on first launch, and sample data is loaded only if the database has no medicines. Starting the application again keeps the existing data.

**Start from a clean database with sample data**

```bash
python main.py --fresh
```

**Use a different database file**

```bash
python main.py --db path/to/file.db
```

The window has ten tabs, including a Dashboard that summarizes total units, tracked branch/medicine pairs, low stock and out-of-stock items. The other tabs are Register Medicine, Branches, Prescribers, Receive Stock, Create Prescription, Dispense, Low Stock, Cancel and Transfer Stock. A status bar at the bottom shows the result of the last action, and every rejected action shows a dialog that explains why.

## 5. Running the tests

```bash
python -m unittest discover -s tests -t .
```

- The full suite has 92 tests. Most of them run without a display.
- The three GUI smoke tests in `tests/test_gui_smoke.py` need Tkinter and a display. Without one they are skipped.
- On a headless Linux machine, run the GUI tests under a virtual display:

```bash
xvfb-run -a python -m unittest tests.test_gui_smoke
```

- Each test uses its own in-memory database, so tests do not affect each other.
- The sample data is fixed, so the expected quantities in the tests are always the same.
- The manual checks for the interface are in `TEST_CHECKLIST.md`. Run them on a fresh database created with `python main.py --fresh`.

## 6. Architecture

The system has four layers. Each layer only talks to the layer below it.

1. **GUI** (`gui/app.py`): shows the screens and collects input. It calls only the services.
2. **Services** (`pharmacy/services.py`): coordinate use cases such as dispensing.
3. **Domain** (`pharmacy/domain.py`): holds the business rules. It contains no SQL and no GUI code.
4. **Repository** (`pharmacy/repository.py`): the only code that executes SQL and controls transactions.

`tests/test_architecture.py` checks these boundaries automatically.

**Polymorphism.** `DispensingService.dispense` calls `medicine.can_dispense(...)` on every line and never checks the medicine type with `isinstance()`. Only the repository chooses the concrete subclass (`OrdinaryMedicine` or `ControlledMedicine`), based on the `is_controlled` column.

**Errors.** Every business-rule failure raises a subclass of `PharmacyError`, so the GUI can catch one exception type and show a readable message without exposing SQLite details.

## 7. Milestone 1 traceability

Each element of the Milestone 1 design and where it is implemented:

- Medicine (abstract), OrdinaryMedicine and ControlledMedicine: `pharmacy/domain.py`
- Branch, StockItem, PrescriptionLine, Prescription and PrescriptionStatus: `pharmacy/domain.py`
- PrescriberRegistry (allow-list, rule R4): `pharmacy/domain.py`
- Exception hierarchy (Figure 3.3, Section 5.3): `pharmacy/exceptions.py`
- Repository with begin, commit and rollback (Sections 5.2 and 9.6): `pharmacy/repository.py`
- InventoryService and DispensingService (Section 5.2): `pharmacy/services.py`
- Schema, indexes and trigger (Section 9): `pharmacy/schema.py`
- Low-stock query (Section 9.5): `pharmacy/repository.py`, function `list_low_stock`
- Atomic dispense flow (Section 4.2, sequence diagram A.5): `pharmacy/services.py`, `DispensingService.dispense`
- Ten Tkinter screens (Section 10.2): `gui/app.py`
- Test cases TC-01 to TC-23 and TC-25 to TC-28: automated tests in `tests/`
- Test case TC-29: the manual checklist in `TEST_CHECKLIST.md`
- Test case TC-24 (reports): not implemented
- Test case TC-30 (linter): not run

## 8. Business rules

Each rule is enforced in up to three places. The domain class checks it first and raises a clear error. The service checks rules that involve several objects. SQLite constraints are the last safeguard, so even a coding mistake cannot store invalid data.

**Medicine code, price and reorder level.** The code must be unique, the price positive and the reorder level not negative.
- Domain: `Medicine` setters
- Service: `register_medicine`
- SQLite: PRIMARY KEY and CHECK constraints

**Stock is never negative.**
- Domain: `StockItem.remove`
- Service: stock is checked before the change
- SQLite: `CHECK (quantity >= 0)`

**Dispensing is atomic.** If any line fails, nothing is saved.
- Service: `dispense` runs inside begin and commit, with rollback on any error
- SQLite: the transaction

**A controlled medicine needs an authorised prescriber.**
- Domain: `ControlledMedicine.can_dispense`
- Service: the allow-list is loaded at dispense time
- SQLite: the `authorised_prescribers` table

**Dispensed or cancelled prescriptions cannot change.**
- Domain: `Prescription.ensure_dispensable`
- Service: the status is checked before the transaction
- SQLite: a trigger and a conditional UPDATE

**Low stock means quantity at or below the reorder level.**
- Domain: `StockItem.is_low`
- Service: `list_low_stock`
- SQLite: a single join query

## 9. Sample data

Sample data is in `pharmacy/seed.py` and uses only fictional identifiers.

- **Branches:** Main Campus, Kampala Campus and Mbale Campus.
- **Medicines:** PARA500, AMOX250, ORS001, MORPH10 and DIAZ5. MORPH10 and DIAZ5 are controlled.
- **Authorised prescribers (simulated):** DR-001 and DR-014.
- **Patients:** fictional identifiers such as PAT-0007.

Never replace these with real patient records in a public repository.

## 10. Milestone 3: defects found and fixed

Milestone 3 requires the defects found after Milestones 1 and 2 to be documented.

**D1. Branch names were case-sensitive.** "Mbale Campus" and "mbale campus" could both be created.
- Found by: checking the Section 9.4 schema directly in SQLite, which accepted both rows.
- Fix: `branches.name` now uses `COLLATE NOCASE`.
- Tests: `test_fr05_duplicate_branch_name_is_rejected_ignoring_case` and `test_branch_names_are_unique_ignoring_case`.

**D2. A new prescriber was not seen until the application restarted.** The design gives `DispensingService` a `PrescriberRegistry` at construction.
- Found by: planning how the allow-list reaches the dispense step.
- Fix: the allow-list is reloaded from SQLite at every dispense.
- Test: `test_tc19_add_dispense_remove_dispense_again`.

**D3. The architecture test treated the interface text "Select a prescription" as SQL.** It searched for `SELECT` ignoring case.
- Found by: the first run of the test suite.
- Fix: case-sensitive patterns that match real SQL statements. This was a test defect, not an application defect.

**D4. Two dispense requests at the same time could both pass the "is it pending?" check.** A prescription could be dispensed twice.
- Found by: reviewing the dispense transaction.
- Fix: the status update uses `WHERE status = 'pending'` and fails if no row changed.
- Test: `test_status_update_applies_only_to_pending_rows`.

**D5. The GUI used a font name that does not exist on every system.**
- Found by: reviewing the GUI code.
- Fix: the font setting was removed, so the platform default is used.

## 11. Known limitations

These items are known and were not implemented. The system is an academic prototype and is not ready for clinical use.

- **Reports (FR-A3, screen S10).** Dispensing history and stock valuation are not implemented. Cancel and transfer are implemented.
- **Login and roles.** There are no user accounts, login or role-based access control (findings F7 and F10).
- **Audit trail.** There are no dispensed-by or dispensed-at fields and no append-only stock ledger (finding F8). These are natural next steps.
- **Money precision.** Unit price is stored as SQLite REAL, as the design specifies, so very precise prices could be affected by binary rounding. Integer minor units would be the proper fix.
- **GUI testing.** The GUI smoke tests need a real or virtual display. Run them on your own machine before the demonstration.
- **No linter run.** Test case TC-30 has not been run.
- **Integrations.** Procurement and finance references are recorded only. There is no connection to those systems.
- **Deployment.** SQLite suits a local prototype. A real multi-campus deployment would need database hosting, backups, concurrency control, access control and a privacy review.

## 12. AI assistance declaration

We, the members of this group, make the following declaration in line with exam instruction 5, which requires students to declare any AI assistance used for wording or debugging.

### 12.1 Tool used

We used **Claude**, an AI assistant made by Anthropic, through its web chat interface.

### 12.2 How AI was used

- **README.** Claude was used to review this README, correct its wording, reorganise it into a clearer format and write this declaration. It also checked the README's statements against the project files.
- **Presentation.** Claude was used to turn our Milestones 1 to 3 implementation report into presentation slides.
- **Checking.** Claude ran the automated test suite on our submitted archive and found a stray character at the start of `pharmacy/exceptions.py` that stopped the program from loading. Claude suggested the one-character fix, and we applied it ourselves.

**Group to confirm before submission:** if you also used AI for anything else, add it here in the same style, naming the file or document and what the help was (for example code comments, debugging suggestions, or report wording). If you used AI for nothing else, delete this paragraph and keep the list above as written.

### 12.3 What AI did not do

- AI did not replace our own design work, our consultation visit to Allan Galpin Health Centre, or our testing decisions.
- The sample data is fictional, and no real patient information was given to the AI tool.

### 12.4 Our responsibility

- We reviewed all AI-assisted material before including it.
- We understand the code in this repository and can explain any part of it during the demonstration, including the layers, the Medicine class hierarchy, the exception hierarchy and the dispensing transaction.
- We accept full responsibility for everything in this submission, including any parts where AI helped.

### 12.5 Declared by

Bulima Ezekiel, Aponi Allan Daniel, Ajak Deng Garang, Kasujja John Baker and Mubale Wilson

Date: 3 December 2026
