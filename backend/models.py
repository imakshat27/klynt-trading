"""Imports every ORM model so Base.metadata is complete (Alembic, test fixtures)."""

from backend.brokers.paper import models as paper_models  # noqa: F401
from backend.core import models as core_models  # noqa: F401
from backend.core.database import Base

metadata = Base.metadata
