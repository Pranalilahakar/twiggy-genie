
from sqlalchemy import Column, String, Integer, Float, Boolean, ForeignKey, Numeric, JSON

from app.database import Base


class Dish(Base):
    __tablename__ = "dishes"

    # Unique dish ID from the provided dataset
    id = Column(String(10), primary_key=True, index=True)

    restaurant_id = Column(
        String(10),
        ForeignKey("restaurants.id"),
        nullable=False,
        index=True
    )

    name = Column(String(255), nullable=False)

    veg_type = Column(String(20), nullable=False)
    jain_friendly = Column(Boolean, nullable=False, default=False)

    spice_level = Column(Integer, nullable=True)

    # Store allergens as a JSON list
    allergens = Column(JSON, nullable=False, default=list)

    price = Column(Numeric(10, 2), nullable=False)
    prep_minutes = Column(Integer, nullable=False)

    rating = Column(Float, nullable=True)
