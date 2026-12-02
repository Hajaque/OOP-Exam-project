"""
exceptions.py - Domain exception hierarchy (Milestone 1, Section 5.3, Figure 3.3).

Every business-rule failure raises one of these classes. The GUI only needs to
catch PharmacyError once, and the user sees the message text, so no SQLite
details ever reach the screen.

    PharmacyError
    |-- ValidationError
    |   |-- DuplicateCodeError
    |   `-- InvalidPriceError
    |-- NotFoundError
    |-- InsufficientStockError
    |-- UnauthorisedPrescriberError
    `-- InvalidStatusTransitionError
"""


class PharmacyError(Exception):
    """Base class for all domain errors. The GUI catches this one type."""


class ValidationError(PharmacyError):
    """Input breaks a domain rule, for example a blank field or a bad quantity."""


class DuplicateCodeError(ValidationError):
    """A medicine code or a branch name already exists."""


class InvalidPriceError(ValidationError):
    """A unit price is zero, negative or not a number."""


class NotFoundError(PharmacyError):
    """A referenced medicine, branch, prescription or prescriber does not exist."""


class InsufficientStockError(PharmacyError):
    """The requested quantity is more than the branch currently holds."""


class UnauthorisedPrescriberError(PharmacyError):
    """A controlled medicine was requested by a prescriber not on the allow-list."""


class InvalidStatusTransitionError(PharmacyError):
    """The prescription is in a state that does not allow the requested action."""
