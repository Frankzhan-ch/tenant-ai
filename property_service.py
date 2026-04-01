import os
import re
import sqlite3
from math import asin, cos, radians, sin, sqrt

from config import PROPERTY_DB_PATH, SINGAPORE_LOCATIONS
from utils import parse_budget, parse_room_type


def check_database_exists() -> bool:
    return os.path.exists(PROPERTY_DB_PATH)


def get_property_by_id(property_id):
    if not check_database_exists():
        return None
    try:
        conn = sqlite3.connect(PROPERTY_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, name, neighbourhood_group, neighbourhood,
                   latitude, longitude, room_type, price,
                   number_of_reviews, host_name, minimum_nights
            FROM properties
            WHERE id = ?
            """,
            (property_id,),
        )
        result = cursor.fetchone()
        conn.close()
        return result
    except Exception:
        return None


def get_host_info(host_name):
    if not check_database_exists():
        return None
    try:
        conn = sqlite3.connect(PROPERTY_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                COUNT(*) as total_listings,
                AVG(number_of_reviews) as avg_reviews,
                AVG(price) as avg_price,
                MIN(price) as min_price,
                MAX(price) as max_price,
                GROUP_CONCAT(DISTINCT room_type) as room_types
            FROM properties
            WHERE host_name = ?
            GROUP BY host_name
            """,
            (host_name,),
        )
        result = cursor.fetchone()
        conn.close()
        if result:
            return {
                "name": host_name,
                "total_listings": result[0],
                "avg_reviews": round(result[1], 1) if result[1] else 0,
                "avg_price": round(result[2], 2) if result[2] else 0,
                "min_price": round(result[3], 2) if result[3] else 0,
                "max_price": round(result[4], 2) if result[4] else 0,
                "room_types": result[5] if result[5] else "N/A",
            }
        return None
    except Exception:
        return None


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    c = 2 * asin(sqrt(a))
    return 6371 * c


def geocode_location(location_str: str) -> tuple:
    location_lower = location_str.lower().strip()
    if location_lower in SINGAPORE_LOCATIONS:
        return SINGAPORE_LOCATIONS[location_lower]
    best_match = None
    best_match_len = 0
    for key, coords in SINGAPORE_LOCATIONS.items():
        if key in location_lower or location_lower in key:
            if len(key) > best_match_len:
                best_match = coords
                best_match_len = len(key)
    return best_match


def extract_location_from_text(text: str) -> tuple:
    text_lower = text.lower()
    location_keywords = ["near", "close to", "around", "nearby", "at", "in", "by"]
    for keyword in location_keywords:
        pattern = rf"\b{keyword}\s+([a-zA-Z][a-zA-Z\s]+?)(?:,|\.|$|with|budget|price|\d)"
        matches = re.findall(pattern, text_lower)
        for match in matches:
            location_str = match.strip()
            coords = geocode_location(location_str)
            if coords:
                return coords[0], coords[1], location_str.title()
    all_locations = ["orchard", "marina bay", "chinatown", "newton", "tampines", "nus", "ntu", "central", "bugis", "jurong east"]
    for loc in all_locations:
        if re.search(rf"\b{loc}\b", text_lower):
            coords = geocode_location(loc)
            if coords:
                return coords[0], coords[1], loc.title()
    return None, None, None


def parse_property_filters(query: str) -> dict:
    return {
        "max_budget": parse_budget(query),
        "room_type": parse_room_type(query),
    }


def search_properties(query: str, top_n=5, max_dist_km=5.0):
    if not check_database_exists():
        return [], {}, None

    filters = parse_property_filters(query)
    user_lat, user_lon, location_name = extract_location_from_text(query)
    try:
        conn = sqlite3.connect(PROPERTY_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, name, neighbourhood_group, neighbourhood,
                   latitude, longitude, room_type, price,
                   number_of_reviews, host_name, minimum_nights
            FROM properties
            WHERE price IS NOT NULL
                AND latitude IS NOT NULL
                AND longitude IS NOT NULL
            """
        )
        all_results = cursor.fetchall()
        conn.close()

        filtered_results = []
        for prop in all_results:
            if filters["max_budget"] is not None and float(prop[7]) > filters["max_budget"]:
                continue
            if filters["room_type"] and prop[6] != filters["room_type"]:
                continue
            filtered_results.append(prop)

        if user_lat and user_lon:
            results_with_distance = []
            for prop in filtered_results:
                distance = haversine_km(user_lat, user_lon, prop[4], prop[5])
                if distance <= max_dist_km:
                    results_with_distance.append((prop, distance))
            results_with_distance.sort(key=lambda x: x[1])
            results = [r[0] for r in results_with_distance[:top_n]]
            distances = {r[0][0]: r[1] for r in results_with_distance[:top_n]}
            return results, distances, location_name

        results = sorted(filtered_results, key=lambda x: x[8], reverse=True)[:top_n]
        return results, {}, None
    except Exception:
        return [], {}, None
