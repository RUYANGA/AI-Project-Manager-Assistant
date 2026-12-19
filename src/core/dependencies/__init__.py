"""Dependencies shared by every module."""

from src.core.dependencies.common import DbSession, SettingsDep

__all__ = [
    "DbSession",
    "SettingsDep",
]
