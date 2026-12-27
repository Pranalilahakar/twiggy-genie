import uuid

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String, UniqueConstraint, Uuid, func

from app.database import Base


class GenieSession(Base):
    __tablename__ = "genie_sessions"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_id = Column(String(128), nullable=False)
    history = Column(JSON, nullable=False, default=list)
    shown_preview_id = Column(String(64), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "session_id",
            name="uq_genie_sessions_user_session",
        ),
    )
