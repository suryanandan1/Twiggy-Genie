"""Reusable FastAPI dependencies.

Usage in a route::

    @router.get("/things")
    def list_things(db: DbSession) -> list[Thing]: ...
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db_session

DbSession = Annotated[Session, Depends(get_db_session)]
