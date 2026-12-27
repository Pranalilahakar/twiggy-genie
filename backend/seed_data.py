
import json
from pathlib import Path

from app.database import SessionLocal
from app.models import Restaurant, Dish


# Prefer the dataset packaged under the backend project root, falling back to
# the repository copy for existing local checkouts.
BACKEND_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = BACKEND_ROOT.parent
PACKAGED_DATA_FOLDER = BACKEND_ROOT / "data" / "raw" / "twiggy_genie_v1"
REPOSITORY_DATA_FOLDER = REPOSITORY_ROOT / "data" / "raw" / "twiggy_genie_v1"
DATA_FOLDER = (
    PACKAGED_DATA_FOLDER
    if PACKAGED_DATA_FOLDER.is_dir()
    else REPOSITORY_DATA_FOLDER
)


# Read JSON files
with open(DATA_FOLDER / "restaurants.json", "r", encoding="utf-8") as file:
    restaurants_data = json.load(file)

with open(DATA_FOLDER / "dishes.json", "r", encoding="utf-8") as file:
    dishes_data = json.load(file)


# Create database session
db = SessionLocal()

try:
    # Insert or update restaurants
    for restaurant in restaurants_data:
        db.merge(Restaurant(**restaurant))

    db.commit()
    print("Restaurants imported successfully!")

    # Insert or update dishes
    for dish in dishes_data:
        db.merge(Dish(**dish))

    db.commit()
    print("Dishes imported successfully!")

    # Verify database records
    restaurant_count = db.query(Restaurant).count()
    dish_count = db.query(Dish).count()

    print("\nDATABASE IMPORT SUMMARY")
    print("-----------------------")
    print("Restaurants:", restaurant_count)
    print("Dishes:", dish_count)

except Exception as error:
    db.rollback()
    print("Import failed:", error)
    raise

finally:
    db.close()
