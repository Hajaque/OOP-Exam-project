"""
seed.py - Fictional sample data for demonstrations and tests.

Privacy (exam section 6): every identifier here is invented. There are no real
patients or real prescribers. The prescriber codes DR-001 and DR-014 are
entries on a simulated allow-list.

The data is fixed, so every run produces the same results. The test checklist
(TEST_CHECKLIST.md) refers to these exact quantities.
"""

from __future__ import annotations

from .services import InventoryService

SAMPLE_BRANCHES = ["Main Campus", "Kampala Campus", "Mbale Campus"]

# (code, name, unit price, reorder level, controlled?)
SAMPLE_MEDICINES = [
    ("PARA500", "Paracetamol 500mg", "200.00", 20, False),
    ("AMOX250", "Amoxicillin 250mg capsules", "850.00", 15, False),
    ("ORS001", "Oral rehydration salts sachet", "1200.00", 10, False),
    ("MORPH10", "Morphine 10mg injection", "1500.00", 5, True),
    ("DIAZ5", "Diazepam 5mg tablets", "900.00", 5, True),
]

# Simulated allow-list of prescriber codes permitted to dispense controlled medicines.
SAMPLE_PRESCRIBERS = ["DR-001", "DR-014"]

# (medicine code, branch name) -> quantity received.
# Values are chosen so that some items are low, some are exactly at the reorder level,
# and one is above it, which lets the tests check each rule.
SAMPLE_STOCK = {
    ("PARA500", "Main Campus"): 100,
    ("AMOX250", "Main Campus"): 12,     # 12 <= 15, so low stock
    ("ORS001", "Main Campus"): 10,      # 10 == 10, so low stock (at the reorder level)
    ("MORPH10", "Main Campus"): 20,
    ("DIAZ5", "Main Campus"): 6,        # 6 > 5, so not low
    ("PARA500", "Kampala Campus"): 30,
    ("AMOX250", "Kampala Campus"): 40,
    ("ORS001", "Kampala Campus"): 25,
    ("PARA500", "Mbale Campus"): 8,     # 8 <= 20, so low stock
    ("AMOX250", "Mbale Campus"): 15,    # 15 == 15, so low stock
    ("MORPH10", "Mbale Campus"): 5,     # 5 == 5, so low stock
    # DIAZ5 is not stocked at Mbale. This tests that a missing row is not listed as low stock (A13).
}


def load_sample_data(inventory: InventoryService) -> bool:
    """
    Load the sample data if the database has no medicines yet.

    Returns True when data was loaded, and False when the database already had data.
    Data is added through the service layer, so the same validation applies as
    for user input.
    """
    if inventory.list_medicines():
        return False

    for name in SAMPLE_BRANCHES:
        inventory.create_branch(name)

    for code, name, price, reorder, controlled in SAMPLE_MEDICINES:
        inventory.register_medicine(code, name, price, reorder, controlled=controlled)

    for prescriber in SAMPLE_PRESCRIBERS:
        inventory.add_prescriber(prescriber)

    # Map branch names to their new ids, then receive the stock.
    branch_ids = {branch.name: branch.branch_id for branch in inventory.list_branches()}
    for (code, branch_name), quantity in SAMPLE_STOCK.items():
        inventory.receive_stock(code, branch_ids[branch_name], quantity)

    return True
