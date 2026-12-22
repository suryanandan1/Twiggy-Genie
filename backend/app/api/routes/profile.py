"""/api/profile: read and change the logged-in user's food profile.

There is no user id in the URL: the profile is always the token owner's.
"""

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.errors import ErrorResponse
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services import profile_service

router = APIRouter(prefix="/api/profile", tags=["profile"])

_UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Missing or invalid token"}}


@router.get("", responses=_UNAUTHORIZED)
def get_profile(user: CurrentUser) -> ProfileOut:
    return profile_service.profile_out(user)


@router.patch(
    "",
    responses={
        **_UNAUTHORIZED,
        422: {"model": ErrorResponse, "description": "Invalid or not-allowed change"},
        503: {"model": ErrorResponse, "description": "Restaurant catalogue not loaded"},
    },
)
def update_profile(body: ProfileUpdate, user: CurrentUser, db: DbSession) -> ProfileOut:
    """Change only the fields you send. See ProfileUpdate for the rules."""
    return profile_service.update_profile(db, user, body)
