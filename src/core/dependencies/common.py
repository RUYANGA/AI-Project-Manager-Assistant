"""Dependencies shared by every module: settings and the database session."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from src.core.config import Settings, get_settings
from src.db.session import get_db

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbSession = Annotated[Session, Depends(get_db)]
