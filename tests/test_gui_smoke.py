"""
test_gui_smoke.py - Smoke tests for the tkinter window (Milestone 3).

These tests need tkinter and a display. On a machine without them they are
skipped, not failed. On Linux, run them under a virtual display:
    xvfb-run -a python -m unittest tests.test_gui_smoke
"""

import unittest
from unittest import mock

from tests.support import make_harness

try:
    import tkinter

    _probe = tkinter.Tk()
    _probe.destroy()
    DISPLAY_AVAILABLE = True
except Exception:  # tkinter missing, or no display
    DISPLAY_AVAILABLE = False


@unittest.skipUnless(DISPLAY_AVAILABLE, "tkinter with a display is required for GUI tests")
class PharmacyWindowTest(unittest.TestCase):

    def setUp(self):
        from gui.app import PharmacyApp

        self.harness = make_harness()
        self.app = PharmacyApp(self.harness.inventory, self.harness.dispensing)
        self.app.update_idletasks()

    def tearDown(self):
        self.app.destroy()

    def test_all_ten_screens_are_created(self):
        self.assertEqual(len(self.app.screens), 10)

    def test_dashboard_shows_and_refreshes_branch_stock(self):
        from gui.app import DashboardScreen

        dashboard = next(s for s in self.app.screens if isinstance(s, DashboardScreen))
        mbale_id = self.harness.branch_id("Mbale Campus")
        dashboard.refresh()

        self.assertEqual(len(dashboard.table.get_children()), 15)
        row = next(
            dashboard.table.item(item, "values")
            for item in dashboard.table.get_children()
            if dashboard.table.item(item, "values")[0:2] == ("Mbale Campus", "DIAZ5")
        )
        self.assertEqual(row[3:], ("0", "5", "Out of stock"))

        self.harness.inventory.receive_stock("DIAZ5", mbale_id, 7)
        dashboard.refresh()
        row = next(
            dashboard.table.item(item, "values")
            for item in dashboard.table.get_children()
            if dashboard.table.item(item, "values")[0:2] == ("Mbale Campus", "DIAZ5")
        )
        self.assertEqual(row[3:], ("7", "5", "In stock"))

    def test_rejected_action_shows_one_error_dialog_and_changes_nothing(self):
        # Register a medicine with an invalid price through the Register Medicine screen.
        from gui.app import RegisterMedicineScreen

        screen = next(s for s in self.app.screens if isinstance(s, RegisterMedicineScreen))
        screen.code_entry.insert(0, "TEST1")
        screen.name_entry.insert(0, "Test medicine")
        screen.price_entry.insert(0, "0")
        before = self.harness.snapshot()

        with mock.patch("gui.app.messagebox.showerror") as error_dialog:
            screen.save()

        error_dialog.assert_called_once()
        self.assertIn("Unit price must be a number greater than zero.", error_dialog.call_args.args[1])
        self.assertEqual(self.harness.snapshot(), before)

    def test_valid_registration_updates_the_table(self):
        from gui.app import RegisterMedicineScreen

        screen = next(s for s in self.app.screens if isinstance(s, RegisterMedicineScreen))
        screen.code_entry.insert(0, "vitc500")
        screen.name_entry.insert(0, "Vitamin C 500mg")
        screen.price_entry.insert(0, "300")
        screen.save()
        self.assertIn("VITC500", screen.table.get_children())


if __name__ == "__main__":
    unittest.main()
