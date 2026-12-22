"""POST /api/eval/token: the evaluation harness contract (AGENTS.md section 7).

Input example::

    {"diet": "veg", "allergens": ["peanuts"], "city": "Gurugram", "budget": 500}

Output: exactly ``{"token": "..."}``.

``budget`` may be omitted or ``null`` (39 of the 40 official sample intents
send ``null``). ``allergens`` may be omitted (= none). Unknown fields are
rejected rather than ignored (D-033): a typo such as ``"allergies"`` must not
silently create a user with no allergens.
"""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.fields import AllergensIn, BudgetIn, CityIn, DietIn


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {"diet": "veg", "allergens": ["peanuts"], "city": "Gurugram", "budget": 500}
            ]
        },
    )

    diet: DietIn
    allergens: AllergensIn = Field(default_factory=list)
    city: CityIn
    budget: BudgetIn | None = Field(default=None, description="Rupees; null means no budget")


class EvalTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
