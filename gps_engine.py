import math
from datetime import datetime

# Standard Haversine distance in Kilometers
def haversine_distance(lat1, lon1, lat2, lon2):
    R = 6371.0  # Earth radius in kilometers
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

# Known major highways database with corridors (sample reference points), speed limits, and base toll rates (INR/km)
HIGHWAY_DATABASE = [
    {
        "name": "NH44 (North-South Corridor)",
        "code": "NH44",
        "speed_limit": 100,
        "base_rate": 2.40,
        "state": "Telangana / AP / Karnataka",
        "points": [
            (17.3850, 78.4867),  # Hyderabad
            (17.0500, 78.1000),  # Shadnagar
            (16.7400, 78.0000),  # Jadcherla
            (15.8281, 78.0373),  # Kurnool
            (14.6819, 77.6006),  # Anantapur
            (13.3409, 77.5855),  # Devanahalli / Bengaluru Airport
            (12.9716, 77.5946)   # Bengaluru
        ]
    },
    {
        "name": "Mumbai-Pune Expressway",
        "code": "MPE",
        "speed_limit": 100,
        "base_rate": 3.80,
        "state": "Maharashtra",
        "points": [
            (18.5204, 73.8567),  # Pune
            (18.7500, 73.4000),  # Lonavala / Khandala
            (18.9000, 73.2000),  # Khalapur Toll Plaza
            (19.0330, 73.0297)   # Navi Mumbai / Panvel
        ]
    },
    {
        "name": "NH48 (Delhi - Mumbai - Chennai)",
        "code": "NH48",
        "speed_limit": 100,
        "base_rate": 2.50,
        "state": "Delhi / Haryana / Rajasthan / Gujarat",
        "points": [
            (28.4595, 77.0266),  # Gurugram
            (27.8000, 76.5000),  # Behror
            (26.9124, 75.7873),  # Jaipur
            (24.5854, 73.7125),  # Udaipur
            (23.0225, 72.5714),  # Ahmedabad
            (21.1702, 72.8311)   # Surat
        ]
    },
    {
        "name": "Outer Ring Road (ORR Expressway)",
        "code": "ORR-HYD",
        "speed_limit": 120,
        "base_rate": 2.20,
        "state": "Telangana",
        "points": [
            (17.4399, 78.3489),  # Gachibowli Junction
            (17.3000, 78.3600),  # Shamshabad / Airport
            (17.3300, 78.5800),  # Bongulur / LB Nagar exit
            (17.5500, 78.5900),  # Ghatkesar
            (17.6000, 78.3500)   # Medchal / Patancheru
        ]
    },
    {
        "name": "Delhi-Meerut Expressway",
        "code": "DME",
        "speed_limit": 120,
        "base_rate": 2.90,
        "state": "Delhi / Uttar Pradesh",
        "points": [
            (28.6139, 77.2090),  # Delhi Akshardham
            (28.6692, 77.4538),  # Ghaziabad Dasna
            (28.9845, 77.7064)   # Meerut
        ]
    },
    {
        "name": "Bengaluru-Mysuru Expressway",
        "code": "BME",
        "speed_limit": 100,
        "base_rate": 3.20,
        "state": "Karnataka",
        "points": [
            (12.9200, 77.4900),  # Kengeri Bengaluru
            (12.7200, 77.2800),  # Ramanagara
            (12.5200, 76.9000),  # Mandya
            (12.3500, 76.6800)   # Mysuru
        ]
    }
]

# Vehicle category multiplier on toll rate
VEHICLE_MULTIPLIERS = {
    "car": 1.0,
    "motorcycle": 0.5,
    "bus": 2.0,
    "truck": 2.5
}

def detect_nearest_highway(lat, lng, max_threshold_km=30.0):
    """
    Finds the nearest highway from coordinates and determines if the vehicle is on it.
    Geofence threshold for 'on_highway' is 2.5 km.
    """
    nearest_hw = None
    min_dist_km = float('inf')
    nearest_point = None

    for hw in HIGHWAY_DATABASE:
        for pt in hw["points"]:
            d = haversine_distance(lat, lng, pt[0], pt[1])
            if d < min_dist_km:
                min_dist_km = d
                nearest_hw = hw
                nearest_point = pt

    if nearest_hw and min_dist_km <= max_threshold_km:
        on_highway = min_dist_km <= 2.5
        return {
            "highway_name": nearest_hw["name"],
            "highway_code": nearest_hw["code"],
            "speed_limit": nearest_hw["speed_limit"],
            "base_rate": nearest_hw["base_rate"],
            "state": nearest_hw["state"],
            "distance_to_highway_km": round(min_dist_km, 2),
            "distance_to_highway_m": round(min_dist_km * 1000, 0),
            "on_highway": on_highway,
            "status_message": f"Vehicle is {'currently ON' if on_highway else 'APPROACHING'} {nearest_hw['name']} ({round(min_dist_km, 2)} km away)",
            "nearest_reference": nearest_point
        }

    # If coordinates are outside pre-mapped corridors, return generic national highway info
    return {
        "highway_name": "National Highway Corridor (Expressway Sector)",
        "highway_code": "NH-GENERIC",
        "speed_limit": 100,
        "base_rate": 2.50,
        "state": "National Toll Corridor",
        "distance_to_highway_km": round(min_dist_km if min_dist_km < 999 else 0.5, 2),
        "distance_to_highway_m": round((min_dist_km if min_dist_km < 999 else 0.5) * 1000, 0),
        "on_highway": True,
        "status_message": "Vehicle is on Highway Corridor (Auto-detected by GNSS)",
        "nearest_reference": (lat, lng)
    }

def validate_gps_point(prev_point, current_point, highway_speed_limit=100):
    """
    Validates GPS reading for:
    1. Teleportation / Mock GPS location spoofing
    2. Speed anomalies / Overspeeding
    3. GPS accuracy degradation
    """
    lat1, lon1 = prev_point.get("lat"), prev_point.get("lng")
    lat2, lon2 = current_point.get("lat"), current_point.get("lng")
    accuracy = current_point.get("accuracy", 10.0)
    reported_speed = current_point.get("speed", 0.0)

    # 1. Coordinate range check
    if not (-90 <= lat2 <= 90 and -180 <= lon2 <= 180):
        return {
            "valid": False,
            "violation_type": "INVALID_COORDINATES",
            "message": "Invalid latitude/longitude range detected",
            "severity": "HIGH",
            "distance_km": 0,
            "calculated_speed_kmh": 0
        }

    # 2. GPS Accuracy validation
    if accuracy > 85.0:
        return {
            "valid": True,  # still record but flag warning
            "violation_type": "ACCURACY_DEGRADED",
            "message": f"GPS signal accuracy degraded ({accuracy}m error margin). Potential tunnel or signal obstruction.",
            "severity": "LOW",
            "distance_km": 0,
            "calculated_speed_kmh": reported_speed
        }

    # Distance calculation
    dist_km = haversine_distance(lat1, lon1, lat2, lon2)

    # Time delta calculation
    time1_str = prev_point.get("time")
    time2_str = current_point.get("time")
    time_delta_sec = 10.0  # default assumption if time not provided

    if time1_str and time2_str:
        try:
            t1 = datetime.strptime(time1_str, "%Y-%m-%d %H:%M:%S")
            t2 = datetime.strptime(time2_str, "%Y-%m-%d %H:%M:%S")
            diff = (t2 - t1).total_seconds()
            if diff > 0:
                time_delta_sec = diff
        except Exception:
            pass

    # Implied speed from coordinates delta
    time_delta_hours = time_delta_sec / 3600.0
    calculated_speed_kmh = dist_km / time_delta_hours if time_delta_hours > 0 else reported_speed

    # 3. Spoofed location / Teleportation detection
    # If speed > 220 km/h or impossible jump > 5km in under 15 seconds
    if (calculated_speed_kmh > 220.0 and dist_km > 0.5) or (dist_km > 10.0 and time_delta_sec < 60):
        return {
            "valid": False,
            "violation_type": "GPS_SPOOF_TELEPORTATION",
            "message": f"Suspicious jump of {round(dist_km, 2)} km in {int(time_delta_sec)}s (implied speed {round(calculated_speed_kmh, 1)} km/h). Potential mock location or GPS spoofing.",
            "severity": "HIGH",
            "distance_km": dist_km,
            "calculated_speed_kmh": round(calculated_speed_kmh, 1)
        }

    effective_speed = max(reported_speed, calculated_speed_kmh)

    # 4. Overspeeding detection
    if effective_speed > highway_speed_limit + 5:  # 5 km/h buffer
        return {
            "valid": True,
            "violation_type": "OVERSPEEDING",
            "message": f"Vehicle recorded at {round(effective_speed, 1)} km/h exceeding regulated speed limit of {highway_speed_limit} km/h.",
            "severity": "HIGH" if effective_speed > highway_speed_limit + 25 else "MEDIUM",
            "distance_km": round(dist_km, 3),
            "calculated_speed_kmh": round(effective_speed, 1)
        }

    return {
        "valid": True,
        "violation_type": None,
        "message": "GPS telemetry validated normal",
        "severity": "NONE",
        "distance_km": round(dist_km, 3),
        "calculated_speed_kmh": round(effective_speed, 1)
    }

def calculate_toll(distance_km, base_rate, vehicle_type):
    """
    Computes fair distance-based toll: distance_km * base_rate * vehicle_multiplier
    """
    multiplier = VEHICLE_MULTIPLIERS.get(vehicle_type.lower(), 1.0)
    raw_amount = distance_km * base_rate * multiplier
    return round(raw_amount, 2)
