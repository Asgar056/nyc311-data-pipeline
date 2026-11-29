from src.validate import validate

GOOD = {
    "unique_key": "1",
    "created_date": "2024-01-01T10:00:00.000",
    "closed_date": "2024-01-02T10:00:00.000",
    "agency": "NYPD",
    "agency_name": "New York City Police Department",
    "complaint_type": "Noise",
    "borough": "Brooklyn",
    "latitude": "40.7",
    "longitude": "-73.9",
}


def test_valid_record_is_cleaned():
    row, reason = validate(GOOD)
    assert reason is None
    assert row["borough"] == "BROOKLYN"
    assert row["latitude"] == 40.7


def test_missing_key_rejected():
    _, reason = validate({**GOOD, "unique_key": None})
    assert reason == "missing unique_key"


def test_closed_before_created_rejected():
    _, reason = validate({**GOOD, "closed_date": "2023-12-31T00:00:00.000"})
    assert reason == "closed_date before created_date"


def test_bad_borough_rejected():
    _, reason = validate({**GOOD, "borough": "Atlantis"})
    assert reason.startswith("invalid borough")


def test_coordinates_outside_nyc_rejected():
    _, reason = validate({**GOOD, "latitude": "10", "longitude": "10"})
    assert reason == "coordinates outside NYC"


def test_missing_coordinates_allowed():
    payload = {k: v for k, v in GOOD.items() if k not in ("latitude", "longitude")}
    row, reason = validate(payload)
    assert reason is None and row["latitude"] is None
