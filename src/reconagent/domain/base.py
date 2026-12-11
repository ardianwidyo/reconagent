"""Shared immutable model base and Decimal serialisation."""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer

# Decimals travel as plain strings so no precision is lost (data-model.md section 4).
Amount = Annotated[
    Decimal, PlainSerializer(lambda v: format(v, "f"), return_type=str, when_used="json")
]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
