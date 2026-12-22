"""Request and response models for /api/auth/*."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.models.enums import AccountType
from app.schemas.fields import (
    AllergensIn,
    BudgetIn,
    CityIn,
    DietIn,
    EmailIn,
    NameIn,
    PasswordIn,
)
from app.schemas.profile import AddressIn

# A few passwords that appear at the top of every breach list. Not a full
# breach check (that needs a large list or an external service), just the
# most obvious ones.
COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "12345678",
        "123456789",
        "1234567890",
        "qwertyuiop",
        "qwerty123",
        "11111111",
        "iloveyou",
        "abcd1234",
        "admin123",
        "welcome1",
        "letmein123",
        "passw0rd",
        "twiggygenie",
    }
)


class RegisterRequest(BaseModel):
    """Name, email and password are required; profile details are optional
    and can be completed later with PATCH /api/profile."""

    model_config = ConfigDict(extra="forbid")

    name: NameIn
    email: EmailIn
    password: PasswordIn = Field(description="8 to 128 characters")
    diet: DietIn | None = None
    allergens: AllergensIn = Field(default_factory=list)
    city: CityIn | None = None
    default_budget: BudgetIn | None = Field(default=None, description="Rupees, e.g. 500")
    address: AddressIn | None = None

    @field_validator("password")
    @classmethod
    def _password_is_not_trivial(cls, password: str, info: ValidationInfo) -> str:
        lowered = password.lower()
        if lowered in COMMON_PASSWORDS or len(set(password)) < 4:
            raise ValueError("is too easy to guess; choose a longer, less common one")
        # "email" is declared before "password", so it is already validated
        # here (it is missing only if the email itself was invalid).
        email = info.data.get("email")
        local_part = email.split("@", 1)[0] if email else ""
        if len(local_part) >= 4 and local_part in lowered:
            raise ValueError("must not contain your email address")
        return password

    @model_validator(mode="after")
    def _address_needs_city(self) -> Self:
        if self.address is not None and self.city is None:
            raise ValueError("an address needs a city")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Looser than registration on purpose: a login form must not reveal the
    # password rules, and a wrong value simply fails as "invalid credentials".
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class AccountOut(BaseModel):
    id: uuid.UUID
    account_type: AccountType
    email: str | None
    name: str | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - not a password
    expires_in: int = Field(description="Seconds until the token expires")
    user: AccountOut
