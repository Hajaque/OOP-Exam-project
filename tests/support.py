"""
support.py - Shared helpers for the test suite.

make_harness() gives every test its own in-memory SQLite database loaded with
the same fixed sample data (pharmacy/seed.py). Tests therefore never affect
each other, and every run is reproducible (Milestone 3: reproducible test data).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from pharmacy.repository import Repository, connect
from pharmacy.seed import load_sample_data
from pharmacy.services import DispensingService, InventoryService


@dataclass
class Harness:
    """Everything a test needs: the connection, the repository and both services."""

    connection: object
    repository: Repository
    inventory: InventoryService
    dispensing: DispensingService

    def branch_id(self, name: str) -> int:
        """Look up a branch id by its name (the seed uses fixed names)."""
        for branch in self.inventory.list_branches():
            if branch.name == name:
                return branch.branch_id
        raise KeyError(name)

    def snapshot(self) -> Dict[str, List[Tuple]]:
        """
        Copy every table's contents into plain tuples.

        Comparing two snapshots shows whether the database changed at all.
        This is how the atomicity tests prove that a rollback left no trace (NFR-02).
        """
        tables = {
            "medicines": "SELECT * FROM medicines ORDER BY code",
            "branches": "SELECT * FROM branches ORDER BY branch_id",
            "stock": "SELECT * FROM stock ORDER BY medicine_code, branch_id",
            "prescriptions": "SELECT * FROM prescriptions ORDER BY prescription_id",
            "prescription_lines": "SELECT * FROM prescription_lines ORDER BY line_id",
            "authorised_prescribers": "SELECT * FROM authorised_prescribers ORDER BY prescriber_code",
        }
        return {
            name: [tuple(row) for row in self.connection.execute(sql).fetchall()]
            for name, sql in tables.items()
        }


def make_harness(seeded: bool = True) -> Harness:
    """Create a fresh in-memory database, optionally loaded with the sample data."""
    connection = connect(":memory:")
    repository = Repository(connection)
    inventory = InventoryService(repository)
    dispensing = DispensingService(repository)
    if seeded:
        load_sample_data(inventory)
    return Harness(connection, repository, inventory, dispensing)
