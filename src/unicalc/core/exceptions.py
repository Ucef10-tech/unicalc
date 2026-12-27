"""Shared exception types for Unicalc."""


class UnicalcError(Exception):
    """Base class for all user-facing Unicalc errors."""


class ParseError(UnicalcError):
    """The expression could not be parsed."""


class UnsafeExpressionError(ParseError):
    """The expression uses constructs outside the whitelist (sandbox)."""


class ComputationTimeout(UnicalcError):
    """A computation exceeded its allotted time budget."""


class EngineUnavailable(UnicalcError):
    """An optional external engine (Octave, Sage, tiemu, tilp) is absent."""

    def __init__(self, engine: str, hint: str = "") -> None:
        self.engine = engine
        self.hint = hint
        msg = f"Engine '{engine}' is not available on this system."
        if hint:
            msg += f" {hint}"
        super().__init__(msg)
