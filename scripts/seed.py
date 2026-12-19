"""Load sample projects into the database.

Usage:
    python -m scripts.seed
"""

from datetime import date

from src.db.session import SessionLocal, init_db
from src.project.exceptions import ProjectAlreadyExistsError
from src.project.models import ProjectPriority, ProjectStatus
from src.project.schemas import ProjectCreate
from src.project.services import ProjectService

SAMPLE_PROJECTS = [
    ProjectCreate(
        name="Mobile Money App",
        owner="Aline",
        status=ProjectStatus.IN_PROGRESS,
        priority=ProjectPriority.HIGH,
        progress=60,
        deadline=date(2026, 11, 30),
        description="Mobile payments app for small merchants.",
    ),
    ProjectCreate(
        name="Website Redesign",
        owner="Eric",
        status=ProjectStatus.PLANNED,
        priority=ProjectPriority.MEDIUM,
        deadline=date(2026, 12, 28),
        description="New marketing website and brand refresh.",
    ),
    ProjectCreate(
        name="Data Warehouse",
        owner="Aline",
        status=ProjectStatus.COMPLETED,
        priority=ProjectPriority.LOW,
        progress=100,
        deadline=date(2026, 10, 1),
        description="Central reporting database.",
    ),
    ProjectCreate(
        name="Customer Support Chatbot",
        owner="Grace",
        status=ProjectStatus.ON_HOLD,
        priority=ProjectPriority.MEDIUM,
        progress=25,
        deadline=date(2027, 3, 15),
        description="AI assistant for support tickets.",
    ),
]


def main() -> None:
    init_db()
    with SessionLocal() as db:
        service = ProjectService(db)
        for project in SAMPLE_PROJECTS:
            try:
                service.create(project)
                print(f"  + {project.name}")
            except ProjectAlreadyExistsError:
                print(f"  = {project.name} (already exists)")


if __name__ == "__main__":
    main()
