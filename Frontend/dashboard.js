// ==========================================
// KONFIGURASI
// ==========================================

const API_URL = "/api/dashboard";
const REFRESH_INTERVAL = 5000;

let firstLoad = true;
let dashboardLoading = false;

let knownDetectionIds = new Set();
let notificationHistory = [];
let unreadCount = 0;

let activeHlsPlayers = [];
let lastCameraSignature = "";

const $ = (id) => document.getElementById(id);


// ==========================================
// JAM DAN TANGGAL
// ==========================================

function updateClock() {

    const clock = $("current-date");

    if (!clock) return;

    const now = new Date();

    const date = new Intl.DateTimeFormat("id-ID", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false
    }).format(now);

    clock.textContent = date.replaceAll(",", " | ");

}


// ==========================================
// MENCEGAH HTML INJECTION
// ==========================================

function escapeHtml(value) {

    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);

}


// ==========================================
// STATUS KONEKSI API
// ==========================================

function updateConnectionStatus(connected) {

    const statusText = document.querySelector(
        ".system-status span"
    );

    const statusDot = document.querySelector(
        ".system-status i"
    );

    if (statusText) {

        statusText.textContent = connected
            ? "System Online"
            : "API Disconnected";

        statusText.style.color = connected
            ? "var(--green)"
            : "var(--red)";

    }

    if (statusDot) {

        statusDot.style.background = connected
            ? "var(--green)"
            : "var(--red)";

        statusDot.style.boxShadow = connected
            ? "0 0 9px rgba(53,214,154,.65)"
            : "0 0 9px rgba(255,95,101,.65)";

    }

}


// ==========================================
// STATUS KARTU SECURITY
// Hijau   : semua kamera online
// Oranye  : sebagian kamera online
// Merah   : semua kamera offline / server putus
// ==========================================

function updateSecurityStatus(stats, connected = true) {

    const card = $("security-card");
    const text = $("security-text");

    if (!card || !text) return;

    let state = "ok";
    let label = "Monitoring aktif";

    if (!connected) {

        state = "danger";
        label = "Server tidak terhubung";

    } else {

        const total = Number(stats?.total_cameras ?? 0);
        const online = Number(stats?.online_cameras ?? 0);

        if (online === 0) {

            state = "danger";
            label = "Semua kamera offline";

        } else if (online < total) {

            state = "warning";
            label = `${online} dari ${total} kamera aktif`;

        }

    }

    card.classList.remove("is-ok", "is-warning", "is-danger");
    card.classList.add(`is-${state}`);

    text.textContent = label;

}


// ==========================================
// SIDEBAR BUKA DAN TUTUP
// ==========================================

function initializeSidebar() {

    const shell = $("app-shell");
    const toggleButton = $("sidebar-toggle");

    if (!shell || !toggleButton) return;


    // Membaca status sidebar sebelumnya
    let savedState = null;

    try {

        savedState = localStorage.getItem(
            "cctv-sidebar-collapsed"
        );

    } catch (error) {

        console.warn(
            "Tidak dapat membaca pengaturan sidebar:",
            error
        );

    }


    // Jika belum pernah diatur:
    // Sidebar otomatis mengecil pada layar kecil.
    if (savedState === "true") {

        shell.classList.add("sidebar-collapsed");

    } else if (
        savedState === null &&
        window.matchMedia("(max-width: 850px)").matches
    ) {

        shell.classList.add("sidebar-collapsed");

    } else {

        shell.classList.remove("sidebar-collapsed");

    }


    // Memperbarui tampilan tombol
    function updateSidebarButton() {

        const isCollapsed =
            shell.classList.contains("sidebar-collapsed");

        toggleButton.setAttribute(
            "aria-expanded",
            String(!isCollapsed)
        );

        toggleButton.setAttribute(
            "aria-label",
            isCollapsed ? "Buka sidebar" : "Tutup sidebar"
        );

        toggleButton.title =
            isCollapsed ? "Buka sidebar" : "Tutup sidebar";

    }


    // Klik untuk membuka atau menutup
    toggleButton.addEventListener("click", () => {

        shell.classList.toggle("sidebar-collapsed");

        const isCollapsed =
            shell.classList.contains("sidebar-collapsed");


        // Simpan pengaturan
        try {

            localStorage.setItem(
                "cctv-sidebar-collapsed",
                String(isCollapsed)
            );

        } catch (error) {

            console.warn(
                "Pengaturan sidebar tidak dapat disimpan:",
                error
            );

        }

        updateSidebarButton();

    });


    updateSidebarButton();

}


// ==========================================
// TAMPILAN ACTIVITY LOG (satu halaman, tanpa pindah URL)
// ==========================================

const ACTIVITIES_URL = "/api/activities";
const ACTIVITY_PAGE_SIZE = 15;

let currentView = "dashboard";
let allActivities = [];
let activityPage = 1;


function filteredActivities() {

    const camera = $("filter-camera").value;
    const status = $("filter-status").value;
    const keyword = $("filter-search").value.trim().toLowerCase();

    return allActivities.filter((item) => {

        if (camera && item.camera !== camera) return false;

        if (status && item.status !== status) return false;

        if (keyword) {

            const text = `${item.event} ${item.object} ${item.camera}`
                .toLowerCase();

            if (!text.includes(keyword)) return false;

        }

        return true;

    });

}


function renderFullLog() {

    const rows = filteredActivities();

    const totalPages = Math.max(
        1,
        Math.ceil(rows.length / ACTIVITY_PAGE_SIZE)
    );

    activityPage = Math.min(Math.max(activityPage, 1), totalPages);

    const start = (activityPage - 1) * ACTIVITY_PAGE_SIZE;
    const view = rows.slice(start, start + ACTIVITY_PAGE_SIZE);

    $("log-total").textContent = `${rows.length} aktivitas`;

    if (!view.length) {

        $("log-body").innerHTML = `
            <tr>
                <td colspan="6" class="empty-row">
                    Belum ada aktivitas.
                </td>
            </tr>
        `;

    } else {

        $("log-body").innerHTML = view.map((item) => {

            const warning = item.status === "Perhatian";

            return `
                <tr>
                    <td>${escapeHtml(item.date || "-")}</td>
                    <td>${escapeHtml(item.time || "-")}</td>
                    <td>${escapeHtml(item.camera || "-")}</td>
                    <td>${escapeHtml(item.event || "-")}</td>
                    <td>${escapeHtml(item.object || "-")}</td>
                    <td>
                        <span class="status-pill ${warning ? "warning" : ""}">
                            ${escapeHtml(item.status || "-")}
                        </span>
                    </td>
                </tr>
            `;

        }).join("");

    }

    $("page-info").textContent = rows.length
        ? `Menampilkan ${start + 1}–${start + view.length} dari ${rows.length}`
        : "Tidak ada data";

    $("prev-page").disabled = activityPage <= 1;
    $("next-page").disabled = activityPage >= totalPages;

}


function fillCameraFilter(cameras) {

    const select = $("filter-camera");

    if (!select || !Array.isArray(cameras)) return;

    // Dibuat sekali saja supaya pilihan pengguna tidak hilang saat refresh
    if (select.options.length > 1) return;

    cameras.forEach((name) => {

        const option = document.createElement("option");

        option.value = name;
        option.textContent = name;

        select.appendChild(option);

    });

}


async function loadAllActivities() {

    try {

        const response = await fetch(ACTIVITIES_URL, {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error(`HTTP Error: ${response.status}`);
        }

        const data = await response.json();

        allActivities = Array.isArray(data.activities)
            ? data.activities
            : [];

        fillCameraFilter(data.cameras);

        renderFullLog();

    } catch (error) {

        console.error("Gagal mengambil seluruh aktivitas:", error);

        $("log-body").innerHTML = `
            <tr>
                <td colspan="6" class="empty-row">
                    Gagal memuat data. Pastikan server berjalan.
                </td>
            </tr>
        `;

    }

}


const VIEW_TEXT = {

    dashboard: {
        title: "Dashboard",
        subtitle: "Pantau kondisi kamera dan aktivitas secara langsung."
    },

    activity: {
        title: "Activity Log",
        subtitle: "Seluruh riwayat aktivitas kamera dan deteksi objek."
    },

    settings: {
        title: "Settings",
        subtitle: "Atur notifikasi dan tampilan dashboard."
    }

};


function showView(name) {

    if (!VIEW_TEXT[name]) name = "dashboard";

    const target = $(`view-${name}`);

    if (!target) return;

    const changed = currentView !== name;

    Object.keys(VIEW_TEXT).forEach((key) => {

        const view = $(`view-${key}`);

        if (!view) return;

        view.classList.remove("slide-in-left", "slide-in-right");

        view.hidden = key !== name;

    });

    // Animasi geser: ke kanan saat membuka Activity Log atau Pengaturan,
    // ke kiri saat kembali ke Dashboard.
    if (changed) {

        void target.offsetWidth;

        target.classList.add(
            name === "dashboard" ? "slide-in-left" : "slide-in-right"
        );

    }

    currentView = name;

    const title = $("page-title");
    const subtitle = $("page-subtitle");

    if (title) title.textContent = VIEW_TEXT[name].title;

    if (subtitle) subtitle.textContent = VIEW_TEXT[name].subtitle;

    if (name === "activity") {

        window.scrollTo({ top: 0 });

        loadAllActivities();

    } else if (name === "settings" && changed) {

        window.scrollTo({ top: 0 });

    }

}


function handleRoute() {

    const hash = window.location.hash;

    if (hash === "#activity") {

        showView("activity");

    } else if (hash === "#settings") {

        showView("settings");

    } else {

        showView("dashboard");

        // Menu Live Camera / AI Detection: geser ke bagian terkait
        if (hash.length > 1) {

            const section = document.getElementById(hash.slice(1));

            if (section) {

                requestAnimationFrame(() => {
                    section.scrollIntoView({
                        behavior: "smooth",
                        block: "start"
                    });
                });

            }

        }

    }

    // Menandai menu yang sedang aktif
    const current = hash || "#dashboard";

    document.querySelectorAll(".nav-link").forEach((link) => {

        link.classList.toggle(
            "active",
            link.getAttribute("href") === current
        );

    });

}


function initializeActivityView() {

    ["filter-camera", "filter-status"].forEach((id) => {

        const element = $(id);

        if (!element) return;

        element.addEventListener("change", () => {
            activityPage = 1;
            renderFullLog();
        });

    });

    const search = $("filter-search");

    if (search) {

        search.addEventListener("input", () => {
            activityPage = 1;
            renderFullLog();
        });

    }

    const prev = $("prev-page");
    const next = $("next-page");

    if (prev) {

        prev.addEventListener("click", () => {
            activityPage--;
            renderFullLog();
        });

    }

    if (next) {

        next.addEventListener("click", () => {
            activityPage++;
            renderFullLog();
        });

    }

    const back = $("back-to-dashboard");

    if (back) {

        back.addEventListener("click", () => {
            window.location.hash = "#dashboard";
        });

    }

}


// ==========================================
// PENGATURAN: POP-UP ALERT BISA DIHIDUPKAN / DIMATIKAN
// ==========================================

const TOAST_SETTING_KEY = "cctv-toast-enabled";

let toastEnabled = true;


function loadSettings() {

    try {

        const saved = localStorage.getItem(TOAST_SETTING_KEY);

        if (saved !== null) {
            toastEnabled = saved === "true";
        }

    } catch (error) {

        console.warn("Tidak dapat membaca pengaturan:", error);

    }

}


function applyToastSetting() {

    const toggle = $("toast-toggle");
    const state = $("toast-state");

    if (toggle) toggle.checked = toastEnabled;

    if (state) {

        state.textContent = toastEnabled ? "Aktif" : "Nonaktif";

        state.classList.toggle("off", !toastEnabled);

    }

    // Jika dimatikan, pop-up yang sedang tampil ikut dihapus
    if (!toastEnabled) {

        const container = $("toast-container");

        if (container) container.innerHTML = "";

    }

}


function setToastEnabled(enabled) {

    toastEnabled = enabled;

    try {

        localStorage.setItem(TOAST_SETTING_KEY, String(enabled));

    } catch (error) {

        console.warn("Pengaturan tidak dapat disimpan:", error);

    }

    applyToastSetting();

}


function initializeSettings() {

    loadSettings();

    applyToastSetting();

    const toggle = $("toast-toggle");

    if (toggle) {

        toggle.addEventListener("change", () => {
            setToastEnabled(toggle.checked);
        });

    }

    // Tombol contoh: selalu tampil, walaupun pop-up dimatikan
    const testButton = $("toast-test");

    if (testButton) {

        testButton.addEventListener("click", () => {

            const now = new Date();

            showToast({
                object: "Orang",
                camera: "CCTV 01",
                confidence: 95.0,
                quantity: 1,
                date: new Intl.DateTimeFormat("id-ID", {
                    day: "2-digit", month: "short", year: "numeric"
                }).format(now),
                time: now.toLocaleTimeString("id-ID", { hour12: false })
            });

        });

    }

    const back = $("back-from-settings");

    if (back) {

        back.addEventListener("click", () => {
            window.location.hash = "#dashboard";
        });

    }

}


// ==========================================
// NAVIGASI SIDEBAR
// ==========================================

function initializeNavigation() {

    window.addEventListener("hashchange", handleRoute);

    handleRoute();

}


// ==========================================
// MENAMPILKAN SEMUA CCTV
// ==========================================

function renderCameras(cameras) {

    const container = $("camera-grid");

    if (!container || !Array.isArray(cameras)) return;


    const signature = JSON.stringify(

        cameras.map((camera) => ({
            id: camera.id,
            name: camera.name,
            location: camera.location,
            status: camera.status,
            stream_url: camera.stream_url
        }))

    );


    // Tidak membuat ulang video apabila data kamera
    // tidak mengalami perubahan.
    if (signature === lastCameraSignature) return;

    lastCameraSignature = signature;


    container.innerHTML = cameras.map((camera, index) => {

        const offline =
            String(camera.status).toLowerCase() !== "online";

        let screenContent = "";

        const channel = String(index + 1).padStart(2, "0");


        if (offline) {

            screenContent = `
                <div class="no-stream">
                    KAMERA OFFLINE
                </div>
            `;

        } else if (camera.stream_url) {

            screenContent = `
                <video
                    class="camera-video"
                    id="cctv-video-${index}"
                    autoplay
                    muted
                    playsinline>
                </video>
            `;

        } else {

            screenContent = `
                <div class="no-stream">
                    STREAM BELUM TERHUBUNG
                </div>
            `;

        }


        return `

            <article class="camera-card ${offline ? "offline" : ""}">

                <div class="camera-head">

                    <span class="channel-badge">${channel}</span>

                    <div class="camera-info">

                        <strong>${escapeHtml(camera.name)}</strong>

                        <small>
                            <svg viewBox="0 0 24 24" fill="none"
                                 stroke="currentColor" stroke-width="2"
                                 stroke-linecap="round" stroke-linejoin="round"
                                 aria-hidden="true">
                                <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/>
                                <circle cx="12" cy="10" r="3"/>
                            </svg>
                            ${escapeHtml(camera.location || "Lokasi belum diatur")}
                        </small>

                    </div>

                    <span class="camera-status">

                        <span class="camera-status-dot"></span>

                        <span class="camera-state">
                            ${offline ? "Offline" : "Online"}
                        </span>

                    </span>

                </div>

                <div class="camera-screen ${offline ? "offline-screen" : ""}">

                    ${screenContent}

                </div>

                <div class="camera-foot">

                    <span>CH ${channel}</span>

                    <span>${offline ? "NO SIGNAL" : "LIVE FEED"}</span>

                </div>

            </article>

        `;

    }).join("");


    connectHlsStreams(cameras);

}


// ==========================================
// MENGHUBUNGKAN STREAM HLS
// ==========================================

function connectHlsStreams(cameras) {

    // Menghentikan player lama sebelum membuat player baru
    activeHlsPlayers.forEach((player) => {

        try {

            player.destroy();

        } catch (error) {

            console.warn(
                "Gagal menghentikan HLS:",
                error
            );

        }

    });

    activeHlsPlayers = [];


    cameras.forEach((camera, index) => {

        if (
            String(camera.status).toLowerCase() !== "online" ||
            !camera.stream_url
        ) {

            return;

        }


        const video = document.getElementById(
            `cctv-video-${index}`
        );

        if (!video) return;


        // Browser yang mendukung HLS.js
        if (
            window.Hls &&
            window.Hls.isSupported()
        ) {

            const player = new window.Hls();

            player.loadSource(camera.stream_url);

            player.attachMedia(video);

            activeHlsPlayers.push(player);


            player.on(
                window.Hls.Events.ERROR,
                (event, data) => {

                    console.error(
                        `HLS Error ${camera.name}:`,
                        data
                    );

                }
            );

        }


        // Browser dengan native HLS
        else if (
            video.canPlayType(
                "application/vnd.apple.mpegurl"
            )
        ) {

            video.src = camera.stream_url;

        }

    });

}


// ==========================================
// MEMPERBARUI STATISTIK
// ==========================================

function renderStats(stats) {

    stats = stats || {};


    const totalCameras = Number(
        stats.total_cameras ?? 0
    );

    const onlineCameras = Number(
        stats.online_cameras ?? 0
    );

    const people = Number(
        stats.people ?? 0
    );

    const motor = Number(
        stats.motorcycles ?? 0
    );

    const car = Number(
        stats.cars ?? 0
    );


    const totalVehicles = motor + car;

    // Grafik "Deteksi Objek" memakai total satu hari penuh,
    // bukan jumlah objek yang sedang terlihat saat ini.
    const today = stats.today || {};
    const dayPeople = Number(today.people ?? people);
    const dayMotor = Number(today.motorcycles ?? motor);
    const dayCar = Number(today.cars ?? car);

    const totalDetections = dayPeople + dayMotor + dayCar;


    // Statistik bagian atas
    if ($("total-cameras")) {
        $("total-cameras").textContent = totalCameras;
    }

    if ($("online-cameras")) {
        $("online-cameras").textContent = onlineCameras;
    }

    if ($("people-count")) {
        $("people-count").textContent = people;
    }

    if ($("vehicle-count")) {
        $("vehicle-count").textContent = totalVehicles;
    }


    // Menghitung persentase grafik
    const p = totalDetections
        ? Math.round(dayPeople / totalDetections * 100)
        : 0;

    const m = totalDetections
        ? Math.round(dayMotor / totalDetections * 100)
        : 0;

    const c = totalDetections
        ? 100 - p - m
        : 0;


    if ($("detection-total")) {
        $("detection-total").textContent = totalDetections;
    }

    if ($("legend-people")) {
        $("legend-people").textContent = `${p}%`;
    }

    if ($("legend-motor")) {
        $("legend-motor").textContent = `${m}%`;
    }

    if ($("legend-car")) {
        $("legend-car").textContent = `${c}%`;
    }


    // Memperbarui diagram donat
    const donut = $("donut-chart");

    if (donut) {

        donut.style.background = totalDetections

            ? `conic-gradient(
                var(--accent) 0 ${p}%,
                var(--orange) ${p}% ${p + m}%,
                var(--purple) ${p + m}% 100%
            )`

            : "#394554";

    }

}


// ==========================================
// MENYESUAIKAN NAMA OBJEK
// ==========================================

function objectLabel(object) {

    const labels = {

        Orang: "Orang",
        Motor: "Motor",
        Mobil: "Mobil",

        person: "Orang",
        motorcycle: "Motor",
        car: "Mobil",

        Person: "Orang",
        Motorcycle: "Motor",
        Car: "Mobil"

    };

    return labels[object] || object || "Objek";

}


// ==========================================
// GAMBAR CCTV PADA REAL-TIME ALERT
// ==========================================

function updateAlertImage(latest) {

    const image = $("featured-image");
    const crosshair = document.querySelector(".preview-crosshair");

    if (!image) return;

    const src = latest && latest.image ? latest.image : "";

    // Jika foto gagal dimuat, kembali ke tanda "+"
    image.onerror = () => {

        image.dataset.failed = src;
        image.hidden = true;

        if (crosshair) crosshair.hidden = false;

    };

    if (src && image.dataset.failed !== src) {

        if (image.getAttribute("src") !== src) {
            image.src = src;
        }

        image.hidden = false;

        if (crosshair) crosshair.hidden = true;

    } else {

        image.hidden = true;

        if (crosshair) crosshair.hidden = false;

    }

}


// ==========================================
// REAL-TIME ALERT PADA PANEL
// ==========================================

function renderAlerts(detections) {

    if (!Array.isArray(detections)) {
        detections = [];
    }


    const alertCount = $("alert-count");

    if (alertCount) {
        alertCount.textContent = detections.length;
    }


    const latest = detections[0];

    updateAlertImage(latest);


    if (latest) {

        if ($("featured-object")) {

            $("featured-object").textContent =
                `${objectLabel(latest.object)} terdeteksi`;

        }

        if ($("featured-camera")) {

            $("featured-camera").textContent =
                latest.camera || "Kamera tidak diketahui";

        }

        if ($("featured-confidence")) {

            $("featured-confidence").textContent =
                `Confidence: ${Number(latest.confidence || 0).toFixed(1)}%`;

        }

        if ($("featured-time")) {

            $("featured-time").textContent =
                `${latest.date || ""} ${latest.time || ""}`.trim();

        }

    } else {

        if ($("featured-object")) {
            $("featured-object").textContent = "Belum ada deteksi";
        }

        if ($("featured-camera")) {
            $("featured-camera").textContent =
                "Menunggu aktivitas kamera";
        }

        if ($("featured-confidence")) {
            $("featured-confidence").textContent = "-";
        }

        if ($("featured-time")) {
            $("featured-time").textContent = "-";
        }

    }


    // Menampilkan tiga riwayat terbaru
    const alertList = $("alert-list");

    if (alertList) {

        alertList.innerHTML = detections
            .slice(1, 4)
            .map((item) => `

                <div class="alert-list-item">

                    <i></i>

                    <span>
                        ${escapeHtml(objectLabel(item.object))}
                        ·
                        ${escapeHtml(item.camera || "-")}
                    </span>

                    <small>
                        ${escapeHtml(item.time || "")}
                    </small>

                </div>

            `).join("");

    }


    // Tombol Lihat Detail membuka dropdown notifikasi
    const detailButton = $("open-alert");

    if (detailButton) {

        detailButton.onclick = () => {

            // Lonceng ada di bagian atas halaman
            window.scrollTo({ top: 0, behavior: "smooth" });

            const dropdown = $("notification-dropdown");

            if (dropdown && dropdown.hidden) {
                openNotificationDropdown();
            }

        };

    }

}


// ==========================================
// ACTIVITY LOG
// ==========================================

function renderActivity(activities) {

    const body = $("activity-body");

    if (!body) return;

    if (!Array.isArray(activities)) {
        activities = [];
    }

    // Dashboard hanya menampilkan 5 aktivitas terbaru.
    // Semua riwayat ada di halaman /activity.
    activities = activities.slice(0, 5);


    if (!activities.length) {

        body.innerHTML = `
            <tr>
                <td colspan="5" class="empty-row">
                    Belum ada aktivitas.
                </td>
            </tr>
        `;

        return;

    }


    body.innerHTML = activities.map((item) => {

        const warning = item.status === "Perhatian";

        return `

            <tr>

                <td>
                    ${escapeHtml(item.time || "-")}
                </td>

                <td>
                    ${escapeHtml(item.camera || "-")}
                </td>

                <td>
                    ${escapeHtml(item.event || "-")}
                </td>

                <td>
                    ${escapeHtml(item.object || "-")}
                </td>

                <td>

                    <span class="status-pill ${warning ? "warning" : ""}">
                        ${escapeHtml(item.status || "-")}
                    </span>

                </td>

            </tr>

        `;

    }).join("");

}


// ==========================================
// ANGKA NOTIFIKASI PADA LONCENG
// ==========================================

function updateNotificationBadge() {

    const badge = $("notification-badge");

    if (!badge) return;


    badge.textContent = unreadCount > 9
        ? "9+"
        : unreadCount;


    badge.hidden = unreadCount === 0;

}


// ==========================================
// RIWAYAT NOTIFIKASI
// ==========================================

function renderNotificationDropdown() {

    const container = $("notification-items");

    if (!container) return;


    if (!notificationHistory.length) {

        container.innerHTML = `
            <div class="notification-empty">
                Belum ada notifikasi.
            </div>
        `;

        return;

    }


    container.innerHTML = notificationHistory
        .slice(0, 15)
        .map((item) => `

            <div class="notification-item">

                <div class="notification-item-icon">
                    🔔
                </div>

                <div class="notification-item-content">

                    <strong>
                        ${escapeHtml(objectLabel(item.object))}
                        terdeteksi
                    </strong>

                    <p>
                        ${escapeHtml(item.camera || "-")}
                        · Confidence:
                        ${Number(item.confidence || 0).toFixed(1)}%
                    </p>

                    <small>
                        ${escapeHtml(item.date || "")}
                        ${escapeHtml(item.time || "")}
                    </small>

                </div>

            </div>

        `).join("");

}


// ==========================================
// MEMBUKA / MENUTUP DROPDOWN NOTIFIKASI
// ==========================================

function openNotificationDropdown() {

    const dropdown = $("notification-dropdown");

    const button = $("notification-button");

    if (!dropdown || !button) return;


    const isOpening = dropdown.hidden;

    dropdown.hidden = !isOpening;


    button.setAttribute(
        "aria-expanded",
        String(isOpening)
    );


    if (isOpening) {

        // Notifikasi dianggap sudah dibaca
        unreadCount = 0;

        updateNotificationBadge();

        renderNotificationDropdown();

    }

}


// ==========================================
// TOAST NOTIFICATION
// ==========================================

function showToast(item) {

    const container = $("toast-container");

    if (!container) return;


    const toast = document.createElement("article");

    toast.className = "toast-notification";


    toast.innerHTML = `

        <div class="toast-icon">
            🔔
        </div>

        <div class="toast-content">

            <div class="toast-topline">

                <strong>NOTIFIKASI DETEKSI</strong>

                <span class="toast-new-label">
                    BARU
                </span>

            </div>


            <p class="toast-title">
                ${escapeHtml(objectLabel(item.object))}
                terdeteksi
            </p>


            <p class="toast-description">

                ${escapeHtml(item.camera || "-")}

                · Confidence:

                ${Number(item.confidence || 0).toFixed(1)}%

                · Jumlah:

                ${escapeHtml(item.quantity ?? 1)}

            </p>


            <p class="toast-description">

                ${escapeHtml(item.date || "")}

                ${escapeHtml(item.time || "")}

            </p>

        </div>


        <button
            type="button"
            class="toast-close"
            aria-label="Tutup notifikasi"
        >
            ×
        </button>

    `;


    // Menambahkan toast baru di atas
    container.prepend(toast);


    // Tombol X
    const closeButton = toast.querySelector(".toast-close");

    if (closeButton) {

        closeButton.addEventListener("click", () => {
            removeToast(toast);
        });

    }


    // Toast menghilang otomatis setelah 6 detik
    setTimeout(() => {
        removeToast(toast);
    }, 6000);


    // Maksimal tiga toast tampil bersamaan
    while (container.children.length > 3) {

        container.lastElementChild.remove();

    }

}


// ==========================================
// MENGHAPUS TOAST
// ==========================================

function removeToast(toast) {

    if (!toast || !toast.isConnected) return;

    toast.classList.add("toast-hide");

    setTimeout(() => {
        toast.remove();
    }, 250);

}


// ==========================================
// MEMERIKSA DETEKSI BARU DARI AI
// ==========================================

function checkForNewDetections(detections) {

    if (!Array.isArray(detections)) {
        detections = [];
    }


    // Saat dashboard pertama dibuka,
    // data lama dimasukkan ke riwayat tanpa toast.
    if (firstLoad) {

        detections.forEach((item) => {

            if (item.id !== undefined && item.id !== null) {
                knownDetectionIds.add(String(item.id));
            }

        });


        notificationHistory = detections.slice(0, 15);

        firstLoad = false;

        renderNotificationDropdown();

        updateNotificationBadge();

        return;

    }


    // Mencari ID deteksi baru
    const newItems = detections.filter((item) => {

        if (item.id === undefined || item.id === null) {
            return false;
        }

        return !knownDetectionIds.has(String(item.id));

    });


    if (!newItems.length) return;


    // Memasukkan deteksi baru ke riwayat
    newItems.forEach((item) => {

        const detectionId = String(item.id);

        knownDetectionIds.add(detectionId);

        notificationHistory.unshift(item);

        unreadCount++;

        // Munculkan pop-up kecil (bisa dimatikan di Pengaturan)
        if (toastEnabled) {
            showToast(item);
        }

    });


    // Batasi jumlah riwayat
    notificationHistory = notificationHistory.slice(0, 15);


    // Batasi jumlah ID yang disimpan dalam memori
    if (knownDetectionIds.size > 1000) {

        const recentIds = new Set(
            notificationHistory
                .map((item) => String(item.id))
                .filter((id) => id !== "undefined" && id !== "null")
        );

        knownDetectionIds = recentIds;

    }


    updateNotificationBadge();

    renderNotificationDropdown();

}


// ==========================================
// EVENT NOTIFIKASI
// ==========================================

function initializeNotificationEvents() {

    const notificationButton = $("notification-button");

    const clearButton = $("clear-notifications");


    // Klik tombol lonceng
    if (notificationButton) {

        notificationButton.addEventListener(
            "click",
            openNotificationDropdown
        );

    }


    // Tandai semua dibaca
    if (clearButton) {

        clearButton.addEventListener("click", () => {

            unreadCount = 0;

            updateNotificationBadge();

        });

    }


    // Tutup dropdown ketika klik di luar
    document.addEventListener("click", (event) => {

        const notificationArea = document.querySelector(
            ".notification-area"
        );

        const dropdown = $("notification-dropdown");

        const button = $("notification-button");


        if (!notificationArea || !dropdown) return;

        // Klik pada tombol "Lihat Detail" jangan dianggap klik di luar
        if (event.target.closest("#open-alert")) return;


        if (
            !notificationArea.contains(event.target) &&
            !dropdown.hidden
        ) {

            dropdown.hidden = true;

            if (button) {

                button.setAttribute(
                    "aria-expanded",
                    "false"
                );

            }

        }

    });


    // Tombol Escape untuk menutup dropdown
    document.addEventListener("keydown", (event) => {

        if (event.key !== "Escape") return;


        const dropdown = $("notification-dropdown");

        const button = $("notification-button");


        if (dropdown && !dropdown.hidden) {

            dropdown.hidden = true;

            if (button) {

                button.setAttribute(
                    "aria-expanded",
                    "false"
                );

            }

        }

    });

}


// ==========================================
// MENGAMBIL DATA DARI FLASK API
// ==========================================

async function loadDashboard() {

    // Mencegah request berjalan bersamaan
    if (dashboardLoading) return;

    dashboardLoading = true;


    try {

        const response = await fetch(API_URL, {
            cache: "no-store"
        });


        if (!response.ok) {

            throw new Error(
                `HTTP Error: ${response.status}`
            );

        }


        const data = await response.json();


        // Status API berhasil
        updateConnectionStatus(true);


        // Memperbarui dashboard
        renderStats(data.stats || {});

        updateSecurityStatus(data.stats || {}, true);

        renderCameras(data.cameras || []);

        renderAlerts(data.detections || []);

        renderActivity(data.activities || []);

        checkForNewDetections(data.detections || []);

        // Jika sedang membuka Activity Log, ikut diperbarui
        if (currentView === "activity") {
            loadAllActivities();
        }


    } catch (error) {

        console.error(
            "Gagal mengambil data dashboard:",
            error
        );

        updateConnectionStatus(false);

        updateSecurityStatus({}, false);


    } finally {

        dashboardLoading = false;

    }

}


// ==========================================
// INISIALISASI DASHBOARD
// ==========================================

function initializeDashboard() {

    // Jam dan tanggal
    updateClock();


    // Sidebar buka dan tutup
    initializeSidebar();


    // Tampilan Activity Log
    initializeActivityView();

    // Pengaturan (pop-up alert)
    initializeSettings();

    // Navigasi sidebar
    initializeNavigation();


    // Event notifikasi
    initializeNotificationEvents();


    // Memuat data pertama kali
    loadDashboard();


    // Memperbarui jam setiap detik
    setInterval(updateClock, 1000);


    // Memperbarui dashboard setiap lima detik
    setInterval(loadDashboard, REFRESH_INTERVAL);

}


// ==========================================
// JALANKAN SETELAH HTML SELESAI DIMUAT
// ==========================================

if (document.readyState === "loading") {

    document.addEventListener(
        "DOMContentLoaded",
        initializeDashboard
    );

} else {

    initializeDashboard();

}
