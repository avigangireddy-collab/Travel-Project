import unittest
import json
from app import app
from database import init_db, get_db
from gps_engine import haversine_distance, detect_nearest_highway, validate_gps_point, calculate_toll
from gemini_service import identify_nearby_highway_ai, explain_violation_ai, analyze_trip_patterns_ai

class GeoTollSystemTests(unittest.TestCase):
    def setUp(self):
        init_db()
        conn = get_db()
        conn.cursor().execute("UPDATE trips SET status = 'COMPLETED' WHERE status = 'ACTIVE'")
        conn.commit()
        conn.close()
        app.config['TESTING'] = True
        app.config['SECRET_KEY'] = 'test_secret_key'
        self.client = app.test_client()

    def test_haversine_and_gps_engine(self):
        # Hyderabad to Shadnagar approx 55km
        dist = haversine_distance(17.3850, 78.4867, 17.0500, 78.1000)
        self.assertTrue(45 < dist < 65)

        # Detect nearest highway
        hw = detect_nearest_highway(17.3850, 78.4867)
        self.assertIn("NH44", hw["highway_name"])
        self.assertTrue(hw["on_highway"])

        # Validate overspeeding
        prev = {"lat": 17.3850, "lng": 78.4867, "time": "2026-10-01 10:00:00"}
        curr_speeding = {"lat": 17.3870, "lng": 78.4880, "speed": 140, "time": "2026-10-01 10:00:10", "accuracy": 10}
        val_speed = validate_gps_point(prev, curr_speeding, highway_speed_limit=100)
        self.assertEqual(val_speed["violation_type"], "OVERSPEEDING")

        # Validate GPS Spoof / Teleportation (impossible jump)
        curr_teleport = {"lat": 18.5204, "lng": 73.8567, "speed": 60, "time": "2026-10-01 10:00:10", "accuracy": 10}
        val_spoof = validate_gps_point(prev, curr_teleport, highway_speed_limit=100)
        self.assertFalse(val_spoof["valid"])
        self.assertEqual(val_spoof["violation_type"], "GPS_SPOOF_TELEPORTATION")

        # Toll calculation
        toll_car = calculate_toll(50.0, 2.40, 'car')
        self.assertEqual(toll_car, 120.0)
        toll_truck = calculate_toll(50.0, 2.40, 'truck')
        self.assertEqual(toll_truck, 300.0)

    def test_auth_and_login_flow(self):
        # Driver login
        res = self.client.post('/login', data={'username': 'driver_demo', 'password': 'driver123'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Driver Console", res.data)

        # Govt login
        res = self.client.post('/login', data={'username': 'govt_demo', 'password': 'govt123'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"NHAI Central Toll Surveillance", res.data)

    def test_driver_registration_and_login_flow(self):
        # 1. GET /register returns 200 and registration form
        get_res = self.client.get('/register')
        self.assertEqual(get_res.status_code, 200)
        self.assertIn(b"Driver Registration", get_res.data)

        # 2. Validation: password mismatch
        mismatch_res = self.client.post('/register', data={
            'full_name': 'Test Driver',
            'username': 'newdriver1',
            'phone': '9876543210',
            'password': 'password123',
            'confirm_password': 'wrongpassword',
            'plate_number': 'TS09AB1234',
            'vehicle_type': 'car'
        })
        self.assertEqual(mismatch_res.status_code, 200)
        self.assertIn(b"Passwords do not match", mismatch_res.data)

        # 3. Successful driver registration with redirect to login
        reg_res = self.client.post('/register', data={
            'full_name': 'Suresh Kumar',
            'username': 'suresh_driver',
            'phone': '+91 99887 76655',
            'password': 'driverpass123',
            'confirm_password': 'driverpass123',
            'plate_number': 'TS09XY5678',
            'vehicle_type': 'car',
            'fastag_id': 'FTAG-TS09-5678',
            'auto_login': '0'
        }, follow_redirects=True)
        self.assertEqual(reg_res.status_code, 200)
        self.assertIn(b"Driver registration successful", reg_res.data)
        self.assertIn(b"suresh_driver", reg_res.data)

        # 4. Login with newly created driver credentials
        login_res = self.client.post('/login', data={
            'username': 'suresh_driver',
            'password': 'driverpass123'
        }, follow_redirects=True)
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(b"Driver Console", login_res.data)
        self.assertIn(b"TS09XY5678", login_res.data)

        # 5. Duplicate username validation
        dup_res = self.client.post('/register', data={
            'full_name': 'Duplicate User',
            'username': 'suresh_driver',
            'password': 'pass',
            'confirm_password': 'pass',
            'plate_number': 'KA01ZZ9999'
        })
        self.assertEqual(dup_res.status_code, 200)
        self.assertIn(b"already taken", dup_res.data)

    def test_full_trip_lifecycle(self):
        # 1. Login as driver
        self.client.post('/login', data={'username': 'driver_demo', 'password': 'driver123'})

        # 2. Highway Detection API (Latitude + Longitude -> Gemini API -> Nearby Highway)
        det_res = self.client.post('/api/highway/detect', json={'lat': 17.3850, 'lng': 78.4867})
        det_data = det_res.get_json()
        self.assertTrue(det_data['success'])
        self.assertIn('highway_name', det_data['data'])
        self.assertTrue(det_data['data']['on_highway'])

        # 3. Start Trip
        start_res = self.client.post('/api/trip/start', json={
            'vehicle_id': 1,
            'lat': 17.3850,
            'lng': 78.4867,
            'highway_name': det_data['data']['highway_name']
        })
        start_data = start_res.get_json()
        self.assertTrue(start_data['success'])
        trip_id = start_data['trip_id']

        # 4. Push GPS Telemetry update (Normal transit ~0.25 km in 10s = 90 km/h)
        update_res = self.client.post('/api/trip/update_gps', json={
            'trip_id': trip_id,
            'lat': 17.3870,
            'lng': 78.4880,
            'speed': 85,
            'accuracy': 8
        })
        update_data = update_res.get_json()
        self.assertTrue(update_data['success'])
        self.assertGreater(update_data['distance_km'], 0)

        # 5. Push Overspeeding Telemetry update
        speed_update = self.client.post('/api/trip/update_gps', json={
            'trip_id': trip_id,
            'lat': 17.3890,
            'lng': 78.4895,
            'speed': 135,
            'accuracy': 8
        })
        speed_data = speed_update.get_json()
        self.assertTrue(speed_data['success'])
        self.assertIn("overspeeding", str(speed_data['new_violations']).lower())

        # 6. End Trip
        end_res = self.client.post('/api/trip/end', json={
            'trip_id': trip_id,
            'exit_lat': 17.2900,
            'exit_lng': 78.3900
        })
        end_data = end_res.get_json()
        self.assertTrue(end_data['success'])
        self.assertIn('receipt', end_data)
        receipt = end_data['receipt']
        self.assertIn('receipt_number', receipt)
        self.assertGreater(receipt['toll_amount'], 0)
        self.assertEqual(receipt['status'], 'FLAGGED')

    def test_govt_api_endpoints(self):
        # Login as govt
        self.client.post('/login', data={'username': 'govt_demo', 'password': 'govt123'})

        # Stats API
        stats_res = self.client.get('/api/govt/stats')
        self.assertEqual(stats_res.status_code, 200)
        stats = stats_res.get_json()
        self.assertIn('total_revenue', stats)
        self.assertIn('total_violations', stats)

        # Active trips API
        trips_res = self.client.get('/api/govt/active_trips')
        self.assertEqual(trips_res.status_code, 200)

        # Violations API
        v_res = self.client.get('/api/govt/violations')
        self.assertEqual(v_res.status_code, 200)

        # Audit logs API
        a_res = self.client.get('/api/govt/audit_logs')
        self.assertEqual(a_res.status_code, 200)

        # Natural Language AI Query API
        ai_res = self.client.post('/api/govt/ai_query', json={'query': 'What is the toll revenue?'})
        self.assertEqual(ai_res.status_code, 200)
        self.assertIn('answer', ai_res.get_json())

        # Govt Registered Drivers & Vehicles API
        veh_res = self.client.get('/api/govt/vehicles')
        self.assertEqual(veh_res.status_code, 200)
        vehicles = veh_res.get_json().get('vehicles', [])
        self.assertTrue(len(vehicles) > 0)
        self.assertIn('driver_name', vehicles[0])
        self.assertIn('driver_username', vehicles[0])
        self.assertIn('fastag_id', vehicles[0])

        # Govt Toll Receipts API
        rcpt_res = self.client.get('/api/govt/toll_receipts')
        self.assertEqual(rcpt_res.status_code, 200)
        self.assertIn('receipts', rcpt_res.get_json())

    def test_route_plan_ai_single_call(self):
        # Login as driver
        self.client.post('/login', data={'username': 'driver_demo', 'password': 'driver123'})

        # Plan route with destination Kurnool
        plan_res = self.client.post('/api/route/plan', json={
            'start_lat': 17.3850,
            'start_lng': 78.4867,
            'dest_name': 'Kurnool',
            'dest_lat': 15.8281,
            'dest_lng': 78.0373
        })
        self.assertEqual(plan_res.status_code, 200)
        data = plan_res.get_json()
        self.assertTrue(data['success'])

        # 1. Routes (multiple or single)
        self.assertIn('routes', data)
        self.assertTrue(len(data['routes']) >= 1)
        route = data['routes'][0]
        self.assertIn('highway_name', route)
        self.assertIn('distance_km', route)
        self.assertIn('base_rate', route)

        # 2. Dangerous Spots / Blackspots for driver alertness
        self.assertIn('dangerous_spots', data)
        self.assertTrue(len(data['dangerous_spots']) >= 1)
        danger = data['dangerous_spots'][0]
        self.assertIn('name', danger)
        self.assertIn('warning', danger)

        # 3. Food Spots / Dhabas
        self.assertIn('food_spots', data)
        self.assertTrue(len(data['food_spots']) >= 1)
        food = data['food_spots'][0]
        self.assertIn('name', food)

if __name__ == '__main__':
    unittest.main()
