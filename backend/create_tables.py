
from app.database import Base, engine

# Import all database models
from app.models import Restaurant, Dish, User, UserProfile

# Create tables in PostgreSQL
Base.metadata.create_all(bind=engine)

print("Database tables created successfully!")

print("\nAvailable tables:")
for table_name in Base.metadata.tables.keys():
    print("-", table_name)
