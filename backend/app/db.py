import os
from sqlalchemy import create_engine, String, JSON, Boolean, false, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
class Base(DeclarativeBase): pass
class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)
    result: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40))
class Provider(Base):
    __tablename__ = "providers"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(20))
    secret: Mapped[str] = mapped_column(String(16000))
    model_ids: Mapped[list] = mapped_column(JSON, default=list)
    supports_sfw: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
class TaskInfo(Base):
    __tablename__ = "task_info"
    task_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    error: Mapped[str] = mapped_column(String(100), default="")
    favorites: Mapped[list] = mapped_column(JSON, default=list)
class TaskDiagnostic(Base):
    __tablename__ = "task_diagnostics"
    task_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    detail: Mapped[dict] = mapped_column(JSON)
def init():
    Base.metadata.create_all(engine)
    # Existing PostgreSQL installations need the new column as well.
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE providers ADD COLUMN IF NOT EXISTS supports_sfw BOOLEAN NOT NULL DEFAULT FALSE"))
