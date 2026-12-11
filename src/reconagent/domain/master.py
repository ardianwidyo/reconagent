"""Fictional Nusa Fuel master data."""

from decimal import Decimal

from pydantic import Field

from reconagent.domain.base import Amount, Frozen


class Outlet(Frozen):
    outlet_code: str = Field(pattern=r"^NF-\d{3}$")
    legacy_code: str | None = None
    name: str = Field(min_length=1)
    region: str = Field(min_length=1)


class Product(Frozen):
    product_code: str = Field(pattern=r"^(N90|N92|NDSL)$")
    name: str = Field(min_length=1)
    price_per_liter: Amount = Field(gt=Decimal(0))
