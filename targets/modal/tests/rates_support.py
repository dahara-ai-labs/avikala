"""Modal's rates as `modal billing rates --json` gave them on 2026-12-27, in
dollars an hour: the keys the guard reads, and no other."""

from decimal import Decimal

RATES = {
    "cpu_hour_cost": Decimal("0.04730"),
    "mem_gib_hour_cost": Decimal("0.00800"),
    "gpu_hour_cost_l4": Decimal("0.74000"),
}


def rates() -> dict[str, Decimal]:
    """A stand-in for the read of them."""
    return dict(RATES)
