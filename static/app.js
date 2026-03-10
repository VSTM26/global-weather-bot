/* ======================================================================
   WeatherBot – Global Storm Tracker
   Main Application JavaScript
   ====================================================================== */

(function () {
    "use strict";

    // =====================================================================
    //  STATE
    // =====================================================================
    const state = {
        storms: [],
        selectedStorm: null,
        map: null,
        stormMarkers: {},       // id → marker group
        trajectoryLayers: {},   // id → polyline
        historyLayers: {},      // id → historical path
        ttsEnabled: true,
        wsConnection: null,
        wsRetries: 0,
        filters: { region: "global", minCategory: 0, type: "" },
    };

    // =====================================================================
    //  DOM REFS
    // =====================================================================
    const $ = (sel) => document.querySelector(sel);
    const $$ = (sel) => document.querySelectorAll(sel);

    const dom = {
        loadingScreen: $("#loadingScreen"),
        scanFill: $("#scanFill"),
        stormCount: $("#stormCount"),
        maxWind: $("#maxWind"),
        lastUpdate: $("#lastUpdate"),
        stormList: $("#stormList"),
        stormDetail: $("#stormDetail"),
        detailContent: $("#detailContent"),
        announcer: $("#announcer"),
        announcerText: $("#announcerText"),
        alertModal: $("#alertModal"),
        sidebar: $("#stormSidebar"),
    };

    // =====================================================================
    //  MAP INITIALIZATION
    // =====================================================================
    function initMap() {
        state.map = L.map("map", {
            center: [20, 0],
            zoom: 3,
            minZoom: 2,
            maxZoom: 10,
            zoomControl: true,
            attributionControl: true,
            worldCopyJump: true,
        });

        // Dark-themed tile layer
        L.tileLayer(
            "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
            {
                attribution: '&copy; <a href="https://www.openstreetmap.org/">OSM</a> &copy; <a href="https://carto.com/">CARTO</a>',
                subdomains: "abcd",
                maxZoom: 19,
            }
        ).addTo(state.map);
    }

    // =====================================================================
    //  STORM RENDERING ON MAP
    // =====================================================================

function clearStormLayers() {
    Object.values(state.stormMarkers).forEach((group) => {
        state.map.removeLayer(group);
    });
    Object.values(state.trajectoryLayers).forEach((layer) => {
        state.map.removeLayer(layer);
    });
    Object.values(state.historyLayers).forEach((layer) => {
        state.map.removeLayer(layer);
    });
    state.stormMarkers = {};
    state.trajectoryLayers = {};
    state.historyLayers = {};
}

    function renderStorms(storms) {
        clearStormLayers();

        storms.forEach((storm) => {
            // Main storm marker with pulsing circle
            const size = Math.max(20, Math.min(60, storm.wind_speed / 3));
            const color = storm.color || "#38bdf8";

            // Create a custom divIcon with CSS animation
            const icon = L.divIcon({
                className: "",
                html: `
                    <div style="
                        width: ${size}px;
                        height: ${size}px;
                        position: relative;
                    ">
                        <div style="
                            width: 100%;
                            height: 100%;
                            border-radius: 50%;
                            background: radial-gradient(circle, ${color}44, ${color}11);
                            border: 2px solid ${color};
                            box-shadow: 0 0 ${size / 2}px ${color}66, inset 0 0 ${size / 3}px ${color}33;
                            animation: markerPulse 2s ease infinite;
                        "></div>
                        <div style="
                            position: absolute;
                            top: 50%;
                            left: 50%;
                            transform: translate(-50%, -50%);
                            width: ${size / 3}px;
                            height: ${size / 3}px;
                            background: ${color};
                            border-radius: 50%;
                            box-shadow: 0 0 8px ${color};
                        "></div>
                    </div>
                `,
                iconSize: [size, size],
                iconAnchor: [size / 2, size / 2],
            });

            const marker = L.marker([storm.lat, storm.lon], { icon }).addTo(state.map);

            // Popup content
            marker.bindPopup(createPopupContent(storm), {
                maxWidth: 280,
                className: "storm-popup-wrapper",
            });

            marker.on("click", () => showStormDetail(storm));

            state.stormMarkers[storm.id] = marker;

            // Trajectory line
            if (storm.trajectory && storm.trajectory.length > 0) {
                const points = [
                    [storm.lat, storm.lon],
                    ...storm.trajectory.map((t) => [t.lat, t.lon]),
                ];

                const trajectory = L.polyline(points, {
                    color: color,
                    weight: 2,
                    opacity: 0.5,
                    dashArray: "8, 8",
                }).addTo(state.map);

                state.trajectoryLayers[storm.id] = trajectory;

                // Add predicted position markers (small dots)
                storm.trajectory.forEach((t, i) => {
                    const dotSize = 8;
                    const opacity = 1 - i * 0.2;
                    const dotIcon = L.divIcon({
                        className: "",
                        html: `<div style="
                            width: ${dotSize}px;
                            height: ${dotSize}px;
                            background: ${color};
                            border-radius: 50%;
                            opacity: ${opacity};
                            box-shadow: 0 0 4px ${color};
                        "></div>`,
                        iconSize: [dotSize, dotSize],
                        iconAnchor: [dotSize / 2, dotSize / 2],
                    });

                    L.marker([t.lat, t.lon], { icon: dotIcon, interactive: false }).addTo(state.map);
                });
            }
            if (storm.history && storm.history.length > 1) {
                const historyPoints = storm.history.map((item) => ([item.lat, item.lon]));
                historyPoints.push([storm.lat, storm.lon]);
                const historyLine = L.polyline(historyPoints, {
                    color: color,
                    weight: 3,
                    opacity: 0.4,
                    dashArray: "6, 14",
                    className: "storm-history-line",
                }).addTo(state.map);
                state.historyLayers[storm.id] = historyLine;
            }
        });
    }

    function createPopupContent(storm) {
        return `
            <div class="storm-popup">
                <h3>🌀 ${storm.name || "Unknown Storm"}</h3>
                <span class="popup-category" style="background: ${storm.color || "#38bdf8"}">
                    ${storm.category_name || "Unknown"}
                </span>
                <div class="popup-stats">
                    <span class="popup-stat-label">Wind</span>
                    <span class="popup-stat-value">${storm.wind_speed} km/h</span>
                    <span class="popup-stat-label">Gusts</span>
                    <span class="popup-stat-value">${storm.wind_gusts} km/h</span>
                    <span class="popup-stat-label">Pressure</span>
                    <span class="popup-stat-value">${storm.pressure} hPa</span>
                    <span class="popup-stat-label">Region</span>
                    <span class="popup-stat-value">${storm.region}</span>
                </div>
                <div class="popup-btn" onclick="window.__showStormDetail('${storm.id}')">
                    View Details →
                </div>
            </div>
        `;
    }

    // Expose for popup onclick
    window.__showStormDetail = function (id) {
        const storm = state.storms.find((s) => s.id === id);
        if (storm) showStormDetail(storm);
    };

    // =====================================================================
    //  SIDEBAR - STORM LIST
    // =====================================================================

    function renderStormList(storms) {
        if (!storms.length) {
            dom.stormList.innerHTML = `
                <div class="storm-list-empty">
                    <span class="empty-icon">🛰️</span>
                    <p>No storms detected at this time.<br>The bot is continuously scanning...</p>
                </div>`;
            return;
        }

        dom.stormList.innerHTML = storms
            .sort((a, b) => (b.wind_speed || 0) - (a.wind_speed || 0))
            .map((s) => `
                <div class="storm-card" data-id="${s.id}"
                     style="--storm-color: ${s.color || '#38bdf8'}"
                     onclick="window.__showStormDetail('${s.id}')">
                    <div class="storm-card-header">
                        <span class="storm-card-name">🌀 ${s.name || "Unknown"}</span>
                        <span class="storm-card-category"
                              style="background: ${s.color || '#38bdf8'}">
                            Cat ${s.category}
                        </span>
                    </div>
                    <div class="storm-card-stats">
                        <div class="storm-card-stat">
                            <span class="storm-card-stat-value">${s.wind_speed}</span>
                            <span class="storm-card-stat-label">Wind km/h</span>
                        </div>
                        <div class="storm-card-stat">
                            <span class="storm-card-stat-value">${s.wind_gusts}</span>
                            <span class="storm-card-stat-label">Gusts km/h</span>
                        </div>
                        <div class="storm-card-stat">
                            <span class="storm-card-stat-value">${s.pressure}</span>
                            <span class="storm-card-stat-label">hPa</span>
                        </div>
                    </div>
                    <div class="storm-card-region">📍 ${s.region || "Unknown"} · ${s.lat}°, ${s.lon}°</div>
                </div>
            `)
            .join("");
    }

    // =====================================================================
    //  STORM DETAIL PANEL
    // =====================================================================

    function showStormDetail(storm) {
        state.selectedStorm = storm;

        // Fly to the storm
        state.map.flyTo([storm.lat, storm.lon], 5, { duration: 1.5 });

        let trajectoryHTML = "";
        if (storm.trajectory) {
            trajectoryHTML = `
                <div class="detail-trajectory">
                    <h3>📡 Predicted Path</h3>
                    ${storm.trajectory
                        .map(
                            (t) => `
                        <div class="trajectory-point">
                            <span class="dot"></span>
                            <span>+${t.hours}h → ${t.lat}°, ${t.lon}° · ~${t.wind_speed_est} km/h</span>
                        </div>
                    `
                        )
                        .join("")}
                </div>`;
        }

        dom.detailContent.innerHTML = `
            <div class="detail-header">
                <div class="detail-name">🌀 ${storm.name || "Unknown Storm"}</div>
                <span class="detail-category-badge" style="background: ${storm.color || '#38bdf8'}">
                    ${storm.category_name || "Unknown"}
                </span>
            </div>
            <div class="detail-stats">
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.wind_speed}</div>
                    <div class="detail-stat-label">Wind Speed (km/h)</div>
                </div>
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.wind_gusts}</div>
                    <div class="detail-stat-label">Wind Gusts (km/h)</div>
                </div>
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.pressure}</div>
                    <div class="detail-stat-label">Pressure (hPa)</div>
                </div>
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.precipitation}</div>
                    <div class="detail-stat-label">Precipitation (mm)</div>
                </div>
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.humidity}%</div>
                    <div class="detail-stat-label">Humidity</div>
                </div>
                <div class="detail-stat">
                    <div class="detail-stat-value">${storm.temperature}°C</div>
                    <div class="detail-stat-label">Temperature</div>
                </div>
            </div>
            <div style="margin-top: 12px; font-size: 12px; color: var(--text-secondary);">
                📍 ${storm.region} · ${storm.lat}°, ${storm.lon}° · Radius: ~${storm.radius_km} km
            </div>
            ${trajectoryHTML}
        `;

        dom.stormDetail.style.display = "block";
    }

    // =====================================================================
    //  HEADER STATS
    // =====================================================================

    function updateStats(storms) {
        dom.stormCount.textContent = storms.length;
        dom.maxWind.textContent = storms.length
            ? Math.round(Math.max(...storms.map((s) => s.wind_speed || 0)))
            : "--";
        dom.lastUpdate.textContent = new Date().toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
        });
    }

    // =====================================================================
    //  ROBOT ANNOUNCER (TTS)
    // =====================================================================

    function announce(text) {
        // Show visual announcer
        dom.announcerText.textContent = text;
        dom.announcer.style.display = "flex";

        // TTS
        if (state.ttsEnabled && "speechSynthesis" in window) {
            const utterance = new SpeechSynthesisUtterance(text);
            utterance.rate = 0.9;
            utterance.pitch = 0.8;
            utterance.volume = 0.8;

            // Try to use a nice voice
            const voices = speechSynthesis.getVoices();
            const preferred = voices.find(
                (v) =>
                    v.name.includes("Google") ||
                    v.name.includes("Samantha") ||
                    v.name.includes("Daniel")
            );
            if (preferred) utterance.voice = preferred;

            utterance.onend = () => {
                setTimeout(() => {
                    dom.announcer.style.display = "none";
                }, 2000);
            };

            speechSynthesis.speak(utterance);
        } else {
            // Hide after a few seconds if TTS disabled
            setTimeout(() => {
                dom.announcer.style.display = "none";
            }, 5000);
        }
    }

    function announceStorms(storms) {
        if (!storms.length) {
            announce("All clear. No significant storm systems detected globally.");
            return;
        }

        const severe = storms.filter((s) => (s.category || 0) >= 2);

        if (severe.length > 0) {
            const top = severe[0];
            announce(
                `Storm alert: ${severe.length} severe storm${severe.length > 1 ? "s" : ""} detected. ` +
                    `Strongest is ${top.name || "an unnamed system"}, a ${top.category_name} ` +
                    `with winds of ${Math.round(top.wind_speed)} kilometers per hour ` +
                    `in the ${top.region}.`
            );
        } else {
            announce(
                `${storms.length} storm system${storms.length > 1 ? "s" : ""} currently being tracked globally. ` +
                    `No major hurricanes at this time.`
            );
        }
    }

    // =====================================================================
    //  DESKTOP NOTIFICATIONS
    // =====================================================================

    function requestNotificationPermission() {
        if ("Notification" in window && Notification.permission === "default") {
            Notification.requestPermission();
        }
    }

    function sendDesktopNotification(storm) {
        if ("Notification" in window && Notification.permission === "granted") {
            new Notification(`🌀 ${storm.name || "Storm Alert"}`, {
                body: `${storm.category_name} — Wind: ${storm.wind_speed} km/h\nRegion: ${storm.region}`,
                icon: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🌀</text></svg>",
            });
        }
    }

    // =====================================================================
    //  WEBSOCKET CONNECTION
    // =====================================================================

    function connectWebSocket() {
        const protocol = location.protocol === "https:" ? "wss:" : "ws:";
        const url = `${protocol}//${location.host}/ws/storms`;

        try {
            state.wsConnection = new WebSocket(url);

            state.wsConnection.onopen = () => {
                console.log("🔌 WebSocket connected");
                state.wsRetries = 0;
            };

            state.wsConnection.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    if (data.type === "storm_update") {
                        handleStormUpdate(data);
                    }
                } catch (e) {
                    console.error("WS parse error:", e);
                }
            };

            state.wsConnection.onclose = () => {
                console.log("🔌 WebSocket disconnected, retrying...");
                const delay = Math.min(1000 * 2 ** state.wsRetries, 30000);
                state.wsRetries++;
                setTimeout(connectWebSocket, delay);
            };

            state.wsConnection.onerror = (err) => {
                console.error("WS error:", err);
            };
        } catch (e) {
            console.error("WS connection failed:", e);
            // Fallback to polling
            setTimeout(pollStorms, 5000);
        }
    }

    // =====================================================================
    //  HTTP POLLING FALLBACK
    // =====================================================================

    async function pollStorms() {
        try {
            const resp = await fetch("/api/storms");
            const data = await resp.json();
            handleStormUpdate(data);
        } catch (e) {
            console.warn("Poll error:", e);
        }
        setTimeout(pollStorms, 60000);
    }

    // =====================================================================
    //  STORM UPDATE HANDLER
    // =====================================================================

    let firstUpdate = true;

    function handleStormUpdate(payload) {
        const storms = payload.storms || [];
        let filtered = storms;

        const f = state.filters;
        if (f.region && f.region !== "global") {
            const regionBounds = {
                atlantic: { lonMin: -100, lonMax: 0, latMin: 0, latMax: 60 },
                pacific: { lonMin: 100, lonMax: 180, latMin: 0, latMax: 60 },
                indian: { lonMin: 40, lonMax: 100, latMin: -30, latMax: 30 },
                southern: { lonMin: -180, lonMax: 180, latMin: -60, latMax: 0 },
            };
            const b = regionBounds[f.region];
            if (b) {
                filtered = filtered.filter(
                    (s) =>
                        s.lon >= b.lonMin &&
                        s.lon <= b.lonMax &&
                        s.lat >= b.latMin &&
                        s.lat <= b.latMax
                );
            }
        }

        if (f.minCategory > 0) {
            filtered = filtered.filter((s) => (s.category || 0) >= f.minCategory);
        }

        if (f.type) {
            filtered = filtered.filter(
                (s) => (s.type || "").toLowerCase() === f.type.toLowerCase()
            );
        }

        state.storms = filtered;
        renderStorms(filtered);
        renderStormList(filtered);
        updateStats(filtered);

        // Announce on first load
        if (firstUpdate) {
            firstUpdate = false;
            setTimeout(() => announceStorms(filtered), 2000);
        }
        if (payload.alerts?.length) {
            payload.alerts.forEach((alert) => announce(alert.message));
        }

        // Desktop notifications for new severe storms
        const severe = filtered.filter((s) => (s.category || 0) >= 3);
        severe.forEach((s) => sendDesktopNotification(s));
    }

    // =====================================================================
    //  FILTER CONTROLS
    // =====================================================================

    function initFilters() {
        $("#btnApplyFilter").addEventListener("click", () => {
            state.filters.region = $("#filterRegion").value;
            state.filters.minCategory = parseInt($("#filterCategory").value, 10);
            state.filters.type = $("#filterType").value;

            // Re-fetch and re-render with new filters
            pollStorms();
        });
    }

    // =====================================================================
    //  SIDEBAR TOGGLE
    // =====================================================================

    function initSidebar() {
        $("#btnToggleSidebar").addEventListener("click", () => {
            dom.sidebar.classList.toggle("collapsed");
        });
    }

    // =====================================================================
    //  HEADER BUTTONS
    // =====================================================================

    function initHeaderButtons() {
        // TTS toggle
        $("#btnTTS").addEventListener("click", () => {
            state.ttsEnabled = !state.ttsEnabled;
            $("#btnTTS").classList.toggle("active", state.ttsEnabled);
            announce(
                state.ttsEnabled
                    ? "Voice announcements enabled."
                    : "Voice announcements disabled."
            );
        });
        // Set initial state
        $("#btnTTS").classList.add("active");

        // Alert config modal
        $("#btnAlerts").addEventListener("click", () => {
            dom.alertModal.style.display = "flex";
        });
        $("#btnCloseModal").addEventListener("click", () => {
            dom.alertModal.style.display = "none";
        });

        // Save alert config
        $("#btnSaveConfig").addEventListener("click", async () => {
            const config = {
                browser_tts: $("#cfgTTS").checked,
                desktop_notifications: $("#cfgDesktop").checked,
                min_category_alert: parseInt($("#cfgMinCategory").value, 10),
                discord_webhook_url: $("#cfgDiscordUrl").value,
                telegram_bot_token: $("#cfgTelegramToken").value,
                telegram_chat_id: $("#cfgTelegramChat").value,
            };

            try {
                await fetch("/api/alerts/config", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(config),
                });

                state.ttsEnabled = config.browser_tts;
                dom.alertModal.style.display = "none";
                announce("Alert configuration saved.");
            } catch (e) {
                console.error("Config save error:", e);
            }
        });

        // Close detail panel
        $("#btnCloseDetail").addEventListener("click", () => {
            dom.stormDetail.style.display = "none";
            state.selectedStorm = null;
        });

        // Fullscreen
        $("#btnFullscreen").addEventListener("click", () => {
            if (!document.fullscreenElement) {
                document.documentElement.requestFullscreen();
            } else {
                document.exitFullscreen();
            }
        });
    }

    // =====================================================================
    //  LOADING SCREEN
    // =====================================================================

    function animateLoading() {
        let progress = 0;
        const interval = setInterval(() => {
            progress += Math.random() * 15 + 5;
            if (progress > 100) progress = 100;
            dom.scanFill.style.width = progress + "%";

            if (progress >= 100) {
                clearInterval(interval);
                setTimeout(() => {
                    dom.loadingScreen.classList.add("hidden");
                }, 400);
            }
        }, 200);
    }

    // =====================================================================
    //  INITIALIZATION
    // =====================================================================

    function init() {
        animateLoading();
        initMap();
        initFilters();
        initSidebar();
        initHeaderButtons();
        requestNotificationPermission();

        // Connect WebSocket for live updates
        connectWebSocket();

        // Also do an immediate HTTP poll as fallback
        setTimeout(pollStorms, 3000);

        // Load voices for TTS
        if ("speechSynthesis" in window) {
            speechSynthesis.getVoices();
        }
    }

    // Wait for DOM
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
