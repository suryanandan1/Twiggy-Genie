"""Request and response models for GET/PATCH /api/profile.

Every model sets ``extra="forbid"``: an unknown field is an error, not
silently ignored. That is how "user_id", "email" or "account_type" smuggled
into a profile update are rejected (the user is always taken from the token).
"""

import math
import re
from datetime import datetime
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.domain.dietary import Diet
from app.domain.geography import City
from app.models.enums import AddressLocationSource
from app.schemas.fields import (
    AllergensIn,
    BudgetIn,
    CityIn,
    DietIn,
    NameIn,
    reject_control_characters,
)

_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")  # Indian PIN: 6 digits, never starting with 0

AddressText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(reject_control_characters),
]
AddressLabel = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
    AfterValidator(reject_control_characters),
]


class AddressIn(BaseModel):
    """A delivery address. Coordinates are optional: without them the city's
    reference point is used (policy P05) and marked as such."""

    model_config = ConfigDict(extra="forbid")

    label: AddressLabel = "Home"
    line1: AddressText
    line2: AddressText | None = None
    pincode: str | None = Field(default=None, examples=["560001"])
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("pincode")
    @classmethod
    def _pincode(cls, value: str | None) -> str | None:
        if value is not None and not _PINCODE_RE.fullmatch(value.strip()):
            raise ValueError("must be a 6-digit Indian PIN code")
        return value.strip() if value is not None else None

    @field_validator("lat", "lng")
    @classmethod
    def _finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("must be a finite number")
        return value

    @model_validator(mode="after")
    def _both_coordinates_or_none(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


class ProfileUpdate(BaseModel):
    """PATCH /api/profile. Only the fields you send change.

    Sending ``null`` clears a field (``"default_budget": null`` removes the
    budget; ``"address": null`` resets the address to the city's reference
    point). ``allergens`` replaces the whole list; ``[]`` clears it.
    """

    model_config = ConfigDict(extra="forbid")

    name: NameIn | None = None
    diet: DietIn | None = None
    allergens: AllergensIn | None = None
    city: CityIn | None = None
    default_budget: BudgetIn | None = Field(default=None, description="Rupees, e.g. 500")
    address: AddressIn | None = None

    @model_validator(mode="after")
    def _required_fields_are_not_cleared(self) -> Self:
        # name, diet, allergens and city cannot be "unset" once set; send a
        # new value instead. (Budget and address may be cleared.)
        for name in ("name", "diet", "allergens", "city"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        return self


class AddressOut(BaseModel):
    label: str
    line1: str
    line2: str | None
    pincode: str | None
    city: City
    lat: float
    lng: float
    location_source: AddressLocationSource


class ProfileOut(BaseModel):
    name: str | None
    diet: Diet | None
    # Canonical allergens that the menu data can check, sorted.
    allergens: list[str]
    # Real allergies the menu data cannot check (fish, sesame, ...): no dish
    # is ever confirmed safe for them (policy P12).
    untracked_allergens: list[str]
    city: City | None
    # Rupees as a JSON number (e.g. 499.5) for display; the exact value is
    # default_budget_paise.
    default_budget: float | None
    default_budget_paise: int | None
    delivery_address: AddressOut | None
    updated_at: datetime
