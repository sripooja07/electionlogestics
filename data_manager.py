from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "Station",
    "Area",
    "Registered Voters",
    "Available Staff",
    "Available Booths",
    "Distance from Depot (km)",
]

SAMPLE_DATA = {
    "Station": ["AP-PS-001", "AP-PS-002", "AP-PS-003", "AP-PS-004", "AP-PS-005"],
    "Area": ["Visakhapatnam", "Vijayawada", "Tirupati", "Kurnool", "Rajahmundry"],
    "Registered Voters": [850, 1200, 670, 980, 1450],
    "Available Staff": [8, 9, 5, 7, 10],
    "Available Booths": [3, 4, 2, 3, 5],
    "Distance from Depot (km)": [4.2, 8.5, 3.1, 6.7, 5.0],
}

AREA_COORDINATES = {
    "Visakhapatnam": (17.6868, 83.2185),
    "Vijayawada": (16.5062, 80.6480),
    "Tirupati": (13.6288, 79.4192),
    "Kurnool": (15.8281, 78.0373),
    "Rajahmundry": (17.0005, 81.8040),
}


def load_dataset(uploaded_file, default_path: Path):
    """Load uploaded CSV, project CSV, or built-in sample data; validate it."""
    if uploaded_file is not None:
        df = pd.read_csv(uploaded_file)
        source = "Uploaded CSV"
    elif default_path.exists():
        df = pd.read_csv(default_path)
        source = "Project demo CSV"
    else:
        df = pd.DataFrame(SAMPLE_DATA)
        source = "Built-in sample data"

    missing = [column for column in REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError("Missing required CSV columns: " + ", ".join(missing))
    if df.empty:
        raise ValueError("The selected dataset has no rows.")

    keep_columns = REQUIRED_COLUMNS + [
        col for col in ["Latitude", "Longitude"] if col in df.columns
    ]
    df = df[keep_columns].copy()

    numeric_columns = [
        "Registered Voters",
        "Available Staff",
        "Available Booths",
        "Distance from Depot (km)",
    ]
    for column in numeric_columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    if df[REQUIRED_COLUMNS].isna().any().any():
        raise ValueError("Required columns contain blank or invalid values.")

    if (df[["Registered Voters", "Available Staff", "Available Booths"]] < 0).any().any():
        raise ValueError("Voter, staff, and booth values cannot be negative.")
    if (df["Distance from Depot (km)"] < 0).any():
        raise ValueError("Depot distances cannot be negative.")

    has_coordinates = "Latitude" in df.columns and "Longitude" in df.columns
    if has_coordinates:
        df["Latitude"] = pd.to_numeric(df["Latitude"], errors="coerce")
        df["Longitude"] = pd.to_numeric(df["Longitude"], errors="coerce")
    else:
        df["Latitude"] = df["Area"].astype(str).map(
            lambda area: AREA_COORDINATES.get(area, (None, None))[0]
        )
        df["Longitude"] = df["Area"].astype(str).map(
            lambda area: AREA_COORDINATES.get(area, (None, None))[1]
        )

    bad_lat = df["Latitude"].notna() & ~df["Latitude"].between(-90, 90)
    bad_lon = df["Longitude"].notna() & ~df["Longitude"].between(-180, 180)
    if bad_lat.any() or bad_lon.any():
        raise ValueError("Latitude must be -90..90 and longitude -180..180.")

    return df, source
