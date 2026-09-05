"""Conservative integer provider bounds for MS run reservations.

These are operator-supplied tariff snapshots, never live prices embedded in
prompts. Wallet billing remains per-item; a micro-USD run reservation is a
separate production safety limit and does not debit or hold user credits.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


class UnpricedRoute(ValueError):
    pass


def _integer(value: int, name: str, *, positive: bool = False) -> int:
    if type(value) is not int or value < (1 if positive else 0):
        raise UnpricedRoute(f"{name} must be a {'positive' if positive else 'nonnegative'} integer")
    # Match Postgres bigint; refuse before RPC rather than truncate a bound.
    if value > 9_223_372_036_854_775_807:
        raise UnpricedRoute(f"{name} exceeds the supported integer range")
    return value


@dataclass(frozen=True)
class Meter:
    name: str
    micro_usd_per_unit: int
    units_per_price: int = 1

    def bound(self, quantity: int) -> int:
        price = _integer(self.micro_usd_per_unit, self.name + ' price')
        denominator = _integer(self.units_per_price, self.name + ' denominator', positive=True)
        amount = _integer(quantity, self.name + ' quantity')
        return _integer((amount * price + denominator - 1) // denominator, self.name + ' bound')


@dataclass(frozen=True)
class TariffSnapshot:
    revision: str
    provider: str
    model: str
    operation: str
    recorded_at: str
    meters: tuple[Meter, ...]
    fixed_micro_usd: int = 0
    surcharge_basis_points: int = 0
    fees_and_taxes_included: bool = False
    additional_max_micro_usd: int | None = None

    def maximum_charge(self, maximum_quantities: Mapping[str, int]) -> int:
        """Require a bound for every billable dimension, including input tokens.

        An omitted fee allowance is not interpreted as zero. Every meter rounds
        upward independently, so fractional input/output costs never under-hold.
        Unknown dimensions fail instead of disappearing from the estimate.
        """
        if any(not isinstance(v, str) or not v.strip() for v in (
            self.revision, self.provider, self.model, self.operation, self.recorded_at
        )):
            raise UnpricedRoute('A complete identified tariff snapshot is required')
        names = [meter.name for meter in self.meters]
        if not names or any(not isinstance(name, str) or not name.strip() for name in names) or len(names) != len(set(names)):
            raise UnpricedRoute('Explicit unique billing meters are required, including for a free route')
        if set(maximum_quantities) != set(names):
            raise UnpricedRoute('Every billed dimension must have an explicit maximum; unknown dimensions are rejected')
        if type(self.fees_and_taxes_included) is not bool:
            raise UnpricedRoute('Fee inclusion must be explicit')
        if not self.fees_and_taxes_included and self.additional_max_micro_usd is None:
            raise UnpricedRoute('Unbounded taxes or fees disable strict-cap dispatch')
        amount = _integer(self.fixed_micro_usd, 'fixed charge')
        amount += sum(meter.bound(maximum_quantities[meter.name]) for meter in self.meters)
        surcharge = _integer(self.surcharge_basis_points, 'surcharge')
        amount += (amount * surcharge + 9999) // 10000
        amount += _integer(self.additional_max_micro_usd if self.additional_max_micro_usd is not None else 0, 'additional charge')
        return _integer(amount, 'maximum charge')

    def reservation_snapshot(self, maximum_quantities: Mapping[str, int]) -> dict:
        maximum = self.maximum_charge(maximum_quantities)
        return {
            'revision': self.revision, 'provider': self.provider, 'model': self.model,
            'operation': self.operation, 'recorded_at': self.recorded_at,
            'fixed_micro_usd': self.fixed_micro_usd,
            'surcharge_basis_points': self.surcharge_basis_points,
            'fees_and_taxes_included': self.fees_and_taxes_included,
            'additional_max_micro_usd': self.additional_max_micro_usd,
            'meters': [{'name': meter.name, 'micro_usd_per_unit': meter.micro_usd_per_unit,
                        'units_per_price': meter.units_per_price,
                        'maximum_quantity': maximum_quantities[meter.name]} for meter in self.meters],
            'maximum_micro_usd': maximum,
        }
