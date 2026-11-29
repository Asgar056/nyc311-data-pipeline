"""Bronze payload -> təmiz silver sətri (və ya rədd səbəbi).

Saf funksiyadır (DB-yə toxunmur), ona görə pytest ilə asan test olunur.
"""

from datetime import datetime

VALID_BOROUGHS = {"BRONX", "BROOKLYN", "MANHATTAN", "QUEENS", "STATEN ISLAND", "UNSPECIFIED"}
LAT_RANGE = (40.4, 41.0)  # NYC təxmini sərhədləri
LON_RANGE = (-74.3, -73.6)


def _parse_ts(value):
    # API formatı: 2024-01-01T00:00:00.000
    return datetime.fromisoformat(value.replace("Z", ""))


def validate(payload: dict):
    """Qaytarır: (clean_row, None) və ya (None, reason)."""
    key = payload.get("unique_key")
    if not key:
        return None, "missing unique_key"

    created_raw = payload.get("created_date")
    if not created_raw:
        return None, "missing created_date"
    try:
        created = _parse_ts(created_raw)
    except ValueError:
        return None, f"invalid created_date: {created_raw}"

    closed = None
    if payload.get("closed_date"):
        try:
            closed = _parse_ts(payload["closed_date"])
        except ValueError:
            return None, f"invalid closed_date: {payload['closed_date']}"
        if closed < created:
            return None, "closed_date before created_date"

    agency = (payload.get("agency") or "").strip()
    if not agency:
        return None, "missing agency"

    complaint = (payload.get("complaint_type") or "").strip()
    if not complaint:
        return None, "missing complaint_type"

    borough = (payload.get("borough") or "").strip().upper()
    if borough not in VALID_BOROUGHS:
        return None, f"invalid borough: {payload.get('borough')!r}"

    lat = lon = None
    if payload.get("latitude") not in (None, "") or payload.get("longitude") not in (None, ""):
        try:
            lat = float(payload["latitude"])
            lon = float(payload["longitude"])
        except (KeyError, TypeError, ValueError):
            return None, "invalid latitude/longitude"
        if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
            return None, "coordinates outside NYC"

    return {
        "unique_key": key,
        "created_date": created,
        "closed_date": closed,
        "agency": agency,
        "agency_name": payload.get("agency_name"),
        "complaint_type": complaint,
        "descriptor": payload.get("descriptor"),
        "borough": borough,
        "incident_zip": payload.get("incident_zip"),
        "status": payload.get("status"),
        "latitude": lat,
        "longitude": lon,
    }, None
