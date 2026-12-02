"""
test_architecture.py - Checks that the layers are kept apart (NFR-03, TC-26).

  * The GUI must not talk to the database directly.
  * The GUI must contain no SQL.
  * The domain must not depend on the database or the GUI.

These checks read the source code with the ast module, so they run even when
tkinter is not installed.
"""

import ast
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Patterns that only appear in real SQL statements. They are matched case-sensitively, so
# ordinary UI text such as "Select a prescription" does not trigger them (defect D3, see README).
SQL_PATTERNS = [
    re.compile(r"\bSELECT\b.+\bFROM\b"),
    re.compile(r"\bINSERT\s+INTO\b"),
    re.compile(r"\bUPDATE\b\s+\w+\s+SET\b"),
    re.compile(r"\bDELETE\s+FROM\b"),
    re.compile(r"\bCREATE\s+TABLE\b"),
]


def imported_modules(path: pathlib.Path):
    """Return every module name the file imports (both 'import x' and 'from x import y')."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def string_literals(path: pathlib.Path):
    """Return every string constant in the file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)]


class LayerSeparationTest(unittest.TestCase):

    def test_gui_does_not_import_sqlite_or_repository_or_schema(self):
        forbidden = ("sqlite3", "pharmacy.repository", "pharmacy.schema")
        for module in imported_modules(ROOT / "gui" / "app.py"):
            for banned in forbidden:
                self.assertFalse(
                    module == banned or module.startswith(banned + "."),
                    f"gui/app.py must not import {module}",
                )

    def test_gui_contains_no_sql_text(self):
        for text in string_literals(ROOT / "gui" / "app.py"):
            for pattern in SQL_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"SQL-looking text found in gui/app.py: {text[:40]!r}",
                )

    def test_domain_does_not_depend_on_database_or_gui(self):
        for module in imported_modules(ROOT / "pharmacy" / "domain.py"):
            self.assertNotIn(module, {"sqlite3", "tkinter"})
            self.assertFalse(module.startswith("pharmacy.repository"))
            self.assertFalse(module.startswith("pharmacy.services"))

    def test_only_repository_module_mentions_sqlite_connections(self):
        # Only repository.py and schema.py should use sqlite3 directly.
        allowed = {"repository.py", "schema.py"}
        for path in (ROOT / "pharmacy").glob("*.py"):
            if path.name in allowed:
                continue
            self.assertNotIn("sqlite3", imported_modules(path), f"{path.name} imports sqlite3")


if __name__ == "__main__":
    unittest.main()
