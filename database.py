import sqlite3
import os
import json
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), 'toll_system.db')

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Users Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('driver', 'government')),
        full_name TEXT NOT NULL,
        phone TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Vehicles Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS vehicles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        plate_number TEXT UNIQUE NOT NULL,
        vehicle_type TEXT NOT NULL CHECK(vehicle_type IN ('car', 'truck', 'bus', 'motorcycle')),
        fastag_id TEXT UNIQUE NOT NULL,
        balance REAL DEFAULT 1000.0,
        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    # Trips Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS trips (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vehicle_id INTEGER NOT NULL,
        driver_id INTEGER NOT NULL,
        highway_name TEXT NOT NULL,
        entry_lat REAL NOT NULL,
        entry_lng REAL NOT NULL,
        entry_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        exit_lat REAL,
        exit_lng REAL,
        exit_time TIMESTAMP,
        distance_km REAL DEFAULT 0.0,
        avg_speed_kmh REAL DEFAULT 0.0,
        max_speed_kmh REAL DEFAULT 0.0,
        toll_amount REAL DEFAULT 0.0,
        status TEXT NOT NULL CHECK(status IN ('ACTIVE', 'COMPLETED', 'FLAGGED')),
        suspicious_flags TEXT DEFAULT '',
        route_points TEXT DEFAULT '[]',
        FOREIGN KEY (vehicle_id) REFERENCES vehicles(id),
        FOREIGN KEY (driver_id) REFERENCES users(id)
    )
    ''')

    # Toll Transactions Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS toll_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trip_id INTEGER NOT NULL,
        vehicle_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        rate_per_km REAL NOT NULL,
        distance_km REAL NOT NULL,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        payment_status TEXT DEFAULT 'SUCCESS',
        receipt_number TEXT UNIQUE NOT NULL,
        FOREIGN KEY (trip_id) REFERENCES trips(id),
        FOREIGN KEY (vehicle_id) REFERENCES vehicles(id)
    )
    ''')

    # Violations Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS violations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trip_id INTEGER,
        vehicle_id INTEGER NOT NULL,
        violation_type TEXT NOT NULL,
        description TEXT NOT NULL,
        detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        speed_recorded REAL DEFAULT 0.0,
        severity TEXT DEFAULT 'MEDIUM' CHECK(severity IN ('LOW', 'MEDIUM', 'HIGH')),
        ai_explanation TEXT,
        FOREIGN KEY (trip_id) REFERENCES trips(id),
        FOREIGN KEY (vehicle_id) REFERENCES vehicles(id)
    )
    ''')

    # Audit Logs Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT NOT NULL,
        details TEXT NOT NULL,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ip_address TEXT DEFAULT '127.0.0.1',
        FOREIGN KEY (user_id) REFERENCES users(id)
    )
    ''')

    conn.commit()

    # Ensure demo accounts are accessible via govt_demo
    cursor.execute("UPDATE users SET username = 'govt_demo', password = 'govt123' WHERE username = 'govt'")
    conn.commit()

    # Seed initial demo data if empty
    cursor.execute('SELECT COUNT(*) FROM users')
    if cursor.fetchone()[0] == 0:
        seed_demo_data(cursor, conn)

    conn.close()

def seed_demo_data(cursor, conn):
    print("Seeding initial demo data...")
    # Demo Users
    cursor.execute('''
    INSERT INTO users (username, password, role, full_name, phone)
    VALUES 
        ('driver_demo', 'driver123', 'driver', 'Rajesh Kumar', '+91 98765 43210'),
        ('govt_demo', 'govt123', 'government', 'Officer R. Verma (NHAI Official)', '+91 91234 56789')
    ''')

    driver_id = 1
    govt_id = 2

    # Demo Vehicles for driver
    cursor.execute('''
    INSERT INTO vehicles (user_id, plate_number, vehicle_type, fastag_id, balance)
    VALUES 
        (?, 'KA01AB1234', 'car', 'FTAG-KA01-7890', 2500.0),
        (?, 'MH12CD5678', 'truck', 'FTAG-MH12-3456', 5800.0)
    ''', (driver_id, driver_id))

    car_id = 1
    truck_id = 2

    # Seed some sample completed trips
    now = datetime.now()
    t1_start = (now - timedelta(hours=3)).strftime('%Y-%m-%d %H:%M:%S')
    t1_end = (now - timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:%S')
    
    # Sample route points for trip 1 (NH44 Hyderabad to Shadnagar)
    pts1 = [
        {"lat": 17.3850, "lng": 78.4867, "speed": 65, "time": t1_start},
        {"lat": 17.2500, "lng": 78.4000, "speed": 92, "time": (now - timedelta(hours=2, minutes=40)).strftime('%Y-%m-%d %H:%M:%S')},
        {"lat": 17.0700, "lng": 78.2000, "speed": 88, "time": t1_end}
    ]

    cursor.execute('''
    INSERT INTO trips (vehicle_id, driver_id, highway_name, entry_lat, entry_lng, entry_time, exit_lat, exit_lng, exit_time, distance_km, avg_speed_kmh, max_speed_kmh, toll_amount, status, route_points)
    VALUES (?, ?, 'NH44 (North-South Corridor)', 17.3850, 78.4867, ?, 17.0700, 78.2000, ?, 42.5, 85.0, 98.0, 102.00, 'COMPLETED', ?)
    ''', (car_id, driver_id, t1_start, t1_end, json.dumps(pts1)))
    trip1_id = cursor.lastrowid

    # Toll Transaction for trip 1
    cursor.execute('''
    INSERT INTO toll_transactions (trip_id, vehicle_id, amount, rate_per_km, distance_km, timestamp, receipt_number)
    VALUES (?, ?, 102.00, 2.40, 42.5, ?, 'RCP-NH44-98412')
    ''', (trip1_id, car_id, t1_end))

    # Trip 2 with a recorded overspeeding violation
    t2_start = (now - timedelta(days=1, hours=4)).strftime('%Y-%m-%d %H:%M:%S')
    t2_end = (now - timedelta(days=1, hours=2)).strftime('%Y-%m-%d %H:%M:%S')
    pts2 = [
        {"lat": 18.5204, "lng": 73.8567, "speed": 80, "time": t2_start},
        {"lat": 18.7500, "lng": 73.4000, "speed": 138, "time": (now - timedelta(days=1, hours=3)).strftime('%Y-%m-%d %H:%M:%S')},
        {"lat": 18.9800, "lng": 73.1000, "speed": 85, "time": t2_end}
    ]

    cursor.execute('''
    INSERT INTO trips (vehicle_id, driver_id, highway_name, entry_lat, entry_lng, entry_time, exit_lat, exit_lng, exit_time, distance_km, avg_speed_kmh, max_speed_kmh, toll_amount, status, suspicious_flags, route_points)
    VALUES (?, ?, 'Mumbai-Pune Expressway', 18.5204, 73.8567, ?, 18.9800, 73.1000, ?, 94.0, 108.0, 138.0, 357.20, 'FLAGGED', 'OVERSPEEDING_DETECTED', ?)
    ''', (truck_id, driver_id, t2_start, t2_end, json.dumps(pts2)))
    trip2_id = cursor.lastrowid

    cursor.execute('''
    INSERT INTO toll_transactions (trip_id, vehicle_id, amount, rate_per_km, distance_km, timestamp, receipt_number)
    VALUES (?, ?, 357.20, 3.80, 94.0, ?, 'RCP-MPE-44821')
    ''', (trip2_id, truck_id, t2_end))

    # Violation for trip 2
    cursor.execute('''
    INSERT INTO violations (trip_id, vehicle_id, violation_type, description, detected_at, speed_recorded, severity, ai_explanation)
    VALUES (?, ?, 'OVERSPEEDING', 'Vehicle exceeded highway speed limit of 100 km/h with 138.0 km/h recorded.', ?, 138.0, 'HIGH', 'Vehicle KA01AB1234 was logged at 138 km/h on the Mumbai-Pune Expressway, 38 km/h above the 100 km/h regulated threshold. Automated e-challan recommended.')
    ''', (trip2_id, truck_id, t2_end))

    # Audit logs
    cursor.execute('''
    INSERT INTO audit_logs (user_id, action, details, timestamp)
    VALUES 
        (?, 'USER_LOGIN', 'Driver Rajesh Kumar authenticated successfully', ?),
        (?, 'TOLL_DEBIT', 'Auto-debited ₹102.00 from FASTag FTAG-KA01-7890 for Trip #1', ?),
        (?, 'VIOLATION_FLAG', 'High-speed anomaly flagged for Trip #2 (138 km/h)', ?)
    ''', (driver_id, t1_start, driver_id, t1_end, govt_id, t2_end))

    conn.commit()
    print("Demo database initialization complete.")

if __name__ == '__main__':
    init_db()
    print("Database check completed successfully.")
