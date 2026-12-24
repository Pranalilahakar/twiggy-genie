
import json
from pathlib import Path

# Dataset folder
data_folder = Path("data/raw/twiggy_genie_v1")

# Read JSON files
with open(data_folder / "restaurants.json", "r", encoding="utf-8") as file:
    restaurants = json.load(file)

with open(data_folder / "dishes.json", "r", encoding="utf-8") as file:
    dishes = json.load(file)

with open(data_folder / "intents.json", "r", encoding="utf-8") as file:
    intents = json.load(file)


# Display record counts
print("DATASET RECORD COUNTS")
print("---------------------")
print("Restaurants:", len(restaurants))
print("Dishes:", len(dishes))
print("Intents:", len(intents))


# Verify original IDs
print("\nORIGINAL DATASET IDs")
print("--------------------")
print("First restaurant:", restaurants[0]["id"])
print("Last restaurant:", restaurants[-1]["id"])
print("First dish:", dishes[0]["id"])
print("Last dish:", dishes[-1]["id"])

