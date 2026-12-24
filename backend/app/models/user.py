
import uuid

from sqlalchemy import (
    Column,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Numeric,
    JSON,
    Uuid,
    CheckConstraint,
    func
)

from app.database import Base


class User(Base):
    __tablename__ = "users"

    # Unique ID for every user
    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Authentication details
    email = Column(String(255), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=True)
    token_hash = Column(String(255), unique=True, nullable=False, index=True)

    is_active = Column(Boolean, default=True, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    # One profile belongs to one user
    user_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True
    )

    diet = Column(String(20), nullable=False)

    allergens = Column(JSON, nullable=False, default=list)

    city = Column(String(100), nullable=False)

    budget = Column(Numeric(10, 2), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="check_valid_diet"
        ),
    )
