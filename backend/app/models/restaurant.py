
from sqlalchemy import Column, String, Float, Boolean, Integer

from app.database import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    # Unique restaurant ID from the provided dataset
    id = Column(String(10), primary_key=True, index=True)

    name = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    cuisine = Column(String(100), nullable=False)

    description = Column(String, nullable=True)

    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)

    rating = Column(Float, nullable=True)

    open_hours = Column(String(255), nullable=True)
    is_open = Column(Boolean, nullable=False, default=True)

    price_band = Column(Integer, nullable=True)
