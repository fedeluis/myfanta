"""Presentation helpers shared by the UI modules."""

import math


def format_credits(value: float | int) -> str:
    amount = float(value)
    nearest_integer = round(amount)
    if math.isclose(amount, nearest_integer, abs_tol=1e-9):
        return str(int(nearest_integer))
    return f"{amount:.2f}".rstrip("0").rstrip(".")
