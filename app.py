from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import os
import secrets
import json
import uuid
from datetime import datetime
from database import get_db, init_db
from gps_engine import (
    haversine_distance, 
    detect_nearest_highway, 
    validate_gps_point, 
    calculate_toll, 
    HIGHWAY_DATABASE
)
from gemini_service import (
    identify_nearby_highway_ai, 
    explain_violation_ai, 
    analyze_trip_patterns_ai, 
    answer_govt_nl_query_ai,
    plan_route_with_safety_and_food_ai
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

# Helper: record audit log
def log_audit(user_id, action, details, conn_or_cursor=None):
    try:
        ip_addr = request.remote_addr if request else '127.0.0.1'
        if conn_or_cursor:
            conn_or_cursor.execute('''
            INSERT INTO audit_logs (user_id, action, details, ip_address)
            VALUES (?, ?, ?, ?)
            ''', (user_id, action, details, ip_addr))
        else:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('''
            INSERT INTO audit_logs (user_id, action, details, ip_address)
            VALUES (?, ?, ?, ?)
            ''', (user_id, action, details, ip_addr))
            conn.commit()
            conn.close()
    except Exception as e:
        print(f"Error logging audit: {e}")

# Routes: Index & Authentication
@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    if session.get('role') == 'government':
        return redirect(url_for('government_dashboard'))
    return redirect(url_for('driver_dashboard'))

@app.route('/login', methods=['GET', 'POST'])
def login_page():
    if request.method == 'POST':
        data = request.form
        username = data.get('username', '').strip()
        password = data.get('password', '').strip()

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM users 
            WHERE (username = ? OR (username = 'govt' AND ? = 'govt_demo') OR (username = 'govt_demo' AND ? = 'govt')) 
              AND password = ?
        ''', (username, username, username, password))
        user = cursor.fetchone()
        conn.close()

        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['full_name'] = user['full_name']

            log_audit(user['id'], 'USER_LOGIN', f"User {user['username']} logged in as {user['role']}")

            if user['role'] == 'government':
                return redirect(url_for('government_dashboard'))
            return redirect(url_for('driver_dashboard'))
        else:
            return render_template('login.html', error="Invalid username or password. Check your credentials or use 1-click demo.", default_username=username)

    registered = request.args.get('registered')
    registered_user = request.args.get('username', '')
    success_msg = None
    if registered:
        success_msg = "Driver registration successful! You can now sign in below using your driver credentials."

    return render_template('login.html', success=success_msg, default_username=registered_user)

@app.route('/register', methods=['GET', 'POST'])
def register_page():
    if 'user_id' in session:
        if session.get('role') == 'government':
            return redirect(url_for('government_dashboard'))
        return redirect(url_for('driver_dashboard'))

    if request.method == 'POST':
        data = request.form
        full_name = data.get('full_name', '').strip()
        phone = data.get('phone', '').strip()
        username = data.get('username', '').strip().lower()
        password = data.get('password', '').strip()
        confirm_password = data.get('confirm_password', '').strip()

        plate_number = data.get('plate_number', '').strip().upper()
        vehicle_type = data.get('vehicle_type', 'car').strip().lower()
        fastag_id = data.get('fastag_id', '').strip()
        auto_login = data.get('auto_login') == '1'

        if not full_name:
            return render_template('register.html', error="Please enter your full name.", form_data=data)
        if not username:
            return render_template('register.html', error="Please choose a driver username.", form_data=data)
        if len(username) < 3:
            return render_template('register.html', error="Driver username must be at least 3 characters long.", form_data=data)
        if not password:
            return render_template('register.html', error="Please enter a password.", form_data=data)
        if len(password) < 4:
            return render_template('register.html', error="Password must be at least 4 characters long.", form_data=data)
        if password != confirm_password:
            return render_template('register.html', error="Passwords do not match. Please verify.", form_data=data)
        if not plate_number:
            return render_template('register.html', error="Vehicle license plate number is required.", form_data=data)

        # Validate vehicle type
        valid_vtypes = ['car', 'truck', 'bus', 'motorcycle']
        if vehicle_type not in valid_vtypes:
            vehicle_type = 'car'

        conn = get_db()
        cursor = conn.cursor()

        # Check if username is taken
        cursor.execute('SELECT id FROM users WHERE username = ?', (username,))
        if cursor.fetchone():
            conn.close()
            return render_template('register.html', error=f"Username '{username}' is already taken. Please choose another.", form_data=data)

        # Check if vehicle plate is already registered
        cursor.execute('SELECT id FROM vehicles WHERE plate_number = ?', (plate_number,))
        if cursor.fetchone():
            conn.close()
            return render_template('register.html', error=f"Vehicle with plate '{plate_number}' is already registered in the system.", form_data=data)

        try:
            # Insert user with role 'driver'
            cursor.execute('''
            INSERT INTO users (username, password, role, full_name, phone)
            VALUES (?, ?, 'driver', ?, ?)
            ''', (username, password, full_name, phone))
            user_id = cursor.lastrowid

            # Insert initial vehicle
            tag_id = fastag_id if fastag_id else f"FTAG-{plate_number}"
            initial_balance = 1500.0

            cursor.execute('''
            INSERT INTO vehicles (user_id, plate_number, vehicle_type, fastag_id, balance)
            VALUES (?, ?, ?, ?, ?)
            ''', (user_id, plate_number, vehicle_type, tag_id, initial_balance))
            
            log_audit(user_id, 'DRIVER_REGISTER', f"New driver '{username}' registered with vehicle {plate_number} ({vehicle_type})", cursor)
            conn.commit()
            conn.close()

            if auto_login:
                session['user_id'] = user_id
                session['username'] = username
                session['role'] = 'driver'
                session['full_name'] = full_name
                return redirect(url_for('driver_dashboard'))
            else:
                return redirect(url_for('login_page', registered=1, username=username))

        except Exception as e:
            conn.close()
            return render_template('register.html', error=f"Registration failed: {str(e)}", form_data=data)

    return render_template('register.html', form_data={})

@app.route('/logout')
def logout():
    uid = session.get('user_id')
    if uid:
        log_audit(uid, 'USER_LOGOUT', f"User {session.get('username')} logged out")
    session.clear()
    return redirect(url_for('login_page'))

# Driver Page
@app.route('/driver')
def driver_dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM vehicles WHERE user_id = ?', (session['user_id'],))
    vehicles = cursor.fetchall()
    
    # Check for active trip
    cursor.execute('''
    SELECT t.*, v.plate_number, v.vehicle_type 
    FROM trips t 
    JOIN vehicles v ON t.vehicle_id = v.id 
    WHERE t.driver_id = ? AND t.status = 'ACTIVE'
    ORDER BY t.id DESC LIMIT 1
    ''', (session['user_id'],))
    active_trip = cursor.fetchone()
    conn.close()

    return render_template('driver.html', user=session, vehicles=vehicles, active_trip=active_trip)

# Government Dashboard Page
@app.route('/government')
def government_dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    if session.get('role') != 'government':
        return redirect(url_for('driver_dashboard'))

    return render_template('govt.html', user=session)

# ----------------- APIs: Vehicle Management -----------------

@app.route('/api/vehicles', methods=['GET'])
def get_user_vehicles():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM vehicles WHERE user_id = ?', (session['user_id'],))
    vehicles = [dict(v) for v in cursor.fetchall()]
    conn.close()
    return jsonify({"vehicles": vehicles})

@app.route('/api/vehicle/register', methods=['POST'])
def register_vehicle():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    plate = data.get('plate_number', '').strip().upper()
    vtype = data.get('vehicle_type', 'car').strip().lower()
    fastag = data.get('fastag_id', '').strip() or f"FTAG-{plate}"
    balance = float(data.get('balance', 1000.0))

    if not plate:
        return jsonify({"error": "Plate number is required"}), 400

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
        INSERT INTO vehicles (user_id, plate_number, vehicle_type, fastag_id, balance)
        VALUES (?, ?, ?, ?, ?)
        ''', (session['user_id'], plate, vtype, fastag, balance))
        vid = cursor.lastrowid
        log_audit(session['user_id'], 'VEHICLE_REGISTER', f"Registered vehicle {plate} ({vtype}) with FASTag {fastag}", cursor)
        conn.commit()
        conn.close()
        return jsonify({"success": True, "vehicle_id": vid, "message": "Vehicle registered successfully"})
    except Exception as e:
        conn.close()
        return jsonify({"error": f"Failed to register vehicle: {str(e)}"}), 400

# ----------------- APIs: Highway & GPS Flow -----------------

@app.route('/api/route/plan', methods=['POST'])
def api_plan_route():
    """
    Called ONCE when the driver specifies their destination.
    Uses Gemini AI with the driver's current coordinates to fetch:
    1. Highway routes connecting Start -> Destination (lets driver select if multiple)
    2. Dangerous spots / accident blackspots where driver must stay active & alert
    3. Food spots / dhabas along the highway
    """
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    try:
        start_lat = float(data.get('start_lat', 17.3850))
        start_lng = float(data.get('start_lng', 78.4867))
        dest_name = str(data.get('dest_name', '')).strip() or "Destination"
        dest_lat = float(data.get('dest_lat', 15.8281))
        dest_lng = float(data.get('dest_lng', 78.0373))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid coordinates provided for route planning"}), 400

    plan_result = plan_route_with_safety_and_food_ai(start_lat, start_lng, dest_name, dest_lat, dest_lng)
    log_audit(session['user_id'], 'ROUTE_PLAN', f"Driver planned route to {dest_name} ({dest_lat}, {dest_lng})")
    return jsonify(plan_result)

@app.route('/api/highway/detect', methods=['POST'])
def api_detect_highway():
    """
    Step in flow:
    Latitude + Longitude -> Gemini API -> Nearby highway information -> Highway name, Distance, Location/details -> If vehicle is on that highway
    """
    data = request.json or {}
    try:
        lat = float(data.get('lat', 17.3850))
        lng = float(data.get('lng', 78.4867))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid coordinates provided"}), 400

    highway_info = identify_nearby_highway_ai(lat, lng)
    return jsonify({"success": True, "data": highway_info})

@app.route('/api/trip/start', methods=['POST'])
def start_trip():
    """
    Starts trip when vehicle is on highway
    """
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    vehicle_id = data.get('vehicle_id')
    lat = float(data.get('lat', 17.3850))
    lng = float(data.get('lng', 78.4867))
    highway_name = data.get('highway_name', 'National Highway Corridor')
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    if not vehicle_id:
        return jsonify({"error": "Please select a vehicle"}), 400

    conn = get_db()
    cursor = conn.cursor()

    # Check if vehicle has an active trip already
    cursor.execute("SELECT id FROM trips WHERE vehicle_id = ? AND status = 'ACTIVE'", (vehicle_id,))
    existing = cursor.fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "Vehicle already has an active ongoing trip!"}), 400

    initial_point = [{"lat": lat, "lng": lng, "speed": 0, "time": now_str, "accuracy": 10.0}]

    cursor.execute('''
    INSERT INTO trips (vehicle_id, driver_id, highway_name, entry_lat, entry_lng, entry_time, distance_km, avg_speed_kmh, max_speed_kmh, toll_amount, status, route_points)
    VALUES (?, ?, ?, ?, ?, ?, 0.0, 0.0, 0.0, 0.0, 'ACTIVE', ?)
    ''', (vehicle_id, session['user_id'], highway_name, lat, lng, now_str, json.dumps(initial_point)))
    trip_id = cursor.lastrowid
    log_audit(session['user_id'], 'TRIP_START', f"Trip #{trip_id} started on {highway_name} at ({lat}, {lng})", cursor)
    conn.commit()
    conn.close()

    return jsonify({
        "success": True, 
        "trip_id": trip_id, 
        "highway_name": highway_name,
        "entry_time": now_str,
        "message": f"Trip successfully initiated on {highway_name}"
    })

@app.route('/api/trip/update_gps', methods=['POST'])
def update_gps():
    """
    Called periodically during trip (either via HTML5 Geolocation or Demo Simulation):
    - Validates GPS accuracy
    - Checks for spoofed/mock teleportation jumps
    - Calculates distance increment and speeds
    - Flags violations (overspeeding, mock GPS)
    - Updates route points and trip telemetry
    """
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    trip_id = data.get('trip_id')
    lat = float(data.get('lat'))
    lng = float(data.get('lng'))
    speed = float(data.get('speed', 0.0))
    accuracy = float(data.get('accuracy', 12.0))
    now_str = data.get('time') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT * FROM trips WHERE id = ? AND status = "ACTIVE"', (trip_id,))
    trip = cursor.fetchone()
    if not trip:
        conn.close()
        return jsonify({"error": "Active trip not found"}), 404

    # Fetch vehicle & highway limit
    cursor.execute('SELECT * FROM vehicles WHERE id = ?', (trip['vehicle_id'],))
    vehicle = cursor.fetchone()

    # Determine highway speed limit
    hw_info = detect_nearest_highway(lat, lng)
    speed_limit = hw_info.get('speed_limit', 100)

    # Current point
    current_pt = {
        "lat": lat,
        "lng": lng,
        "speed": speed,
        "accuracy": accuracy,
        "time": now_str
    }

    route_points = json.loads(trip['route_points'] or '[]')
    prev_pt = route_points[-1] if route_points else current_pt

    # A bounded demo step represents simulated travel, not a physical GPS jump.
    demo_step = data.get('demo_step_km')
    if demo_step is not None:
        try:
            demo_step = float(demo_step)
        except (TypeError, ValueError):
            conn.close()
            return jsonify({"error": "Invalid demo distance."}), 400
        if not 0 < demo_step <= 5:
            conn.close()
            return jsonify({"error": "Demo distance must be between 0 and 5 km."}), 400
        validation = {
            "valid": True,
            "violation_type": None,
            "message": "Demo driving distance recorded",
            "distance_km": round(demo_step, 3),
            "calculated_speed_kmh": speed
        }
    else:
        # GPS Validation & Fraud detection
        validation = validate_gps_point(prev_pt, current_pt, highway_speed_limit=speed_limit)

    new_distance = trip['distance_km']
    new_violations = []
    suspicious_flags = trip['suspicious_flags'] or ""

    if validation.get('valid'):
        dist_inc = validation.get('distance_km', 0.0)
        new_distance += dist_inc
    else:
        # Invalid point (teleportation / spoof)
        dist_inc = 0.0
        v_type = validation.get('violation_type', 'GPS_SPOOF_TELEPORTATION')
        desc = validation.get('message')
        ai_exp = explain_violation_ai(v_type, validation.get('calculated_speed_kmh', 0), trip['highway_name'], desc)

        cursor.execute('''
        INSERT INTO violations (trip_id, vehicle_id, violation_type, description, speed_recorded, severity, ai_explanation)
        VALUES (?, ?, ?, ?, ?, 'HIGH', ?)
        ''', (trip_id, trip['vehicle_id'], v_type, desc, validation.get('calculated_speed_kmh', 0), ai_exp))
        new_violations.append(desc)
        suspicious_flags += f" [{v_type}]"

    # Check for overspeeding violation
    if validation.get('violation_type') == 'OVERSPEEDING':
        v_speed = validation.get('calculated_speed_kmh', speed)
        desc = f"Vehicle overspeeding at {v_speed} km/h (Limit: {speed_limit} km/h)"
        ai_exp = explain_violation_ai('OVERSPEEDING', v_speed, trip['highway_name'], desc)

        cursor.execute('''
        INSERT INTO violations (trip_id, vehicle_id, violation_type, description, speed_recorded, severity, ai_explanation)
        VALUES (?, ?, 'OVERSPEEDING', ?, ?, ?, ?)
        ''', (trip_id, trip['vehicle_id'], desc, v_speed, validation.get('severity', 'MEDIUM'), ai_exp))
        new_violations.append(desc)
        if 'OVERSPEEDING' not in suspicious_flags:
            suspicious_flags += " [OVERSPEEDING]"

    # Append to route points
    route_points.append(current_pt)

    # Compute updated stats
    speeds = [p.get('speed', 0) for p in route_points if p.get('speed') is not None]
    max_speed = max(speeds) if speeds else speed
    avg_speed = round(sum(speeds) / len(speeds), 1) if speeds else speed

    # Real-time toll estimate
    toll_est = calculate_toll(new_distance, hw_info.get('base_rate', 2.40), vehicle['vehicle_type'])

    cursor.execute('''
    UPDATE trips 
    SET distance_km = ?, avg_speed_kmh = ?, max_speed_kmh = ?, toll_amount = ?, route_points = ?, suspicious_flags = ?
    WHERE id = ?
    ''', (round(new_distance, 2), avg_speed, max_speed, toll_est, json.dumps(route_points), suspicious_flags, trip_id))
    conn.commit()
    conn.close()

    return jsonify({
        "success": True,
        "distance_km": round(new_distance, 2),
        "current_speed": speed,
        "avg_speed": avg_speed,
        "max_speed": max_speed,
        "toll_estimate": toll_est,
        "validation": validation,
        "new_violations": new_violations
    })

@app.route('/api/trip/end', methods=['POST'])
def end_trip():
    """
    Completes trip, computes final toll, debits FASTag balance, generates receipt.
    """
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    trip_id = data.get('trip_id')
    exit_lat = float(data.get('exit_lat', 17.0700))
    exit_lng = float(data.get('exit_lng', 78.2000))
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM trips WHERE id = ?', (trip_id,))
    trip = cursor.fetchone()
    if not trip:
        conn.close()
        return jsonify({"error": "Trip not found"}), 404

    cursor.execute('SELECT * FROM vehicles WHERE id = ?', (trip['vehicle_id'],))
    vehicle = cursor.fetchone()

    # Determine final toll
    hw_info = detect_nearest_highway(exit_lat, exit_lng)
    base_rate = hw_info.get('base_rate', 2.40)
    final_toll = calculate_toll(trip['distance_km'], base_rate, vehicle['vehicle_type'])

    # Demo checkout: a receipt is issued only after the driver confirms the exact toll.
    payment_amount = data.get('payment_amount')
    if payment_amount is None:
        conn.close()
        return jsonify({
            "payment_required": True,
            "amount": round(final_toll, 2),
            "trip_id": trip['id'],
            "highway_name": trip['highway_name'],
            "vehicle_plate": vehicle['plate_number'],
            "payment_note": "Demo only. Scanning the sample QR does not transfer real money."
        })
    try:
        payment_amount = round(float(payment_amount), 2)
    except (TypeError, ValueError):
        conn.close()
        return jsonify({"error": "Enter a valid payment amount."}), 400
    if payment_amount != round(final_toll, 2):
        conn.close()
        return jsonify({"error": "Payment amount must exactly match the toll.", "amount": round(final_toll, 2)}), 400
    if trip['status'] != 'ACTIVE':
        conn.close()
        return jsonify({"error": "This trip has already been paid or completed."}), 400

    # Determine status
    cursor.execute('SELECT COUNT(*) FROM violations WHERE trip_id = ?', (trip_id,))
    v_count = cursor.fetchone()[0]
    final_status = 'FLAGGED' if v_count > 0 else 'COMPLETED'

    # Demo checkout records payment without debiting the FASTag balance.
    new_balance = vehicle['balance']

    # Update trip
    cursor.execute('''
    UPDATE trips 
    SET exit_lat = ?, exit_lng = ?, exit_time = ?, toll_amount = ?, status = ?
    WHERE id = ?
    ''', (exit_lat, exit_lng, now_str, final_toll, final_status, trip_id))

    # Generate receipt
    receipt_no = f"RCP-{hw_info.get('highway_code', 'NH')}-{uuid.uuid4().hex[:6].upper()}"
    cursor.execute('''
    INSERT INTO toll_transactions (trip_id, vehicle_id, amount, rate_per_km, distance_km, timestamp, receipt_number)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (trip_id, vehicle['id'], final_toll, base_rate, trip['distance_km'], now_str, receipt_no))
    trans_id = cursor.lastrowid

    log_audit(session['user_id'], 'DEMO_TOLL_PAYMENT', f"Recorded demo payment of ₹{final_toll} for Trip #{trip_id}. Receipt: {receipt_no}", cursor)
    conn.commit()

    # Prepare receipt object
    receipt = {
        "receipt_number": receipt_no,
        "trip_id": trip_id,
        "highway_name": trip['highway_name'],
        "vehicle_plate": vehicle['plate_number'],
        "vehicle_type": vehicle['vehicle_type'].capitalize(),
        "fastag_id": vehicle['fastag_id'],
        "entry_time": trip['entry_time'],
        "exit_time": now_str,
        "distance_km": trip['distance_km'],
        "rate_per_km": base_rate,
        "toll_amount": final_toll,
        "remaining_balance": round(new_balance, 2),
        "status": final_status,
        "violations_count": v_count
    }

    conn.close()
    return jsonify({"success": True, "receipt": receipt})

@app.route('/api/trip/active', methods=['GET'])
def get_active_trip():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT t.*, v.plate_number, v.vehicle_type, v.fastag_id, v.balance 
    FROM trips t 
    JOIN vehicles v ON t.vehicle_id = v.id 
    WHERE t.driver_id = ? AND t.status = 'ACTIVE'
    ORDER BY t.id DESC LIMIT 1
    ''', (session['user_id'],))
    row = cursor.fetchone()
    conn.close()

    if row:
        trip_dict = dict(row)
        trip_dict['route_points'] = json.loads(trip_dict.get('route_points') or '[]')
        return jsonify({"active": True, "trip": trip_dict})
    return jsonify({"active": False})

@app.route('/api/trips/history', methods=['GET'])
def get_trip_history():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT t.*, v.plate_number, v.vehicle_type, tt.receipt_number
    FROM trips t 
    JOIN vehicles v ON t.vehicle_id = v.id 
    LEFT JOIN toll_transactions tt ON t.id = tt.trip_id
    WHERE t.driver_id = ? 
    ORDER BY t.id DESC
    ''', (session['user_id'],))
    trips = [dict(t) for t in cursor.fetchall()]
    conn.close()
    return jsonify({"trips": trips})

@app.route('/api/trip/<int:trip_id>', methods=['GET'])
def get_trip_details(trip_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT t.*, v.plate_number, v.vehicle_type, v.fastag_id, u.full_name as driver_name, tt.receipt_number
    FROM trips t 
    JOIN vehicles v ON t.vehicle_id = v.id 
    JOIN users u ON t.driver_id = u.id
    LEFT JOIN toll_transactions tt ON t.id = tt.trip_id
    WHERE t.id = ?
    ''', (trip_id,))
    trip = cursor.fetchone()

    if not trip:
        conn.close()
        return jsonify({"error": "Trip not found"}), 404

    cursor.execute('SELECT * FROM violations WHERE trip_id = ?', (trip_id,))
    violations = [dict(v) for v in cursor.fetchall()]
    conn.close()

    data = dict(trip)
    data['route_points'] = json.loads(data.get('route_points') or '[]')
    data['violations'] = violations
    return jsonify(data)

# ----------------- APIs: Government Dashboard & Gemini AI -----------------

@app.route('/api/govt/stats', methods=['GET'])
def get_govt_stats():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM trips WHERE status = 'ACTIVE'")
    active_trips = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM trips WHERE status != 'ACTIVE'")
    completed_trips = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(amount), 0) FROM toll_transactions")
    total_rev = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(distance_km), 0) FROM trips")
    total_km = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM violations")
    total_violations = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM violations WHERE violation_type = 'OVERSPEEDING'")
    speed_violations = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM violations WHERE violation_type = 'GPS_SPOOF_TELEPORTATION'")
    spoof_violations = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM vehicles")
    total_vehicles = cursor.fetchone()[0]

    conn.close()

    return jsonify({
        "active_trips": active_trips,
        "completed_trips": completed_trips,
        "total_revenue": round(total_rev, 2),
        "total_distance_km": round(total_km, 1),
        "total_violations": total_violations,
        "speed_violations": speed_violations,
        "spoof_violations": spoof_violations,
        "total_vehicles": total_vehicles
    })

@app.route('/api/govt/active_trips', methods=['GET'])
def get_govt_active_trips():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT t.id, t.vehicle_id, t.highway_name, t.entry_lat, t.entry_lng, t.distance_km, 
           t.avg_speed_kmh, t.max_speed_kmh, t.toll_amount, t.status, t.suspicious_flags, t.route_points,
           v.plate_number, v.vehicle_type, u.full_name as driver_name
    FROM trips t
    JOIN vehicles v ON t.vehicle_id = v.id
    JOIN users u ON t.driver_id = u.id
    WHERE t.status IN ('ACTIVE', 'FLAGGED')
    ORDER BY t.id DESC
    ''')
    trips = []
    for row in cursor.fetchall():
        item = dict(row)
        pts = json.loads(item.get('route_points') or '[]')
        last_pt = pts[-1] if pts else {"lat": item['entry_lat'], "lng": item['entry_lng'], "speed": 0}
        item['current_lat'] = last_pt.get('lat')
        item['current_lng'] = last_pt.get('lng')
        item['current_speed'] = last_pt.get('speed', 0)
        item['points_count'] = len(pts)
        trips.append(item)

    conn.close()
    return jsonify({"trips": trips})

@app.route('/api/govt/vehicles', methods=['GET'])
def get_govt_vehicles():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT v.*, u.full_name as driver_name, u.username as driver_username, u.phone as driver_phone
    FROM vehicles v
    JOIN users u ON v.user_id = u.id
    ORDER BY v.id DESC
    ''')
    vehicles = [dict(v) for v in cursor.fetchall()]
    conn.close()
    return jsonify({"vehicles": vehicles})

@app.route('/api/govt/toll_receipts', methods=['GET'])
def get_govt_toll_receipts():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT tt.*, t.highway_name, t.entry_time, t.exit_time, 
           v.plate_number, v.vehicle_type, v.fastag_id, 
           u.full_name as driver_name, u.username as driver_username
    FROM toll_transactions tt
    JOIN trips t ON tt.trip_id = t.id
    JOIN vehicles v ON tt.vehicle_id = v.id
    JOIN users u ON t.driver_id = u.id
    ORDER BY tt.id DESC
    ''')
    receipts = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify({"receipts": receipts})

@app.route('/api/govt/violations', methods=['GET'])
def get_govt_violations():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT v.*, t.highway_name, veh.plate_number, veh.vehicle_type, u.full_name as driver_name
    FROM violations v
    JOIN trips t ON v.trip_id = t.id
    JOIN vehicles veh ON v.vehicle_id = veh.id
    JOIN users u ON t.driver_id = u.id
    ORDER BY v.id DESC LIMIT 50
    ''')
    violations = [dict(v) for v in cursor.fetchall()]
    conn.close()
    return jsonify({"violations": violations})

@app.route('/api/govt/audit_logs', methods=['GET'])
def get_govt_audit_logs():
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
    SELECT a.*, u.username, u.role
    FROM audit_logs a
    LEFT JOIN users u ON a.user_id = u.id
    ORDER BY a.id DESC LIMIT 100
    ''')
    logs = [dict(l) for l in cursor.fetchall()]
    conn.close()
    return jsonify({"logs": logs})

@app.route('/api/govt/ai_query', methods=['POST'])
def govt_ai_query():
    """
    Natural-language queries for government officials powered by Gemini
    """
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    query = data.get('query', '').strip()
    if not query:
        return jsonify({"error": "Query cannot be empty"}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM trips WHERE status = 'ACTIVE'")
    active_cnt = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM trips WHERE status = 'COMPLETED'")
    comp_cnt = cursor.fetchone()[0]
    cursor.execute("SELECT COALESCE(SUM(amount), 0) FROM toll_transactions")
    rev = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM violations")
    v_total = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM violations WHERE violation_type = 'OVERSPEEDING'")
    v_speed = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM violations WHERE violation_type = 'GPS_SPOOF_TELEPORTATION'")
    v_spoof = cursor.fetchone()[0]
    conn.close()

    stats_summary = {
        "active_trips_count": active_cnt,
        "completed_trips_count": comp_cnt,
        "total_revenue": rev,
        "total_violations": v_total,
        "overspeeding_count": v_speed,
        "spoof_count": v_spoof
    }

    ai_answer = answer_govt_nl_query_ai(query, stats_summary)
    log_audit(session['user_id'], 'GOVT_AI_QUERY', f"Official queried: '{query}'")

    return jsonify({"query": query, "answer": ai_answer})

@app.route('/api/govt/ai_analyze_trip/<int:trip_id>', methods=['POST'])
def govt_ai_analyze_trip(trip_id):
    """
    Deep Gemini AI analysis of unusual travel patterns & suspicious trips
    """
    if 'user_id' not in session or session.get('role') != 'government':
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM trips WHERE id = ?', (trip_id,))
    trip = cursor.fetchone()
    if not trip:
        conn.close()
        return jsonify({"error": "Trip not found"}), 404

    cursor.execute('SELECT * FROM violations WHERE trip_id = ?', (trip_id,))
    violations = [dict(v) for v in cursor.fetchall()]
    conn.close()

    analysis = analyze_trip_patterns_ai(dict(trip), violations)
    return jsonify({"trip_id": trip_id, "analysis": analysis})

@app.route('/api/config/gemini_key', methods=['POST'])
def set_gemini_key():
    data = request.json or {}
    key = data.get('api_key', '').strip()
    if key:
        os.environ['GEMINI_API_KEY'] = key
        return jsonify({"success": True, "message": "Gemini API Key configured successfully!"})
    return jsonify({"error": "Key is empty"}), 400

if __name__ == '__main__':
    init_db()
    print("🚀 Starting GPS Highway Tolling & Tracking Server on http://127.0.0.1:5000")
    app.run(debug=True, host='0.0.0.0', port=5000)
