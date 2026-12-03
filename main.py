"""
main.py - Start the pharmacy desktop application.

Usage (from the project root):
    python main.py                 open data/pharmacy.db, loading sample data on first run
    python main.py --fresh         delete the database first, then start with sample data
    python main.py --db other.db   use a different database file
"""

import argparse
import os
import sys
from pathlib import Path

from pharmacy.repository import Repository, connect
from pharmacy.seed import load_sample_data
from pharmacy.services import DispensingService, InventoryService

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "pharmacy.db"


def parse_args(argv):
    """Read the command-line options."""
    parser = argparse.ArgumentParser(description="Campus pharmacy desktop application")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="path to the SQLite database file")
    parser.add_argument("--fresh", action="store_true", help="delete the database before starting")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    """Create the services, load sample data if the database is empty, and open the window."""
    args = parse_args(sys.argv[1:] if argv is None else argv)

    # Import the GUI here so that the core layers can be used without tkinter installed.
    from gui.app import PharmacyApp

    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.fresh and db_path.exists():
        os.remove(db_path)

    connection = connect(str(db_path))
    try:
        repository = Repository(connection)
        inventory = InventoryService(repository)
        dispensing = DispensingService(repository)

        if load_sample_data(inventory):
            print(f"Sample data loaded into {db_path}")

        app = PharmacyApp(inventory, dispensing)
        app.mainloop()
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
