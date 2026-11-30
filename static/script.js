// ============================================================
// This file never decides anything about the game.
// It asks the Python backend and shows what comes back.
// ============================================================

let map = null;
let playerMarker = null;
let airportMarkers = [];


// ============================================================
// TALKING TO THE BACKEND
// One helper for every request, so we write fetch only once.
// ============================================================

async function api(address, method, body) {
    const settings = { method: method };

    if (body !== undefined) {
        settings.headers = { "Content-Type": "application/json" };
        settings.body = JSON.stringify(body);
    }

    let response;

    try {
        response = await fetch(address, settings);
    } catch (networkError) {
        console.log("Yhteysvirhe:", networkError);
        return { ok: false, error: "Palvelimeen ei saada yhteyttä. Pyöriikö app.py?" };
    }

    // Read the answer as plain text first, so a crash page does not
    // kill the whole function without telling anyone.
    const text = await response.text();

    try {
        return JSON.parse(text);
    } catch (notJson) {
        console.log("Palvelin ei palauttanut JSONia. Status " + response.status);
        console.log(text);
        return {
            ok: false,
            error: "Palvelinvirhe " + response.status
                   + ". Katso PyCharmin terminaali."
        };
    }
}


// ============================================================
// VIEWS
// ============================================================

function showView(viewId) {
    const views = document.getElementsByClassName("view");

    for (let i = 0; i < views.length; i++) {
        views[i].classList.add("hidden");
    }

    document.getElementById(viewId).classList.remove("hidden");
}


// ============================================================
// POPUPS
// ============================================================

function openPopup(popupId) {
    closeAllPopups();
    document.getElementById(popupId).classList.remove("hidden");
    document.getElementById("overlay").classList.remove("hidden");
}

function closePopup(popupId) {
    document.getElementById(popupId).classList.add("hidden");
    document.getElementById("overlay").classList.add("hidden");
}

function closeAllPopups() {
    const popups = document.getElementsByClassName("popup");

    for (let i = 0; i < popups.length; i++) {
        popups[i].classList.add("hidden");
    }

    document.getElementById("overlay").classList.add("hidden");
}

function showNotice(title, text) {
    document.getElementById("noticeTitle").textContent = title;
    document.getElementById("noticeText").textContent = text;
    openPopup("gameNotice");
}


// ============================================================
// LOGIN AND REGISTER
// ============================================================

async function login() {
    const username = document.getElementById("loginUsername").value;
    const password = document.getElementById("loginPassword").value;

    const result = await api("/api/login", "POST",
        { username: username, password: password });

    if (result.ok === false) {
        document.getElementById("loginError").textContent = result.error;
        return;
    }

    document.getElementById("loginError").textContent = "";
    enterGame(result.player);
}

async function register() {
    const username = document.getElementById("registerUsername").value;
    const password = document.getElementById("registerPassword").value;

    const result = await api("/api/register", "POST",
        { username: username, password: password });

    if (result.ok === false) {
        document.getElementById("registerError").textContent = result.error;
        return;
    }

    document.getElementById("registerError").textContent = "";
    enterGame(result.player);
}

async function logout() {
    await api("/api/logout", "POST");
    closeAllPopups();
    showView("loginView");
}


// ============================================================
// STARTING THE GAME SCREEN
// ============================================================

async function enterGame(player) {
    showView("gameView");

    if (map === null) {
        createMap();
    }

    updateScreen(player);
    setStatus("Paina \"Uusi kierros\" aloittaaksesi.");

    document.getElementById("airportSelect").innerHTML =
        "<option value=''>Valitse lentokenttä</option>";

    await loadCountries();

    // Leaflet must measure the map area after it becomes visible.
    if (map !== null) {
        setTimeout(function () { map.invalidateSize(); }, 200);
    }
}

function createMap() {
    if (typeof L === "undefined") {
        console.log("Leaflet ei latautunut. Peli toimii ilman karttaa.");
        return;
    }

    map = L.map("map").setView([50, 15], 3);

    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "© OpenStreetMap"
    }).addTo(map);
}


// ============================================================
// DRAWING THE CURRENT STATE
// ============================================================

function updateScreen(player) {
    document.getElementById("playerName").textContent = player.name;
    document.getElementById("playerMoney").textContent =
        player.money.toFixed(2) + " €";
    document.getElementById("playerScore").textContent = player.points;

    const flyButton = document.getElementById("flyButton");
    const roundRunning = (player.target !== null && player.target !== undefined);
    flyButton.disabled = !roundRunning;

    if (roundRunning === false) {
        document.getElementById("playerTarget").textContent = "—";
        document.getElementById("playerStops").textContent = "—";
        document.getElementById("taskText").textContent =
            "Aloita kierros, niin saat tehtävän.";
    } else {
        document.getElementById("playerTarget").textContent = player.target;
        document.getElementById("playerStops").textContent =
            player.stops_done + " / " + player.stops_needed;
        document.getElementById("taskText").textContent =
            "Lennä " + player.target + " -maahan. Tee ensin "
            + player.stops_needed + " välilaskua muissa maissa.";
    }

    // Player marker on the map
    if (map === null) {
        return;
    }

    if (playerMarker !== null) {
        map.removeLayer(playerMarker);
    }

    playerMarker = L.marker([player.latitude, player.longitude]).addTo(map);
    playerMarker.bindPopup("Olet täällä: " + player.airport_name);
    map.setView([player.latitude, player.longitude], 4);
}

function setStatus(text) {
    document.getElementById("statusMessage").textContent = text;
}


// ============================================================
// COUNTRY AND AIRPORT MENUS
// ============================================================

async function loadCountries() {
    const result = await api("/api/countries", "GET");
    const select = document.getElementById("countrySelect");

    select.innerHTML = "<option value=''>Valitse maa</option>";

    for (let i = 0; i < result.countries.length; i++) {
        const option = document.createElement("option");
        option.value = result.countries[i];
        option.textContent = result.countries[i];
        select.appendChild(option);
    }
}

async function loadAirports() {
    const country = document.getElementById("countrySelect").value;
    const select = document.getElementById("airportSelect");

    select.innerHTML = "<option value=''>Valitse lentokenttä</option>";
    clearAirportMarkers();

    if (country === "") {
        return;
    }

    const result = await api("/api/airports?country=" + encodeURIComponent(country), "GET");

    for (let i = 0; i < result.airports.length; i++) {
        const airport = result.airports[i];

        const option = document.createElement("option");
        option.value = airport.ident;
        option.textContent = airport.name + " (" + airport.ident + ")";
        select.appendChild(option);

        if (map !== null) {
            const marker = L.circleMarker([airport.latitude, airport.longitude], {
                radius: 5,
                color: "#2d6cdf",
                fillColor: "#2d6cdf",
                fillOpacity: 0.8
            }).addTo(map);

            marker.bindPopup(airport.name);
            airportMarkers.push(marker);
        }
    }
}

function clearAirportMarkers() {
    if (map === null) {
        airportMarkers = [];
        return;
    }

    for (let i = 0; i < airportMarkers.length; i++) {
        map.removeLayer(airportMarkers[i]);
    }
    airportMarkers = [];
}


// ============================================================
// PLAYING
// ============================================================

async function startRound() {
    const result = await api("/api/round/start", "POST");

    if (result.ok === false) {
        showNotice("Virhe", result.error);
        return;
    }

    updateScreen(result.player);
    setStatus(result.message);

    if (result.game_over === true) {
        showNotice("Game over", result.message);
    } else {
        showNotice("Uusi kierros", result.message);
    }
}

async function fly() {
    const ident = document.getElementById("airportSelect").value;

    if (ident === "") {
        showNotice("Valitse kohde", "Valitse ensin maa ja lentokenttä.");
        return;
    }

    if (document.getElementById("playerTarget").textContent === "—") {
        showNotice("Ei kierrosta käynnissä",
                   "Paina ensin \"Uusi kierros\", niin saat kohdemaan.");
        return;
    }

    const result = await api("/api/fly", "POST", { ident: ident });

    if (result.ok === false) {
        showNotice("Virhe", result.error);
        return;
    }

    updateScreen(result.player);
    setStatus(result.message);

    if (result.game_over === true) {
        showNotice("Game over", result.message);
    } else if (result.round_won === true) {
        showNotice("Kierros voitettu", result.message);
    }
}

async function resetGame() {
    const result = await api("/api/reset", "POST");

    if (result.ok === false) {
        showNotice("Virhe", result.error);
        return;
    }

    closeAllPopups();
    updateScreen(result.player);
    setStatus(result.message);
}


// ============================================================
// PLAYER INFO AND SCORES
// ============================================================

async function openPlayerInfo() {
    const playerResult = await api("/api/player", "GET");
    const player = playerResult.player;

    document.getElementById("infoName").textContent = player.name;
    document.getElementById("infoMoney").textContent = player.money.toFixed(2);
    document.getElementById("infoScore").textContent = player.points;
    document.getElementById("infoAirport").textContent =
        player.airport_name + ", " + player.country;

    const scoreResult = await api("/api/scores", "GET");
    const list = document.getElementById("historyList");
    list.innerHTML = "";

    if (scoreResult.history.length === 0) {
        list.innerHTML = "<li>Ei vielä kierroksia</li>";
    } else {
        for (let i = 0; i < scoreResult.history.length; i++) {
            const row = scoreResult.history[i];
            const item = document.createElement("li");

            if (row.target === "RESET") {
                item.textContent = row.played_at + " — uusi peli aloitettu";
            } else {
                let status = "ei onnistunut";
                if (row.completed === true) {
                    status = "onnistui";
                }
                item.textContent = row.played_at + " — " + row.target
                    + ": " + status + ", " + row.stops + " välilaskua, "
                    + row.score + " pistettä";
            }

            list.appendChild(item);
        }
    }

    openPopup("playerInfo");
}

async function openScores() {
    const result = await api("/api/scores", "GET");

    const topList = document.getElementById("topList");
    topList.innerHTML = "";

    for (let i = 0; i < result.top.length; i++) {
        const item = document.createElement("li");
        item.textContent = result.top[i].username + " — "
            + result.top[i].points + " pistettä";
        topList.appendChild(item);
    }

    const roundList = document.getElementById("roundList");
    roundList.innerHTML = "";

    if (result.history.length === 0) {
        roundList.innerHTML = "<li>Ei vielä kierroksia</li>";
    } else {
        for (let i = 0; i < result.history.length; i++) {
            const row = result.history[i];
            const item = document.createElement("li");

            if (row.target === "RESET") {
                item.textContent = row.played_at + " — uusi peli aloitettu";
            } else {
                let status = "ei onnistunut";
                if (row.completed === true) {
                    status = "onnistui";
                }
                item.textContent = row.played_at + " — " + row.target
                    + ": " + status + ", " + row.score + " pistettä";
            }

            roundList.appendChild(item);
        }
    }

    openPopup("scoreBoard");
}
