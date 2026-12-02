"""
schema.py - SQLite schema for the pharmacy system.

This is the reference DDL from Milestone 1, Section 9.4, with three changes:
  1. Every statement uses IF NOT EXISTS, so restarting the app does not fail
     and existing data is kept (requirement FR-17).
  2. branches.name uses COLLATE NOCASE, so 'Mbale Campus' and 'mbale campus'
     are treated as the same branch (defect D1, see README).
  3. The optional status trigger (INV-13 and INV-14) is included.

PRAGMA foreign_keys = ON is required for FOREIGN KEY checks to run. It is
also set on every connection in repository.connect().
"""

import sqlite3

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- Medicine catalogue. A medicine is either ordinary (is_controlled = 0)
-- or controlled (is_controlled = 1). The Python subclass is chosen from this flag.
CREATE TABLE IF NOT EXISTS medicines (
    code           TEXT PRIMARY KEY CHECK (length(trim(code)) > 0),
    name           TEXT NOT NULL CHECK (length(trim(name)) > 0),
    unit_price     REAL NOT NULL CHECK (unit_price > 0),
    reorder_level  INTEGER NOT NULL CHECK (reorder_level >= 0),
    is_controlled  INTEGER NOT NULL DEFAULT 0 CHECK (is_controlled IN (0, 1))
);

-- Dispensing points. Name is unique and case-insensitive (defect D1 fix).
CREATE TABLE IF NOT EXISTS branches (
    branch_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(trim(name)) > 0)
);

-- Stock is held per medicine and per branch. There is exactly one row per pair (INV-07).
CREATE TABLE IF NOT EXISTS stock (
    medicine_code  TEXT NOT NULL REFERENCES medicines(code),
    branch_id      INTEGER NOT NULL REFERENCES branches(branch_id),
    quantity       INTEGER NOT NULL CHECK (quantity >= 0),
    PRIMARY KEY (medicine_code, branch_id)
);

-- One row per prescription (the header). Lines are stored in prescription_lines.
CREATE TABLE IF NOT EXISTS prescriptions (
    prescription_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id       TEXT NOT NULL CHECK (length(trim(patient_id)) > 0),
    branch_id        INTEGER NOT NULL REFERENCES branches(branch_id),
    prescriber_code  TEXT NOT NULL CHECK (length(trim(prescriber_code)) > 0),
    status           TEXT NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'dispensed', 'cancelled')),
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- The medicines and quantities requested on each prescription.
-- UNIQUE stops the same medicine appearing twice on one prescription (assumption A9).
CREATE TABLE IF NOT EXISTS prescription_lines (
    line_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    prescription_id  INTEGER NOT NULL
                     REFERENCES prescriptions(prescription_id) ON DELETE CASCADE,
    medicine_code    TEXT NOT NULL REFERENCES medicines(code),
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    UNIQUE (prescription_id, medicine_code)
);

-- Simulated allow-list of prescribers allowed to dispense controlled medicines.
-- It is deliberately not linked by foreign key to prescriptions (Section 9.3).
CREATE TABLE IF NOT EXISTS authorised_prescribers (
    prescriber_code  TEXT PRIMARY KEY CHECK (length(trim(prescriber_code)) > 0)
);

-- Indexes for the per-branch stock query, the line lookup and the pending list.
CREATE INDEX IF NOT EXISTS idx_stock_branch ON stock(branch_id);
CREATE INDEX IF NOT EXISTS idx_lines_prescription ON prescription_lines(prescription_id);
CREATE INDEX IF NOT EXISTS idx_prescriptions_status ON prescriptions(status, branch_id);

-- Database-level guard (INV-13, INV-14): once a prescription is dispensed or
-- cancelled, its status can never change, even if a coding mistake tries.
CREATE TRIGGER IF NOT EXISTS trg_prescription_status_guard
BEFORE UPDATE OF status ON prescriptions
WHEN OLD.status IN ('dispensed', 'cancelled')
BEGIN
    SELECT RAISE(ABORT, 'Prescription status is final');
END;
"""


def create_schema(connection: sqlite3.Connection) -> None:
    """Create all tables, indexes and triggers. Safe to call on an existing database."""
    connection.executescript(SCHEMA_SQL)
