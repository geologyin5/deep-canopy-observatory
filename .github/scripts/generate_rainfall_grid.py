
import csv
import json
import math
from pathlib import Path
from datetime import date

root = Path("data/regional")

# Find the most recent annual rainfall archive
files = sorted(root.glob("rainfall_????.csv"))
if not files:
    raise FileNotFoundError("No rainfall archive found")

with files[-1].open(newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

# Select the latest available observation date
latest_date = max(date.fromisoformat(r["date"]) for r in rows)
latest_rows = [
    r for r in rows
    if r["date"] == latest_date.isoformat()
]

# Verify that all 80 monitoring locations are present
expected = {
    (y / 4, x / 4)
    for y in range(-15, -7)
    for x in range(-247, -237)
}

centers = {
    (float(r["latitude"]), float(r["longitude"]))
    for r in latest_rows
}

if len(latest_rows) != 80 or centers != expected:
    raise ValueError("Incomplete rainfall grid")

features = []

for row in latest_rows:
    lat = float(row["latitude"])
    lon = float(row["longitude"])
    rainfall = float(row["precipitation_mm"])

    if not math.isfinite(rainfall) or rainfall < 0:
        raise ValueError("Invalid rainfall measurement")

    # Construct a 0.25-degree polygon
    half = 0.125

    west = lon - half
    east = lon + half
    south = lat - half
    north = lat + half

    polygon = [
        [west, south],
        [east, south],
        [east, north],
        [west, north],
        [west, south]
    ]

    features.append({
        "type": "Feature",
        "geometry": {
            "type": "Polygon",
            "coordinates": [polygon]
        },
        "properties": {
            "date": row["date"],
            "site_id": row["site_id"],
            "latitude": lat,
            "longitude": lon,
            "precipitation_mm": rainfall,
            "source": row["source"]
        }
    })

geojson = {
    "type": "FeatureCollection",
    "features": features
}

output = root / "rainfall_latest.geojson"

with output.open("w", encoding="utf-8") as f:
    json.dump(geojson, f, separators=(",", ":"))

print(f"Generated {len(features)} rainfall polygons")
print(f"Observation date: {latest_date}")
print(f"Saved to {output}")
