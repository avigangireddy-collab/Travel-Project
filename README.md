# GeoToll GNSS - Automated Highway Tolling & Government Surveillance System

A simple, minimal, and complete **Python Flask** application for GPS-based electronic toll collection (GNSS Barrierless Tolling) and real-time highway fleet surveillance powered by **Google Gemini AI**.

---

## 🌟 Key Features

### 1. Driver Self-Registration & Dual Logins
- **📝 New Driver Registration (`/register`)**:
  - Drivers can register directly via the **Register as Driver** button on the login screen.
  - Onboards Driver Profile (Full Name, Phone, Username, Password) and initial vehicle (Plate number, vehicle class, FASTag ID with ₹1,500 virtual testing balance).
  - Drivers can log in with their registered credentials or choose instant 1-click access.
- **🚗 Quick Login: Demo Driver** (`driver_demo` / `driver123`)
  - Instant access to Rajesh Kumar • Car `KA01AB1234` and Truck `MH12CD5678`.
- **🏛️ Quick Login: Demo Government Official** (`govt_demo` / `govt123`)
  - Restricted surveillance login for NHAI official monitoring (no public registration required for govt).

---

### 2. Destination Route Planner & Safety AI ("Where are you going?")
- **Where are you going?**: Driver inputs their destination city/name, latitude, and longitude (or picks from quick presets like *Kurnool, Bengaluru, Vijayawada, Mysuru, Pune* or clicks the map).
- **Single Gemini AI Call**: Queries Gemini API once to fetch:
  1. **Multiple Highway Route Options**: Displays connecting expressways and highways (distance, duration, toll rate, estimated toll, speed limit) and asks the driver to select which route they are traveling on.
  2. **⚠️ Dangerous Spots / Accident Blackspots**: Flags accident-prone blind curves, ghat descents, and heavy merge zones so the driver stays active and cautious.
  3. **🍽️ Food Spots & Dhabas**: Verified highway dhabas, rest areas, and food courts along the corridor with ratings and specialty items.
- **Zero Redundant Calls**: All intelligence is fetched in 1 single API call during trip planning. Live GPS polling and distance accumulation run efficiently on the local engine.

---

### 3. Distance-Based Toll Calculation & Cashless Settlement
- When the driver arrives at their destination and clicks **End Trip & Pay Toll**:
  - The system computes the exact toll based on actual distance traveled and the highway toll rate (`Distance (km) × Base Rate (₹/km)`).
  - Automatically debits from the vehicle's FASTag wallet.
  - Generates an official, printable FASTag Toll Receipt with unique receipt number, distance, and remaining balance.

---

### 4. Government Surveillance & Enforcement Dashboard
Accessible exclusively to government officials (`/government`):
- **Toll Receipts & Transactions**: Complete records of cashless toll collections, receipt numbers, distance, toll amounts, and settlement statuses.
- **Registered Drivers & Vehicles**: Registry of all registered drivers (name, username, phone, plate, class, FASTag ID, wallet balance).
- **Live Fleet Map**: Real-time positions of active vehicles on monitored expressway corridors.
- **Natural-Language Query Assistant (Gemini AI)**: Officials can ask plain English questions about revenue, speed violations, and corridor traffic.

---

## 🚀 Quick Start Guide

### Step 1: Run the Flask Application
```bash
python app.py
```
*The app starts on `http://127.0.0.1:5000` (and `http://localhost:5000`).*

### Step 2: Open in Browser
Open `http://127.0.0.1:5000` in your web browser.

### Step 3: Test with 1-Click Demo Buttons
1. Click **🚗 Quick Login: Demo Driver**.
2. Select vehicle `KA01AB1234 (Car)`.
3. In Demo Mode, choose a preset (e.g. *NH44 Hyderabad*).
4. Click **Start Highway Trip**.
5. Click **Simulate Driving Forward (+4.5 km)** a few times to accrue distance and toll!
6. Click **End Trip & Pay Toll** to view the generated printable FASTag receipt.
7. Logout and click **🏛️ Quick Login: Demo Government Official** to inspect live fleet telemetry, violations, and ask Gemini AI questions!

---

## 🔑 Gemini API Key (Optional)
The system is equipped with an intelligent fallback geospatial engine so it runs **100% out of the box** even without an API key. 

To connect live Google Gemini API:
- Either set `GEMINI_API_KEY=your_key` in your environment / `.env`.
- Or click the **Gemini API Key** button in the top-right of the Government Dashboard to save your key directly in the UI.

---

## 📂 Project Architecture

```
travel/
├── app.py                  # Main Flask application & REST APIs
├── database.py             # SQLite database models, seeding & WAL mode
├── gps_engine.py           # Haversine distance, geofencing, speed & mock GPS detector
├── gemini_service.py       # Google Gemini AI client with fallback intelligence
├── test_app.py             # Comprehensive automated test suite
├── requirements.txt        # Minimal dependencies (Flask, requests)
├── static/
│   └── js/
│       ├── driver.js       # Driver client logic (Demo & Realtime modes)
│       └── govt.js         # Government dashboard & map logic
└── templates/
    ├── base.html           # Base layout (Tailwind CSS, FontAwesome, Leaflet)
    ├── login.html          # Login screen with 1-Click Demo Fill buttons
    ├── driver.html         # Driver mobile/desktop console & receipt modal
    └── govt.html           # Government surveillance dashboard
```
