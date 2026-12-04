class BondEngineError(ValueError):
    """Base class for all engine errors."""


class InvalidTermSheetError(BondEngineError):
    """Term sheet fails validation."""


class MaturedBondError(BondEngineError):
    """Settlement is on/after maturity (nothing left to price)."""


class SolverError(BondEngineError):
    """Yield solver could not bracket or converge."""
