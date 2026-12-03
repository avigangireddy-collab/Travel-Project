// Global state
let currentMode = 'demo'; // 'demo' or 'realtime'
let map = null;
let vehicleMarker = null;
let routePolyline = null;
let currentCoords = { lat: 17.3850, lng: 78.4867, speed: 85, accuracy: 8.0 };
let activeTrip = null;
let tripTimerInterval = null;
let tripStartTime = null;
let geoWatchId = null;
let detectedHighway = null;

// Route AI, Dangerous Spots & Food Spots state
let destinationCoords = { name: '', lat: null, lng: null };
let currentRoutes = [];
let selectedRoute = null;
let dangerousSpotsMarkers = [];
let foodSpotsMarkers = [];
let destMarker = null;
let plannedRoutePolyline = null;
let isPlanningRoute = false;

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    initMap();
    initVehicleSelector();
    checkActiveTrip();
    loadTripHistory();

    // Hook demo inputs change to update coordinates
    const latInp = document.getElementById('demoLat');
    const lngInp = document.getElementById('demoLng');
    const spdInp = document.getElementById('demoSpeed');
    const accInp = document.getElementById('demoAccuracy');

    [latInp, lngInp, spdInp, accInp].forEach(el => {
        el.addEventListener('change', () => {
            if (currentMode === 'demo') {
                updateCoordinatesFromInputs();
            }
        });
    });

    // Run initial highway detection
    detectHighway();
});

// Map Initialization
function initMap() {
    map = L.map('map').setView([currentCoords.lat, currentCoords.lng], 13);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);

    // Vehicle Marker with Car Icon
    const carIcon = L.divIcon({
        className: 'custom-vehicle-icon',
        html: `<div style="background:#059669; width:34px; height:34px; border-radius:50%; display:flex; align-items:center; justify-content:center; color:white; border:3px solid white; box-shadow:0 4px 10px rgba(0,0,0,0.3); font-size:14px;"><i class="fa-solid fa-car"></i></div>`,
        iconSize: [34, 34],
        iconAnchor: [17, 17]
    });

    vehicleMarker = L.marker([currentCoords.lat, currentCoords.lng], { icon: carIcon }).addTo(map);
    routePolyline = L.polyline([], { color: '#059669', weight: 5, opacity: 0.8 }).addTo(map);

    // Map click: in demo mode or for destination
    map.on('click', (e) => {
        if (!activeTrip) {
            // If user hasn't set destination, clicking sets destination
            const dLat = document.getElementById('destLat');
            const dLng = document.getElementById('destLng');
            if (dLat && (!dLat.value || dLat.value === '')) {
                setDestination("Selected Map Point", parseFloat(e.latlng.lat.toFixed(5)), parseFloat(e.latlng.lng.toFixed(5)));
            } else if (currentMode === 'demo') {
                document.getElementById('demoLat').value = e.latlng.lat.toFixed(5);
                document.getElementById('demoLng').value = e.latlng.lng.toFixed(5);
                updateCoordinatesFromInputs();
            }
        }
    });
}

function updateCoordinatesFromInputs(simulatedDistanceKm = null) {
    const lat = parseFloat(document.getElementById('demoLat').value);
    const lng = parseFloat(document.getElementById('demoLng').value);
    const speed = parseFloat(document.getElementById('demoSpeed').value) || 0;
    const accuracy = parseFloat(document.getElementById('demoAccuracy').value) || 8;

    currentCoords = { lat, lng, speed, accuracy };
    updateMapPosition();
    detectHighway();

    // If trip is active, push GPS telemetry to backend
    if (activeTrip) {
        sendGpsUpdate(simulatedDistanceKm);
    }
}

// Keep the highway panel in sync with the current coordinates. This function
// is also called before GPS updates, so failures here must stay contained.
async function detectHighway() {
    try {
        const res = await fetch('/api/highway/detect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ lat: currentCoords.lat, lng: currentCoords.lng })
        });
        const result = await res.json();
        if (!res.ok || !result.success || !result.data) {
            throw new Error(result.error || 'Highway detection failed.');
        }

        detectedHighway = result.data;
        document.getElementById('hwName').innerText = detectedHighway.highway_name || 'Unknown highway';
        document.getElementById('hwLocation').innerText = detectedHighway.state || detectedHighway.status_message || '';
        document.getElementById('hwDistance').innerText = `${detectedHighway.distance_to_highway_km ?? 0} km`;
        document.getElementById('hwSpeedLimit').innerText = `${detectedHighway.speed_limit ?? 100} km/h`;
        document.getElementById('hwRate').innerText = `₹${Number(detectedHighway.base_rate ?? 2.4).toFixed(2)}/km`;

        const statusText = document.getElementById('hwStatusText');
        const statusBadge = document.getElementById('hwStatusBadge');
        if (statusText) statusText.innerText = detectedHighway.status_message ||
            (detectedHighway.on_highway ? 'Vehicle is on Highway Corridor' : 'Vehicle is near a highway');
        if (statusBadge) {
            statusBadge.classList.toggle('bg-emerald-50', Boolean(detectedHighway.on_highway));
            statusBadge.classList.toggle('border-emerald-200', Boolean(detectedHighway.on_highway));
            statusBadge.classList.toggle('text-emerald-800', Boolean(detectedHighway.on_highway));
            statusBadge.classList.toggle('bg-amber-50', !detectedHighway.on_highway);
            statusBadge.classList.toggle('border-amber-200', !detectedHighway.on_highway);
            statusBadge.classList.toggle('text-amber-800', !detectedHighway.on_highway);
        }
    } catch (e) {
        console.error('Highway detection error:', e);
    }
}

function updateMapPosition() {
    if (vehicleMarker) {
        vehicleMarker.setLatLng([currentCoords.lat, currentCoords.lng]);
        map.panTo([currentCoords.lat, currentCoords.lng]);
    }
    document.getElementById('coordDisplay').innerText = `${currentCoords.lat.toFixed(4)}° N, ${currentCoords.lng.toFixed(4)}° E`;
    const scd = document.getElementById('startCoordsDisplay');
    if (scd) {
        scd.innerText = `${currentCoords.lat.toFixed(4)}° N, ${currentCoords.lng.toFixed(4)}° E`;
    }
}

// Mode Switcher
function setMode(mode) {
    currentMode = mode;
    const btnDemo = document.getElementById('btnDemoMode');
    const btnReal = document.getElementById('btnRealMode');
    const demoControls = document.getElementById('demoControls');
    const realtimeControls = document.getElementById('realtimeControls');

    if (mode === 'demo') {
        btnDemo.className = "px-4 py-2 rounded-lg text-xs font-bold transition-all bg-emerald-500 text-white shadow";
        btnReal.className = "px-4 py-2 rounded-lg text-xs font-bold transition-all text-slate-400 hover:text-white";
        demoControls.classList.remove('hidden');
        realtimeControls.classList.add('hidden');
        if (geoWatchId) {
            navigator.geolocation.clearWatch(geoWatchId);
            geoWatchId = null;
        }
    } else {
        btnReal.className = "px-4 py-2 rounded-lg text-xs font-bold transition-all bg-emerald-500 text-white shadow";
        btnDemo.className = "px-4 py-2 rounded-lg text-xs font-bold transition-all text-slate-400 hover:text-white";
        realtimeControls.classList.remove('hidden');
        demoControls.classList.add('hidden');
        startRealtimeTracking();
    }
}

function startRealtimeTracking() {
    const statusEl = document.getElementById('gpsSignalStatus');
    if (!navigator.geolocation) {
        alert("Geolocation is not supported by your browser. Please switch to Demo Mode.");
        setMode('demo');
        return;
    }

    statusEl.innerText = "Requesting device GNSS permissions...";

    geoWatchId = navigator.geolocation.watchPosition(
        (position) => {
            const lat = position.coords.latitude;
            const lng = position.coords.longitude;
            const speed = position.coords.speed ? (position.coords.speed * 3.6) : 0;
            const accuracy = position.coords.accuracy || 10;

            currentCoords = { lat, lng, speed: Math.round(speed), accuracy: Math.round(accuracy) };
            statusEl.innerText = `GNSS Locked: Accuracy ±${Math.round(accuracy)}m &bull; Speed ${Math.round(speed)} km/h`;

            // Sync with demo inputs if user glances back
            document.getElementById('demoLat').value = lat.toFixed(5);
            document.getElementById('demoLng').value = lng.toFixed(5);
            document.getElementById('demoSpeed').value = Math.round(speed);
            document.getElementById('demoAccuracy').value = Math.round(accuracy);

            updateMapPosition();
            detectHighway();

            if (activeTrip) {
                sendGpsUpdate();
            }
        },
        (error) => {
            console.error("GPS Watch Error:", error);
            statusEl.innerText = `GNSS Warning: ${error.message}. Switching to Demo Mode.`;
            setMode('demo');
        },
        { enableHighAccuracy: true, maximumAge: 2000, timeout: 10000 }
    );
}

// Destination Setter
function setDestination(name, lat, lng) {
    document.getElementById('destName').value = name;
    document.getElementById('destLat').value = lat;
    document.getElementById('destLng').value = lng;
    destinationCoords = { name, lat, lng };

    if (destMarker) {
        destMarker.setLatLng([lat, lng]);
    } else {
        const destIcon = L.divIcon({
            className: 'custom-dest-icon',
            html: `<div style="background:#2563eb; width:34px; height:34px; border-radius:50%; display:flex; align-items:center; justify-content:center; color:white; border:3px solid white; box-shadow:0 4px 10px rgba(37,99,235,0.4); font-size:14px;"><i class="fa-solid fa-location-dot"></i></div>`,
            iconSize: [34, 34],
            iconAnchor: [17, 17]
        });
        destMarker = L.marker([lat, lng], { icon: destIcon }).addTo(map);
    }
    destMarker.bindPopup(`<b>🏁 Destination: ${name}</b><br>${lat.toFixed(4)}° N, ${lng.toFixed(4)}° E`).openPopup();

    if (map && currentCoords) {
        const bounds = L.latLngBounds([
            [currentCoords.lat, currentCoords.lng],
            [lat, lng]
        ]);
        map.fitBounds(bounds, { padding: [50, 50] });
    }
}

// Plan Trip Route (Calls Gemini API ONCE for routes, dangerous blackspots, and food spots)
async function planTripRoute() {
    if (isPlanningRoute) return;

    const destName = document.getElementById('destName').value.trim();
    const destLat = parseFloat(document.getElementById('destLat').value);
    const destLng = parseFloat(document.getElementById('destLng').value);

    if (!destName || isNaN(destLat) || isNaN(destLng)) {
        alert("Please enter a destination name and latitude/longitude, or pick one of the Quick Presets!");
        return;
    }

    const btn = document.getElementById('btnPlanRoute');
    const origHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin mr-1"></i> Querying Gemini AI (Fetching Routes, Blackspots & Food)...`;
    isPlanningRoute = true;

    try {
        const res = await fetch('/api/route/plan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                start_lat: currentCoords.lat,
                start_lng: currentCoords.lng,
                dest_name: destName,
                dest_lat: destLat,
                dest_lng: destLng
            })
        });
        const data = await res.json();
        if (data.success) {
            currentRoutes = data.routes || [];
            const dangerousSpots = data.dangerous_spots || [];
            const foodSpots = data.food_spots || [];

            // 1. Render Route Selection options
            renderRouteSelection(currentRoutes);

            // 2. Render Dangerous Spots on Map & Card
            renderDangerousSpots(dangerousSpots);

            // 3. Render Food Spots on Map & Card
            renderFoodSpots(foodSpots);

            // 4. Draw route connection on map
            if (plannedRoutePolyline) {
                map.removeLayer(plannedRoutePolyline);
            }
            plannedRoutePolyline = L.polyline([
                [currentCoords.lat, currentCoords.lng],
                [destLat, destLng]
            ], { color: '#3b82f6', weight: 4, dashArray: '8, 8', opacity: 0.7 }).addTo(map);

            // Reveal route intelligence section
            document.getElementById('routeIntelligenceSection').classList.remove('hidden');

            alert(`Gemini AI Route Analysis Complete!\n- ${currentRoutes.length} Highway Route Option(s) identified\n- ${dangerousSpots.length} Accident Blackspot(s) flagged for driver caution\n- ${foodSpots.length} Dhaba / Food Stop(s) located\n\nPlease select which route you are taking from the list below.`);
        } else {
            alert(data.error || "Failed to analyze highway routes.");
        }
    } catch (e) {
        console.error("Route planning error:", e);
        alert("Network error querying Gemini AI route planner.");
    } finally {
        btn.disabled = false;
        btn.innerHTML = origHtml;
        isPlanningRoute = false;
    }
}

function renderRouteSelection(routes) {
    const container = document.getElementById('routeSelectionContainer');
    const list = document.getElementById('routesList');
    const badge = document.getElementById('routeCountBadge');

    if (!routes || routes.length === 0) {
        container.classList.add('hidden');
        return;
    }

    container.classList.remove('hidden');
    badge.innerText = `${routes.length} Route${routes.length > 1 ? 's' : ''}`;

    list.innerHTML = routes.map((r, idx) => `
        <div class="p-3 rounded-xl border ${r.is_recommended ? 'border-emerald-500/80 bg-slate-900/90 shadow-sm' : 'border-slate-700 bg-slate-950/70'} space-y-2">
            <div class="flex items-start justify-between gap-2">
                <div>
                    <div class="flex items-center gap-1.5">
                        ${r.is_recommended ? '<span class="bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 text-[9px] font-bold px-1.5 py-0.5 rounded">RECOMMENDED</span>' : ''}
                        <h4 class="text-xs font-bold text-white">${r.highway_name}</h4>
                    </div>
                    <p class="text-[11px] text-slate-300 mt-0.5">${r.description}</p>
                </div>
                <span class="text-[10px] font-mono text-slate-400 bg-slate-800 px-2 py-0.5 rounded whitespace-nowrap">${r.highway_code || 'NH'}</span>
            </div>

            <div class="grid grid-cols-4 gap-1.5 py-1.5 border-y border-slate-800 text-center text-[10px]">
                <div>
                    <span class="text-slate-400 block">Distance</span>
                    <span class="font-mono font-bold text-white">${r.distance_km} km</span>
                </div>
                <div>
                    <span class="text-slate-400 block">Duration</span>
                    <span class="font-mono font-bold text-slate-200">${r.estimated_duration || 'Est. 3h'}</span>
                </div>
                <div>
                    <span class="text-slate-400 block">Toll Rate</span>
                    <span class="font-mono font-bold text-emerald-400">₹${r.base_rate.toFixed(2)}/km</span>
                </div>
                <div>
                    <span class="text-slate-400 block">Est. Toll</span>
                    <span class="font-mono font-bold text-emerald-400">₹${r.estimated_toll ? r.estimated_toll.toFixed(2) : (r.distance_km * r.base_rate).toFixed(2)}</span>
                </div>
            </div>

            <button type="button" onclick="selectRouteAndStart(${idx})"
                class="w-full py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs rounded-lg transition-colors flex items-center justify-center gap-1.5 shadow">
                <i class="fa-solid fa-circle-check"></i>
                <span>Select ${r.highway_code || 'Route'} &amp; Start Trip</span>
            </button>
        </div>
    `).join('');
}

function selectRouteAndStart(idx) {
    if (!currentRoutes || !currentRoutes[idx]) return;
    selectedRoute = currentRoutes[idx];

    // Update UI elements
    document.getElementById('hwName').innerText = selectedRoute.highway_name;
    document.getElementById('hwRate').innerText = `₹${selectedRoute.base_rate.toFixed(2)}/km`;
    document.getElementById('hwSpeedLimit').innerText = `${selectedRoute.speed_limit} km/h`;
    document.getElementById('hwDistance').innerText = `${selectedRoute.distance_km} km`;
    document.getElementById('hwLocation').innerText = `${selectedRoute.description}`;

    startTrip(selectedRoute.highway_name);
}

function renderDangerousSpots(spots) {
    dangerousSpotsMarkers.forEach(m => map.removeLayer(m));
    dangerousSpotsMarkers = [];

    const badge = document.getElementById('dangerCountBadge');
    const list = document.getElementById('dangerousSpotsList');
    badge.innerText = `${spots.length} Spots`;

    if (!spots || spots.length === 0) {
        list.innerHTML = '<p class="text-xs text-slate-400 py-2">No critical blackspots identified on this corridor.</p>';
        return;
    }

    list.innerHTML = spots.map((s, idx) => `
        <div onclick="panToSpot(${s.lat}, ${s.lng})"
            class="p-2.5 rounded-xl border border-rose-100 bg-rose-50/50 hover:bg-rose-50 transition-colors cursor-pointer space-y-1">
            <div class="flex items-center justify-between text-xs">
                <div class="flex items-center gap-1.5 font-bold text-rose-900">
                    <i class="fa-solid fa-triangle-exclamation text-rose-600 text-[11px]"></i>
                    <span>${s.name}</span>
                </div>
                <span class="text-[9px] font-black uppercase px-1.5 py-0.5 rounded ${s.risk_level === 'CRITICAL' ? 'bg-rose-600 text-white' : 'bg-rose-200 text-rose-800'}">
                    ${s.risk_level}
                </span>
            </div>
            <p class="text-[11px] text-rose-700 leading-snug">⚠️ ${s.warning}</p>
            <div class="flex justify-between items-center text-[10px] text-rose-500 font-mono pt-0.5">
                <span>Type: ${s.type}</span>
                <span>${s.lat.toFixed(4)}°, ${s.lng.toFixed(4)}° (Click to pan)</span>
            </div>
        </div>
    `).join('');

    spots.forEach(s => {
        const hazardIcon = L.divIcon({
            className: 'hazard-marker-icon',
            html: `<div style="background:#e11d48; width:30px; height:30px; border-radius:50%; display:flex; align-items:center; justify-content:center; color:white; border:2.5px solid white; box-shadow:0 3px 8px rgba(225,29,72,0.4); font-size:12px;"><i class="fa-solid fa-triangle-exclamation"></i></div>`,
            iconSize: [30, 30],
            iconAnchor: [15, 15]
        });

        const marker = L.marker([s.lat, s.lng], { icon: hazardIcon }).addTo(map);
        marker.bindPopup(`
            <div style="font-family:sans-serif; min-width:180px; font-size:12px; line-height:1.4;">
                <div style="color:#e11d48; font-weight:800; font-size:13px; margin-bottom:2px;">⚠️ DANGEROUS SPOT / BLACKSPOT</div>
                <div style="font-weight:700; color:#1e293b;">${s.name}</div>
                <div style="color:#e11d48; font-weight:600; margin-top:3px;">${s.warning}</div>
                <div style="font-size:11px; color:#64748b; margin-top:3px;">Risk: <b>${s.risk_level}</b> &bull; ${s.type}</div>
                <div style="font-size:10px; color:#059669; font-weight:bold; margin-top:4px;">Instruction: Stay active &amp; alert, maintain safe distance.</div>
            </div>
        `);
        dangerousSpotsMarkers.push(marker);
    });
}

function renderFoodSpots(spots) {
    foodSpotsMarkers.forEach(m => map.removeLayer(m));
    foodSpotsMarkers = [];

    const badge = document.getElementById('foodCountBadge');
    const list = document.getElementById('foodSpotsList');
    badge.innerText = `${spots.length} Spots`;

    if (!spots || spots.length === 0) {
        list.innerHTML = '<p class="text-xs text-slate-400 py-2">No verified food spots registered on this corridor.</p>';
        return;
    }

    list.innerHTML = spots.map((f, idx) => `
        <div onclick="panToSpot(${f.lat}, ${f.lng})"
            class="p-2.5 rounded-xl border border-amber-100 bg-amber-50/50 hover:bg-amber-50 transition-colors cursor-pointer space-y-1">
            <div class="flex items-center justify-between text-xs">
                <div class="flex items-center gap-1.5 font-bold text-slate-800">
                    <i class="fa-solid fa-utensils text-amber-600 text-[11px]"></i>
                    <span>${f.name}</span>
                </div>
                <span class="text-[10px] font-bold text-amber-700 bg-amber-100 px-1.5 py-0.5 rounded font-mono">
                    ★ ${f.rating || '4.5'}
                </span>
            </div>
            <p class="text-[11px] text-slate-600 leading-snug">${f.cuisine || f.type}</p>
            <div class="flex justify-between items-center text-[10px] text-slate-400 font-mono pt-0.5">
                <span>${f.type || 'Highway Stop'}</span>
                <span>${f.lat.toFixed(4)}°, ${f.lng.toFixed(4)}° (Click to pan)</span>
            </div>
        </div>
    `).join('');

    spots.forEach(f => {
        const foodIcon = L.divIcon({
            className: 'food-marker-icon',
            html: `<div style="background:#d97706; width:28px; height:28px; border-radius:50%; display:flex; align-items:center; justify-content:center; color:white; border:2px solid white; box-shadow:0 3px 6px rgba(217,119,6,0.4); font-size:11px;"><i class="fa-solid fa-utensils"></i></div>`,
            iconSize: [28, 28],
            iconAnchor: [14, 14]
        });

        const marker = L.marker([f.lat, f.lng], { icon: foodIcon }).addTo(map);
        marker.bindPopup(`
            <div style="font-family:sans-serif; min-width:180px; font-size:12px; line-height:1.4;">
                <div style="color:#d97706; font-weight:800; font-size:13px; margin-bottom:2px;">🍽️ HIGHWAY FOOD SPOT</div>
                <div style="font-weight:700; color:#1e293b;">${f.name}</div>
                <div style="color:#475569; margin-top:2px;">${f.cuisine || f.type}</div>
                <div style="font-size:11px; color:#d97706; font-weight:bold; margin-top:2px;">Rating: ★ ${f.rating || '4.5'}</div>
            </div>
        `);
        foodSpotsMarkers.push(marker);
    });
}

function panToSpot(lat, lng) {
    if (map) {
        map.panTo([lat, lng]);
        map.setZoom(13);
    }
}

// Start Trip Flow
async function startTrip(customHighway) {
    const vSelect = document.getElementById('vehicleSelect');
    const vehicleId = vSelect.value;
    if (!vehicleId) {
        alert("Please select or register a vehicle first!");
        return;
    }

    const chosenHw = customHighway || (selectedRoute ? selectedRoute.highway_name : (detectedHighway ? detectedHighway.highway_name : "National Highway Corridor"));

    const payload = {
        vehicle_id: vehicleId,
        lat: currentCoords.lat,
        lng: currentCoords.lng,
        highway_name: chosenHw
    };

    try {
        const res = await fetch('/api/trip/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
            activeTrip = {
                id: data.trip_id,
                highway_name: data.highway_name,
                entry_time: data.entry_time,
                distance_km: 0,
                toll_amount: 0
            };

            tripStartTime = new Date();
            startTripUi();
            alert(`Trip #${data.trip_id} successfully started on ${data.highway_name}!`);
        } else {
            alert(data.error || "Failed to start trip");
        }
    } catch (e) {
        alert("Network error starting trip");
    }
}

function startTripUi() {
    document.getElementById('btnStartTrip').classList.add('hidden');
    document.getElementById('btnEndTrip').classList.remove('hidden');
    document.getElementById('btnEndTrip').classList.add('flex');

    const card = document.getElementById('activeTripCard');
    card.classList.remove('opacity-50', 'pointer-events-none');

    // Reset path
    routePolyline.setLatLngs([[currentCoords.lat, currentCoords.lng]]);

    // Timer
    if (tripTimerInterval) clearInterval(tripTimerInterval);
    tripTimerInterval = setInterval(updateTripTimer, 1000);
}

function updateTripTimer() {
    if (!tripStartTime) return;
    const diff = Math.floor((new Date() - tripStartTime) / 1000);
    const hrs = String(Math.floor(diff / 3600)).padStart(2, '0');
    const mins = String(Math.floor((diff % 3600) / 60)).padStart(2, '0');
    const secs = String(diff % 60).padStart(2, '0');
    document.getElementById('tripTimer').innerText = `${hrs}:${mins}:${secs}`;
}

// Send GPS Update during trip
async function sendGpsUpdate(simulatedDistanceKm = null) {
    if (!activeTrip) return;

    try {
        const res = await fetch('/api/trip/update_gps', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                trip_id: activeTrip.id,
                lat: currentCoords.lat,
                lng: currentCoords.lng,
                speed: currentCoords.speed,
                accuracy: currentCoords.accuracy,
                ...(simulatedDistanceKm !== null ? { demo_step_km: simulatedDistanceKm } : {})
            })
        });
        const data = await res.json();
        if (data.success) {
            document.getElementById('tripDistance').innerText = data.distance_km.toFixed(2);
            document.getElementById('tripToll').innerText = data.toll_estimate.toFixed(2);
            document.getElementById('currentSpeed').innerText = Math.round(data.current_speed);
            document.getElementById('maxSpeed').innerText = Math.round(data.max_speed);

            // Update polyline on map
            routePolyline.addLatLng([currentCoords.lat, currentCoords.lng]);

            // Handle live alert box
            const alertBox = document.getElementById('liveAlertBox');
            const alertMsg = document.getElementById('liveAlertMsg');

            if (data.new_violations && data.new_violations.length > 0) {
                alertBox.classList.remove('hidden');
                alertMsg.innerText = data.new_violations.join(" • ");
            } else if (data.validation && data.validation.violation_type) {
                alertBox.classList.remove('hidden');
                alertMsg.innerText = data.validation.message;
            }
        } else {
            alert(data.error || "Could not update trip progress.");
        }
    } catch (e) {
        console.error("GPS update sync error:", e);
        alert("Could not reach the server. Your simulated driving step was not saved.");
    }
}

// Simulation Stepper: simulates driving forward in demo mode
function simulateStep(kmIncrement) {
    if (!activeTrip) {
        alert("Please start a trip first to simulate highway driving!");
        return;
    }
    if (currentMode !== 'demo') {
        // Clicking the simulator explicitly requests demo telemetry.
        setMode('demo');
    }

    // Use the latest trip position, not potentially stale form values.
    const latInp = document.getElementById('demoLat');
    const lngInp = document.getElementById('demoLng');
    const currentLat = Number(currentCoords.lat);
    const currentLng = Number(currentCoords.lng);
    if (!Number.isFinite(currentLat) || !Number.isFinite(currentLng)) {
        alert("The current trip location is invalid. Update the demo coordinates and try again.");
        return;
    }

    const stepFactor = kmIncrement / 111.0;
    const newLat = currentLat + (stepFactor * 0.7);
    const newLng = currentLng + (stepFactor * 0.7);

    latInp.value = newLat.toFixed(5);
    lngInp.value = newLng.toFixed(5);
    updateCoordinatesFromInputs(kmIncrement);
}

// End Trip Flow
async function endTrip() {
    if (!activeTrip) return;
    if (!confirm("Are you ready to exit the highway and open toll checkout?")) return;

    try {
        const res = await fetch('/api/trip/end', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                trip_id: activeTrip.id,
                exit_lat: currentCoords.lat,
                exit_lng: currentCoords.lng
            })
        });
        const data = await res.json();
        if (data.payment_required) {
            document.getElementById('paymentAmount').innerText = data.amount.toFixed(2);
            document.getElementById('paymentAmountInput').value = data.amount.toFixed(2);
            document.getElementById('paymentHighway').innerText = data.highway_name;
            document.getElementById('paymentPlate').innerText = data.vehicle_plate;
            const qrPayload = `DEMO-TOLL|TRIP:${data.trip_id}|AMOUNT:${data.amount.toFixed(2)}|${data.highway_name}`;
            document.getElementById('paymentQr').src = `https://api.qrserver.com/v1/create-qr-code/?size=220x220&data=${encodeURIComponent(qrPayload)}`;
            document.getElementById('paymentError').classList.add('hidden');
            document.getElementById('paymentModal').classList.remove('hidden');
        } else if (data.error) {
            alert(data.error || "Failed to end trip");
        }
    } catch (e) {
        alert("Network error ending trip");
    }
}

function closePaymentModal() {
    document.getElementById('paymentModal').classList.add('hidden');
}

async function submitDemoPayment() {
    const paymentAmount = Number(document.getElementById('paymentAmountInput').value);
    if (!Number.isFinite(paymentAmount) || paymentAmount < 0) {
        document.getElementById('paymentError').innerText = 'Enter a valid amount.';
        document.getElementById('paymentError').classList.remove('hidden');
        return;
    }
    try {
        const res = await fetch('/api/trip/end', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ trip_id: activeTrip.id, exit_lat: currentCoords.lat, exit_lng: currentCoords.lng, payment_amount: paymentAmount })
        });
        const data = await res.json();
        if (!data.success) {
            document.getElementById('paymentError').innerText = data.error || 'Payment could not be confirmed.';
            document.getElementById('paymentError').classList.remove('hidden');
            return;
        }
        closePaymentModal();
        if (tripTimerInterval) clearInterval(tripTimerInterval);
        activeTrip = null;
        if (plannedRoutePolyline) {
            map.removeLayer(plannedRoutePolyline);
            plannedRoutePolyline = null;
        }
        document.getElementById('btnEndTrip').classList.add('hidden');
        document.getElementById('btnStartTrip').classList.remove('hidden');
        document.getElementById('activeTripCard').classList.add('opacity-50', 'pointer-events-none');
        document.getElementById('liveAlertBox').classList.add('hidden');
        showReceiptModal(data.receipt);
        loadTripHistory();
        refreshVehicleSelector();
    } catch (e) {
        document.getElementById('paymentError').innerText = 'Network error confirming payment.';
        document.getElementById('paymentError').classList.remove('hidden');
    }
}

// Toll Receipt Rendering
function showReceiptModal(r) {
    const html = `
        <div class="bg-slate-50 p-4 rounded-xl border border-slate-200 space-y-2">
            <div class="flex justify-between items-center text-[10px] text-slate-500 uppercase font-mono">
                <span>Receipt #: <b class="text-slate-800">${r.receipt_number}</b></span>
                <span>${r.exit_time}</span>
            </div>
            <div class="border-t border-slate-200 pt-2 flex justify-between">
                <span class="text-slate-500">Highway:</span>
                <span class="font-bold text-slate-800">${r.highway_name}</span>
            </div>
            <div class="flex justify-between">
                <span class="text-slate-500">Vehicle / Type:</span>
                <span class="font-bold text-slate-800">${r.vehicle_plate} (${r.vehicle_type})</span>
            </div>
            <div class="flex justify-between">
                <span class="text-slate-500">FASTag Tag ID:</span>
                <span class="font-mono text-slate-700">${r.fastag_id}</span>
            </div>
            <div class="flex justify-between">
                <span class="text-slate-500">Distance Traversed:</span>
                <span class="font-bold text-slate-800 font-mono">${r.distance_km} km</span>
            </div>
            <div class="flex justify-between">
                <span class="text-slate-500">Base Rate:</span>
                <span class="text-slate-700 font-mono">₹${r.rate_per_km.toFixed(2)}/km</span>
            </div>
            <div class="border-t border-dashed border-slate-300 pt-2 flex justify-between items-center text-sm">
                <span class="font-extrabold text-slate-800">Total Toll Debited:</span>
                <span class="font-black text-emerald-600 text-lg font-mono">₹${r.toll_amount.toFixed(2)}</span>
            </div>
            <div class="flex justify-between text-[11px] text-slate-500 pt-1">
                <span>Remaining FASTag Balance:</span>
                <span class="font-bold text-slate-700 font-mono">₹${r.remaining_balance.toFixed(2)}</span>
            </div>
            ${r.violations_count > 0 ? `
            <div class="mt-2 p-2 bg-rose-50 border border-rose-200 rounded text-rose-700 text-[10px] font-bold">
                ⚠️ Trip flagged with ${r.violations_count} traffic/telemetry violation(s).
            </div>` : ''}
        </div>
    `;
    document.getElementById('receiptContent').innerHTML = html;
    document.getElementById('receiptModal').classList.remove('hidden');
}

function closeReceiptModal() {
    document.getElementById('receiptModal').classList.add('hidden');
}

// Trip History
async function loadTripHistory() {
    try {
        const res = await fetch('/api/trips/history');
        const data = await res.json();
        const tbody = document.getElementById('historyTableBody');
        if (!data.trips || data.trips.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-slate-400">No completed trips found</td></tr>';
            return;
        }

        tbody.innerHTML = data.trips.map(t => `
            <tr class="hover:bg-slate-50/80 transition-colors">
                <td class="py-2.5 px-3 font-mono font-bold text-slate-700">#${t.id}</td>
                <td class="py-2.5 px-3 font-semibold text-slate-800">${t.highway_name}</td>
                <td class="py-2.5 px-3 font-mono">${t.distance_km} km</td>
                <td class="py-2.5 px-3 font-mono font-bold text-emerald-600">₹${t.toll_amount.toFixed(2)}</td>
                <td class="py-2.5 px-3">
                    <span class="px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                        t.status === 'COMPLETED' ? 'bg-emerald-100 text-emerald-800' : 
                        (t.status === 'ACTIVE' ? 'bg-blue-100 text-blue-800' : 'bg-rose-100 text-rose-800')
                    }">${t.status}</span>
                </td>
                <td class="py-2.5 px-3 text-right">
                    ${t.receipt_number ? `
                    <button onclick="viewReceipt(${t.id})" class="text-emerald-600 hover:text-emerald-800 font-bold text-[11px] underline">
                        ${t.receipt_number}
                    </button>` : '<span class="text-slate-400">-</span>'}
                </td>
            </tr>
        `).join('');
    } catch (e) {
        console.error("Error loading trip history:", e);
    }
}

async function viewReceipt(tripId) {
    try {
        const res = await fetch(`/api/trip/${tripId}`);
        const t = await res.json();
        showReceiptModal({
            receipt_number: t.receipt_number || `RCP-${t.id}`,
            trip_id: t.id,
            highway_name: t.highway_name,
            vehicle_plate: t.plate_number,
            vehicle_type: t.vehicle_type ? t.vehicle_type.toUpperCase() : 'CAR',
            fastag_id: t.fastag_id,
            entry_time: t.entry_time,
            exit_time: t.exit_time || t.entry_time,
            distance_km: t.distance_km,
            rate_per_km: (t.distance_km > 0 ? (t.toll_amount / t.distance_km) : 2.40),
            toll_amount: t.toll_amount,
            remaining_balance: 1450.00,
            violations_count: t.violations ? t.violations.length : 0
        });
    } catch (e) {
        alert("Could not load receipt details");
    }
}

// Vehicle Registration
function openVehicleModal() {
    document.getElementById('vehicleModal').classList.remove('hidden');
}
function closeVehicleModal() {
    document.getElementById('vehicleModal').classList.add('hidden');
}

async function submitVehicle(e) {
    e.preventDefault();
    const plate = document.getElementById('regPlate').value.trim();
    const type = document.getElementById('regType').value;
    const fastag = document.getElementById('regFastag').value.trim();
    const balance = parseFloat(document.getElementById('regBalance').value) || 1000;

    try {
        const res = await fetch('/api/vehicle/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ plate_number: plate, vehicle_type: type, fastag_id: fastag, balance })
        });
        const data = await res.json();
        if (data.success) {
            alert("Vehicle registered successfully!");
            closeVehicleModal();
            refreshVehicleSelector();
        } else {
            alert(data.error || "Failed to register");
        }
    } catch (err) {
        alert("Network error registering vehicle");
    }
}

async function refreshVehicleSelector() {
    try {
        const res = await fetch('/api/vehicles');
        const data = await res.json();
        const sel = document.getElementById('vehicleSelect');
        sel.innerHTML = data.vehicles.map(v => `
            <option value="${v.id}" data-plate="${v.plate_number}" data-type="${v.vehicle_type}" data-balance="${v.balance}">
                ${v.plate_number} (${v.vehicle_type.toUpperCase()}) - FASTag ₹${v.balance.toFixed(2)}
            </option>
        `).join('');
    } catch (e) {
        console.error("Refresh vehicles error:", e);
    }
}

function initVehicleSelector() {
    // Already loaded in template
}

async function checkActiveTrip() {
    try {
        const res = await fetch('/api/trip/active');
        const data = await res.json();
        if (data.active) {
            activeTrip = data.trip;
            tripStartTime = new Date(activeTrip.entry_time);
            startTripUi();
            document.getElementById('tripDistance').innerText = activeTrip.distance_km.toFixed(2);
            document.getElementById('tripToll').innerText = activeTrip.toll_amount.toFixed(2);

            // Reconstruct route points if available
            if (activeTrip.route_points && activeTrip.route_points.length > 0) {
                const latlngs = activeTrip.route_points.map(p => [p.lat, p.lng]);
                routePolyline.setLatLngs(latlngs);
                const last = activeTrip.route_points[activeTrip.route_points.length - 1];
                currentCoords = { lat: last.lat, lng: last.lng, speed: last.speed || 0, accuracy: 10 };
                // Keep demo controls aligned with the restored trip position. The
                // simulator reads these inputs when calculating the next step.
                document.getElementById('demoLat').value = last.lat;
                document.getElementById('demoLng').value = last.lng;
                document.getElementById('demoSpeed').value = last.speed || 0;
                updateMapPosition();
            }
        }
    } catch (e) {
        console.error("Check active trip error:", e);
    }
}
