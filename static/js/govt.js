// Government Dashboard Logic
let govtMap = null;
let vehicleMarkers = {};

document.addEventListener('DOMContentLoaded', () => {
    initGovtMap();
    refreshDashboard();
    // Auto-poll telemetry every 10 seconds
    setInterval(refreshTelemetry, 10000);
});

function initGovtMap() {
    // Center around India's central corridor (e.g. Hyderabad / Maharashtra)
    govtMap = L.map('govt-map').setView([18.5204, 76.5000], 6);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors &bull; NHAI GIS Telemetry'
    }).addTo(govtMap);
}

async function refreshDashboard() {
    await Promise.all([
        loadStats(),
        refreshTelemetry(),
        loadReceipts(),
        loadViolations(),
        loadVehicles(),
        loadAuditLogs()
    ]);
}

async function loadStats() {
    try {
        const res = await fetch('/api/govt/stats');
        const s = await res.json();
        document.getElementById('statActiveTrips').innerText = s.active_trips;
        document.getElementById('statRevenue').innerText = s.total_revenue.toLocaleString('en-IN', { minimumFractionDigits: 2 });
        document.getElementById('statDistance').innerText = s.total_distance_km;
        document.getElementById('statViolations').innerText = s.total_violations;
        document.getElementById('statSpeedCount').innerText = s.speed_violations;
        document.getElementById('statSpoofCount').innerText = s.spoof_violations;
    } catch (e) {
        console.error("Stats load error:", e);
    }
}

async function refreshTelemetry() {
    try {
        const res = await fetch('/api/govt/active_trips');
        const data = await res.json();
        const trips = data.trips || [];

        // Clear existing markers
        Object.values(vehicleMarkers).forEach(m => govtMap.removeLayer(m));
        vehicleMarkers = {};

        if (trips.length > 0) {
            const bounds = [];
            trips.forEach(t => {
                const isFlagged = t.status === 'FLAGGED' || (t.suspicious_flags && t.suspicious_flags.length > 0);
                const color = isFlagged ? '#e11d48' : '#059669';
                const iconHtml = `
                    <div style="background:${color}; width:32px; height:32px; border-radius:50%; display:flex; align-items:center; justify-content:center; color:white; border:2.5px solid white; box-shadow:0 3px 8px rgba(0,0,0,0.3); font-size:12px;">
                        <i class="fa-solid fa-car-side"></i>
                    </div>
                `;

                const markerIcon = L.divIcon({
                    className: 'govt-veh-icon',
                    html: iconHtml,
                    iconSize: [32, 32],
                    iconAnchor: [16, 16]
                });

                const popupContent = `
                    <div style="font-family:sans-serif; min-width:180px; font-size:12px; line-height:1.4;">
                        <div style="font-weight:800; font-size:13px; color:#1e293b; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin-bottom:4px;">
                            ${t.plate_number} <span style="font-size:10px; color:#64748b; font-weight:normal;">(${t.vehicle_type.toUpperCase()})</span>
                        </div>
                        <div><b>Driver:</b> ${t.driver_name}</div>
                        <div><b>Corridor:</b> ${t.highway_name}</div>
                        <div><b>Speed:</b> <span style="font-family:monospace; font-weight:bold; color:${isFlagged ? '#e11d48' : '#059669'}">${Math.round(t.current_speed)} km/h</span></div>
                        <div><b>Distance:</b> ${t.distance_km} km</div>
                        <div><b>Accrued Toll:</b> ₹${t.toll_amount.toFixed(2)}</div>
                        ${t.suspicious_flags ? `<div style="margin-top:4px; padding:2px 4px; background:#ffe4e6; color:#be123c; border-radius:4px; font-size:10px; font-weight:bold;">${t.suspicious_flags}</div>` : ''}
                        <button onclick="inspectTripAi(${t.id})" style="margin-top:6px; width:100%; background:#0f172a; color:white; border:none; padding:4px 8px; border-radius:4px; font-size:10px; font-weight:bold; cursor:pointer;">
                            <i class="fa-solid fa-wand-magic-sparkles"></i> AI Deep Inspection
                        </button>
                    </div>
                `;

                const marker = L.marker([t.current_lat, t.current_lng], { icon: markerIcon })
                    .bindPopup(popupContent)
                    .addTo(govtMap);

                vehicleMarkers[t.id] = marker;
                bounds.push([t.current_lat, t.current_lng]);
            });

            // Adjust map view if markers exist
            if (bounds.length === 1) {
                govtMap.setView(bounds[0], 9);
            } else if (bounds.length > 1) {
                govtMap.fitBounds(bounds, { padding: [40, 40] });
            }
        }
    } catch (e) {
        console.error("Telemetry refresh error:", e);
    }
}

// Natural Language AI Query
async function submitAiQuery(e) {
    if (e) e.preventDefault();
    const input = document.getElementById('aiQueryInput');
    const query = input.value.trim();
    if (!query) return;

    const btn = document.getElementById('btnAiQuery');
    const container = document.getElementById('aiAnswerContainer');
    const answerText = document.getElementById('aiAnswerText');

    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Analyzing...`;
    container.classList.remove('hidden');
    answerText.innerHTML = `<span class="text-purple-300 italic"><i class="fa-solid fa-brain mr-1 animate-pulse"></i> AI Intelligence is querying live expressway databases and synthesizing response...</span>`;

    try {
        const res = await fetch('/api/govt/ai_query', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query })
        });
        const data = await res.json();
        answerText.innerText = data.answer || "Query resolved without specific notes.";
    } catch (err) {
        answerText.innerText = "Error communicating with AI query assistant.";
    } finally {
        btn.disabled = false;
        btn.innerHTML = `<span>Ask AI</span> <i class="fa-solid fa-paper-plane text-[10px]"></i>`;
    }
}

function setQuery(text) {
    const inp = document.getElementById('aiQueryInput');
    inp.value = text;
    submitAiQuery();
}

// Violations Table
async function loadViolations() {
    try {
        const res = await fetch('/api/govt/violations');
        const data = await res.json();
        const tbody = document.getElementById('violationsTableBody');
        const list = data.violations || [];

        if (list.length === 0) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-slate-400">No violations flagged. System clean.</td></tr>';
            return;
        }

        tbody.innerHTML = list.map(v => `
            <tr class="hover:bg-slate-50 transition-colors">
                <td class="py-2.5 px-3 font-mono font-bold text-slate-800">${v.plate_number}</td>
                <td class="py-2.5 px-3">
                    <span class="px-2 py-0.5 rounded text-[10px] font-bold ${
                        v.violation_type === 'GPS_SPOOF_TELEPORTATION' ? 'bg-amber-100 text-amber-900 border border-amber-300' :
                        (v.violation_type === 'OVERSPEEDING' ? 'bg-rose-100 text-rose-800 border border-rose-300' : 'bg-slate-100 text-slate-800')
                    }">
                        ${v.violation_type}
                    </span>
                </td>
                <td class="py-2.5 px-3 text-slate-700">${v.highway_name || 'Highway Corridor'}</td>
                <td class="py-2.5 px-3 font-mono font-bold ${v.speed_recorded > 110 ? 'text-rose-600' : 'text-slate-700'}">
                    ${v.speed_recorded ? `${v.speed_recorded} km/h` : 'N/A'}
                </td>
                <td class="py-2.5 px-3">
                    <span class="text-[10px] font-bold uppercase ${
                        v.severity === 'HIGH' ? 'text-rose-600' : 'text-amber-600'
                    }">${v.severity}</span>
                </td>
                <td class="py-2.5 px-3 text-slate-600 max-w-xs truncate" title="${v.ai_explanation || v.description}">
                    ${v.ai_explanation || v.description}
                </td>
                <td class="py-2.5 px-3 text-right">
                    <button onclick="inspectTripAi(${v.trip_id})" class="px-2.5 py-1 bg-purple-50 hover:bg-purple-100 text-purple-700 rounded text-[10px] font-bold border border-purple-200 transition-colors">
                        <i class="fa-solid fa-magnifying-glass-chart"></i> AI Audit
                    </button>
                </td>
            </tr>
        `).join('');
    } catch (e) {
        console.error("Violations load error:", e);
    }
}

// Toll Receipts Table
async function loadReceipts() {
    try {
        const res = await fetch('/api/govt/toll_receipts');
        const data = await res.json();
        const tbody = document.getElementById('receiptsTableBody');
        const list = data.receipts || [];

        if (list.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-slate-400">No toll transactions recorded yet.</td></tr>';
            return;
        }

        tbody.innerHTML = list.map(r => `
            <tr class="hover:bg-slate-50 transition-colors">
                <td class="py-2.5 px-3 font-mono font-bold text-slate-800">${r.receipt_number}</td>
                <td class="py-2.5 px-3 text-slate-700">
                    <span class="font-bold text-slate-800">${r.driver_name}</span>
                    <span class="text-[10px] text-slate-400 block font-mono">@${r.driver_username}</span>
                </td>
                <td class="py-2.5 px-3 font-mono font-bold text-slate-800">
                    ${r.plate_number} 
                    <span class="text-[10px] uppercase text-slate-400 font-sans">(${r.vehicle_type})</span>
                </td>
                <td class="py-2.5 px-3 text-slate-700 font-medium">${r.highway_name || 'Highway Corridor'}</td>
                <td class="py-2.5 px-3 font-mono">${r.distance_km ? r.distance_km.toFixed(2) : '0.00'} km</td>
                <td class="py-2.5 px-3 font-mono font-bold text-emerald-600">₹${r.amount.toFixed(2)}</td>
                <td class="py-2.5 px-3 text-slate-500 font-mono text-[11px]">${r.timestamp}</td>
                <td class="py-2.5 px-3">
                    <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                        ${r.payment_status || 'SETTLED'}
                    </span>
                </td>
            </tr>
        `).join('');
    } catch (e) {
        console.error("Receipts load error:", e);
    }
}

// Registered Vehicles Table
async function loadVehicles() {
    try {
        const res = await fetch('/api/govt/vehicles');
        const data = await res.json();
        const tbody = document.getElementById('vehiclesTableBody');
        const list = data.vehicles || [];

        if (list.length === 0) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-slate-400">No registered vehicles found.</td></tr>';
            return;
        }

        tbody.innerHTML = list.map(v => `
            <tr class="hover:bg-slate-50 transition-colors">
                <td class="py-2.5 px-3">
                    <span class="font-bold text-slate-800">${v.driver_name}</span>
                    <span class="text-[10px] text-slate-400 block font-mono">@${v.driver_username}</span>
                </td>
                <td class="py-2.5 px-3 text-slate-600 font-mono text-[11px]">${v.driver_phone || 'N/A'}</td>
                <td class="py-2.5 px-3 font-mono font-bold text-slate-800">${v.plate_number}</td>
                <td class="py-2.5 px-3 uppercase text-slate-600 font-semibold text-[11px]">${v.vehicle_type}</td>
                <td class="py-2.5 px-3 font-mono text-slate-600 text-[11px]">${v.fastag_id}</td>
                <td class="py-2.5 px-3 font-mono font-bold text-emerald-600">₹${v.balance.toFixed(2)}</td>
                <td class="py-2.5 px-3 text-slate-500 text-[11px]">${v.registered_at}</td>
            </tr>
        `).join('');
    } catch (e) {
        console.error("Vehicles load error:", e);
    }
}

// Audit Logs Table
async function loadAuditLogs() {
    try {
        const res = await fetch('/api/govt/audit_logs');
        const data = await res.json();
        const tbody = document.getElementById('auditTableBody');
        const list = data.logs || [];

        if (list.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center py-4 text-slate-400">No audit logs recorded yet.</td></tr>';
            return;
        }

        tbody.innerHTML = list.map(l => `
            <tr class="hover:bg-slate-50 transition-colors">
                <td class="py-2.5 px-3 text-slate-500 whitespace-nowrap">${l.timestamp}</td>
                <td class="py-2.5 px-3 font-bold ${
                    l.action.includes('DEBIT') ? 'text-emerald-700' : 
                    (l.action.includes('FLAG') ? 'text-rose-600' : 'text-blue-700')
                }">${l.action}</td>
                <td class="py-2.5 px-3 text-slate-700 font-sans">${l.username ? `@${l.username}` : 'System'}</td>
                <td class="py-2.5 px-3 text-slate-400">${l.ip_address}</td>
                <td class="py-2.5 px-3 text-slate-600 font-sans">${l.details}</td>
            </tr>
        `).join('');
    } catch (e) {
        console.error("Audit load error:", e);
    }
}

// Deep AI Trip Inspection
async function inspectTripAi(tripId) {
    if (!tripId) return;
    const modal = document.getElementById('aiAnalysisModal');
    const content = document.getElementById('aiModalContent');
    modal.classList.remove('hidden');
    content.innerHTML = `<span class="italic text-purple-600"><i class="fa-solid fa-spinner fa-spin mr-1"></i> Running Gemini AI algorithmic pattern inspection on Trip #${tripId}...</span>`;

    try {
        const res = await fetch(`/api/govt/ai_analyze_trip/${tripId}`, { method: 'POST' });
        const data = await res.json();
        content.innerText = data.analysis || "Analysis complete.";
    } catch (e) {
        content.innerText = "Error analyzing trip patterns.";
    }
}

function closeAiModal() {
    document.getElementById('aiAnalysisModal').classList.add('hidden');
}

// Tabs Switching
function switchTab(tabName) {
    const tabs = ['receipts', 'vehicles', 'violations', 'audit'];
    tabs.forEach(t => {
        const btn = document.getElementById(`tabBtn-${t}`);
        const content = document.getElementById(`tabContent-${t}`);
        if (!btn || !content) return;
        if (t === tabName) {
            btn.className = "px-5 py-3 border-b-2 border-emerald-500 text-emerald-600 flex items-center gap-2 whitespace-nowrap font-bold";
            content.classList.remove('hidden');
        } else {
            btn.className = "px-5 py-3 border-b-2 border-transparent text-slate-500 hover:text-slate-700 flex items-center gap-2 whitespace-nowrap font-bold";
            content.classList.add('hidden');
        }
    });
}


