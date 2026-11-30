"""
bcknd.py - Flight Game backend (REST API), converted from main12.py + tietokanta.py

Run locally:   python bcknd.py            (http://127.0.0.1:5000)
Production:    point the WSGI server at  bcknd:app   (e.g. PythonAnywhere)

Install:       pip install flask mysql-connector-python geopy

Config (environment variables):
    DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
    SECRET_KEY       secret used to sign login tokens (set your own!)
    ALLOWED_ORIGIN   frontend origin for CORS, e.g. https://users.metropolia.fi  (default: *)

All endpoints are under /api and return JSON. Everything except register/login/countries/airports
needs the header   Authorization: Bearer <token>   (the token comes from register/login).

    POST /api/register      {username, password}          -> token + player
    POST /api/login         {username, password}          -> token + player
    GET  /api/player                                      -> player + active round
    GET  /api/countries                                   -> country names that have airports
    GET  /api/airports?country=Germany                    -> airports of a country (with lat/lon)
    GET  /api/quote?to=EDDF                               -> distance + price from current airport
    POST /api/round/start                                 -> new round (or resumes the active one)
    GET  /api/round                                       -> active round or null
    POST /api/round/fly     {airport: "EDDF"}             -> fly one leg (a stop, or the final leg)
    POST /api/round/abandon                               -> give up the round (score 0)
    GET  /api/scores                                      -> top 5 players + your last 5 rounds
    POST /api/reset                                       -> start a new game
"""
import os
from decimal import Decimal
from functools import wraps

import mysql.connector
from flask import Flask, g, jsonify, request
from geopy.distance import geodesic
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

# ==================== config ====================

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "flight_game"),
}
SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-dev-secret")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
TOKEN_MAX_AGE = 60 * 60 * 24 * 7  # tokens are valid for 7 days

START_MONEY = 10000.00  # starting money (used by register and by the game reset)
START_AIRPORT = "EFHK"
START_COUNTRY = "Finland"
START_ISO = "FI"
PRICE_PER_KM = 0.10  # ticket price constant (km * 0.10)
POINTS_FOR_GOAL = 100  # base points when you reach the target country
POINTS_PER_STOP = 5  # 5 points every stop
AIRPORT_TYPES = ("large_airport", "small_airport")

app = Flask(__name__)
serializer = URLSafeTimedSerializer(SECRET_KEY)


# ==================== errors, CORS, db plumbing ====================

class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@app.errorhandler(ApiError)
def handle_api_error(e):
    return jsonify({"ok": False, "error": e.code, "message": e.message}), e.status


@app.errorhandler(404)
def handle_404(_):
    return jsonify({"ok": False, "error": "not_found", "message": "Unknown endpoint."}), 404


@app.after_request
def add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = ALLOWED_ORIGIN
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


def db():
    """One MySQL connection per request (avoids stale global connections)."""
    if "db" not in g:
        g.db = mysql.connector.connect(**DB_CONFIG)
    return g.db


@app.teardown_request
def finish_request(exc):
    conn = g.get("db")
    if conn is not None:
        if exc is None:
            conn.commit()
        else:
            conn.rollback()


@app.teardown_appcontext
def close_db(_):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, params=(), one=False):
    cur = db().cursor(dictionary=True, buffered=True)
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, params=()):
    cur = db().cursor(buffered=True)
    cur.execute(sql, params)
    last_id = cur.lastrowid
    cur.close()
    return last_id


def ensure_tables():
    execute("""
        CREATE TABLE IF NOT EXISTS players (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL,
            money DECIMAL(10,2) DEFAULT 10000.00,
            points INT DEFAULT 0,
            current_airport VARCHAR(10) DEFAULT 'EFHK',
            country VARCHAR(50) DEFAULT 'Finland',
            iso_country VARCHAR(10) DEFAULT 'FI',
            FOREIGN KEY (current_airport) REFERENCES airport(ident),
            FOREIGN KEY (iso_country) REFERENCES country(iso_country)
        )""")
    execute("""
        CREATE TABLE IF NOT EXISTS scores (
            id INT AUTO_INCREMENT PRIMARY KEY,
            player_id INT NOT NULL,
            target_country VARCHAR(50) NOT NULL,
            stops INT NOT NULL,
            money_spent DECIMAL(10,2) NOT NULL,
            money_left DECIMAL(10,2) NOT NULL,
            score INT NOT NULL,
            completed BOOLEAN NOT NULL,
            played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (player_id) REFERENCES players(id)
        )""")
    # NEW: the console game kept the round in Python variables; the API is stateless,
    # so the round in progress is stored here.
    execute("""
        CREATE TABLE IF NOT EXISTS active_rounds (
            player_id INT PRIMARY KEY,
            target_country VARCHAR(50) NOT NULL,
            stops_required INT NOT NULL,
            stops_done INT NOT NULL DEFAULT 0,
            money_start DECIMAL(10,2) NOT NULL,
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE CASCADE
        )""")


# ==================== auth ====================

def make_token(player_id):
    return serializer.dumps({"pid": player_id})


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise ApiError(401, "unauthorized", "Missing token.")
        try:
            data = serializer.loads(header[7:], max_age=TOKEN_MAX_AGE)
        except SignatureExpired:
            raise ApiError(401, "token_expired", "Session expired, please log in again.")
        except BadSignature:
            raise ApiError(401, "unauthorized", "Invalid token.")
        g.pid = data["pid"]
        if not query("select id from players where id = %s", (g.pid,), one=True):
            raise ApiError(401, "unauthorized", "Player no longer exists.")
        return fn(*args, **kwargs)
    return wrapper


def body():
    return request.get_json(silent=True) or {}


# ==================== game logic (ported from main12.py) ====================

def calc_score(stops, money_left):  # 1 point per 100 EUR you still have
    return POINTS_FOR_GOAL + POINTS_PER_STOP * stops + int(money_left // 100)


def get_money(player_id):
    row = query("select money from players where id = %s", (player_id,), one=True)
    return float(row["money"])


def gamer_location(player_id):
    row = query("select current_airport from players where id = %s", (player_id,), one=True)
    return row["current_airport"] if row else None


def record_score(player_id, target, stops, spent, money_left, score, completed):
    execute("insert into scores (player_id, target_country, stops, money_spent, money_left, score, completed) "
            "values (%s, %s, %s, %s, %s, %s, %s)",
            (player_id, target, stops, round(spent, 2), round(money_left, 2), score, completed))


def completed_rounds(player_id):  # rounds won since the last reset, so a new game starts easy again
    row = query("select count(*) as n from scores where player_id = %s and completed = 1 "
                "and id > (select coalesce(max(id), 0) from scores where player_id = %s and target_country = 'RESET')",
                (player_id, player_id), one=True)
    return int(row["n"])


def game_score(player_id):  # total score of the game that just ended (rounds since the last reset)
    row = query("select coalesce(sum(score), 0) as total from scores where player_id = %s "
                "and id > (select coalesce(max(id), 0) from scores where player_id = %s and target_country = 'RESET')",
                (player_id, player_id), one=True)
    return int(row["total"])


DIST_SQL = ("6371 * acos(least(1, greatest(-1, "
            "cos(radians(a.latitude_deg)) * cos(radians(b.latitude_deg)) * cos(radians(b.longitude_deg) - radians(a.longitude_deg)) "
            "+ sin(radians(a.latitude_deg)) * sin(radians(b.latitude_deg)))))")


def cheapest_ticket(ident):  # closest airport in ANOTHER country = cheapest trip that is still possible
    row = query(f"select min({DIST_SQL}) as km from airport a join airport b on b.iso_country != a.iso_country "
                "where a.ident = %s and b.type in ('large_airport', 'small_airport')", (ident,), one=True)
    return float(row["km"]) * PRICE_PER_KM if row and row["km"] is not None else 0.0


def cheapest_to_country(from_ident, country):  # cheapest flight from the current airport to the target country
    row = query(f"select min({DIST_SQL}) as km from airport a, airport b "
                "join country c on b.iso_country = c.iso_country "
                "where a.ident = %s and c.name = %s and b.type in ('large_airport', 'small_airport')",
                (from_ident, country), one=True)
    return float(row["km"]) * PRICE_PER_KM if row and row["km"] is not None else 0.0


def game_over(player_id):  # money has run out or is not enough for any flight to another country
    money = get_money(player_id)
    return money <= 0 or money < cheapest_ticket(gamer_location(player_id))


def reset_player(player_id):  # reset player data to default
    execute("update players set money = %s, points = 0, current_airport = %s, country = %s, iso_country = %s "
            "where id = %s", (START_MONEY, START_AIRPORT, START_COUNTRY, START_ISO, player_id))
    execute("delete from active_rounds where player_id = %s", (player_id,))
    record_score(player_id, "RESET", 0, 0, START_MONEY, 0, False)


def end_game(player_id, reason):
    """Game over: report the final score, then start a new game (like the console version did)."""
    final = game_score(player_id)
    reset_player(player_id)
    return {"reason": reason, "final_score": final, "new_game_money": START_MONEY}


def rand_choice(start_ident):  # random target country (never the one you are in)
    row = query("select country.name as name from country "
                "join airport on country.iso_country = airport.iso_country "
                "where airport.type in ('large_airport', 'small_airport') "
                "and country.iso_country != (select iso_country from airport where ident = %s) "
                "group by country.name order by rand() limit 1", (start_ident,), one=True)
    return row["name"] if row else None


def check_name(country):
    return query("select iso_country from country where name = %s", (country,), one=True) is not None


def airport_list(country):  # large airports of a country, falls back to small airports
    for kind in AIRPORT_TYPES:
        rows = query("select airport.name as name, airport.ident as ident, "
                     "airport.latitude_deg as latitude, airport.longitude_deg as longitude "
                     "from airport join country on airport.iso_country = country.iso_country "
                     "where airport.type = %s and country.name = %s order by airport.name", (kind, country))
        if rows:
            return rows
    return []


def get_airport(ident):  # any playable airport with its country
    return query("select a.ident, a.name, a.type, a.latitude_deg as latitude, a.longitude_deg as longitude, "
                 "c.name as country, c.iso_country as iso_country "
                 "from airport a join country c on a.iso_country = c.iso_country "
                 "where a.ident = %s and a.type in ('large_airport', 'small_airport')", (ident,), one=True)


def ticket_price(from_ident, to_ident):  # km by geopy, price by km
    a = query("select latitude_deg, longitude_deg from airport where ident = %s", (from_ident,), one=True)
    b = query("select latitude_deg, longitude_deg from airport where ident = %s", (to_ident,), one=True)
    km = geodesic((a["latitude_deg"], a["longitude_deg"]), (b["latitude_deg"], b["longitude_deg"])).km
    return km, km * PRICE_PER_KM


def add_points(player_id, amount):
    execute("update players set points = points + %s where id = %s", (amount, player_id))


def finish_round(player_id, target, stops, money_start, reached):  # score the round and save it
    money_left = get_money(player_id)
    spent = money_start - money_left
    score = calc_score(stops, money_left) if reached else 0
    if reached:
        add_points(player_id, score)
    record_score(player_id, target, stops, spent, money_left, score, reached)
    execute("delete from active_rounds where player_id = %s", (player_id,))
    return {"reached": reached, "target_country": target, "stops": stops,
            "money_spent": round(spent, 2), "score": score}


# ==================== serializers ====================

def player_dict(player_id):
    p = query("select p.id, p.username, p.money, p.points, p.current_airport, p.country, p.iso_country, "
              "a.name as airport_name, a.latitude_deg as latitude, a.longitude_deg as longitude "
              "from players p join airport a on a.ident = p.current_airport where p.id = %s",
              (player_id,), one=True)
    return {
        "id": p["id"],
        "username": p["username"],
        "money": float(p["money"]),
        "points": p["points"],
        "country": p["country"],
        "iso_country": p["iso_country"],
        "airport": {"ident": p["current_airport"], "name": p["airport_name"],
                    "latitude": p["latitude"], "longitude": p["longitude"]},
    }


def round_dict(player_id):
    r = query("select target_country, stops_required, stops_done, money_start from active_rounds "
              "where player_id = %s", (player_id,), one=True)
    if not r:
        return None
    final = r["stops_done"] >= r["stops_required"]
    return {
        "target_country": r["target_country"],
        "stops_required": r["stops_required"],
        "stops_done": r["stops_done"],
        "phase": "final" if final else "stop",  # "stop": fly to any country, "final": fly to the target
        "money_start": float(r["money_start"]),
    }


# ==================== routes: account ====================

@app.post("/api/register")
def api_register():
    data = body()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or len(username) > 50:
        raise ApiError(400, "invalid_username", "Username must be 1-50 characters.")
    if not password:
        raise ApiError(400, "invalid_password", "Password is required.")
    if query("select id from players where username = %s", (username,), one=True):
        raise ApiError(409, "username_taken", "Username is already taken.")
    pid = execute("insert into players (username, password, money, points, current_airport, country, iso_country) "
                  "values (%s, %s, %s, 0, %s, %s, %s)",
                  (username, generate_password_hash(password), START_MONEY, START_AIRPORT, START_COUNTRY, START_ISO))
    return jsonify({"ok": True, "token": make_token(pid), "player": player_dict(pid)}), 201


@app.post("/api/login")
def api_login():
    data = body()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    row = query("select id, password from players where username = %s", (username,), one=True)
    if not row:
        raise ApiError(401, "bad_credentials", "Wrong username or password.")
    stored = row["password"]
    if stored.startswith(("scrypt:", "pbkdf2:")):
        ok = check_password_hash(stored, password)
    else:  # old plain-text password from the console version: accept once, then store it hashed
        ok = stored == password
        if ok:
            execute("update players set password = %s where id = %s", (generate_password_hash(password), row["id"]))
    if not ok:
        raise ApiError(401, "bad_credentials", "Wrong username or password.")
    return jsonify({"ok": True, "token": make_token(row["id"]), "player": player_dict(row["id"]),
                    "round": round_dict(row["id"])})


@app.get("/api/player")
@login_required
def api_player():
    return jsonify({"ok": True, "player": player_dict(g.pid), "round": round_dict(g.pid)})


# ==================== routes: world data ====================

@app.get("/api/countries")
def api_countries():
    rows = query("select distinct c.name as name, c.iso_country as iso_country from country c "
                 "join airport a on a.iso_country = c.iso_country "
                 "where a.type in ('large_airport', 'small_airport') order by c.name")
    return jsonify({"ok": True, "countries": rows})


@app.get("/api/airports")
def api_airports():
    country = request.args.get("country", "").strip()
    if not check_name(country):
        raise ApiError(400, "invalid_country", "Invalid country name.")
    airports = airport_list(country)
    if not airports:
        raise ApiError(404, "no_airports", "No suitable airports in that country.")
    return jsonify({"ok": True, "country": country, "airports": airports})


@app.get("/api/quote")
@login_required
def api_quote():
    to_ident = request.args.get("to", "").strip().upper()
    if not get_airport(to_ident):
        raise ApiError(400, "invalid_airport", "Invalid airport code.")
    km, price = ticket_price(gamer_location(g.pid), to_ident)
    return jsonify({"ok": True, "distance_km": round(km), "price": round(price, 2), "money": get_money(g.pid)})


# ==================== routes: the game ====================

@app.get("/api/round")
@login_required
def api_round():
    return jsonify({"ok": True, "round": round_dict(g.pid)})


@app.post("/api/round/start")
@login_required
def api_round_start():
    pid = g.pid
    current = round_dict(pid)
    if current:  # a round is already running: resume it instead of starting another
        return jsonify({"ok": True, "resumed": True, "round": current, "player": player_dict(pid)})

    if game_over(pid):
        over = end_game(pid, "no_money")
        return jsonify({"ok": True, "round": None, "game_over": over, "player": player_dict(pid)})

    starts = gamer_location(pid)
    target = rand_choice(starts)
    if target is None:
        raise ApiError(404, "no_destination", "No destination found.")

    if get_money(pid) < cheapest_to_country(starts, target):  # can't afford ANY flight to the target
        over = end_game(pid, "cannot_afford_target")
        return jsonify({"ok": True, "round": None, "game_over": over, "target_country": target,
                        "player": player_dict(pid)})

    stops = 1 + completed_rounds(pid)  # difficulty grows with every round won
    execute("insert into active_rounds (player_id, target_country, stops_required, stops_done, money_start) "
            "values (%s, %s, %s, 0, %s)", (pid, target, stops, get_money(pid)))
    return jsonify({"ok": True, "resumed": False, "round": round_dict(pid), "player": player_dict(pid)})


@app.post("/api/round/fly")
@login_required
def api_round_fly():
    pid = g.pid
    rnd = round_dict(pid)
    if not rnd:
        raise ApiError(409, "no_round", "No round in progress. Start one first.")

    ident = str(body().get("airport", "")).strip().upper()
    dest = get_airport(ident)
    if not dest:
        raise ApiError(400, "invalid_airport", "Invalid airport code.")
    from_ident = gamer_location(pid)
    if ident == from_ident:
        raise ApiError(400, "same_airport", "You are already at that airport.")

    final_leg = rnd["phase"] == "final"
    if final_leg and dest["country"] != rnd["target_country"]:
        raise ApiError(400, "wrong_country", f"The final leg must go to {rnd['target_country']}.")

    km, price = ticket_price(from_ident, ident)
    money = get_money(pid)

    if price > money:  # out of money in the middle of a round = round failed + game over
        result = finish_round(pid, rnd["target_country"], rnd["stops_required"], rnd["money_start"], False)
        over = end_game(pid, "out_of_money")
        return jsonify({"ok": True, "flight": None, "message": "Not enough money for this flight.",
                        "price": round(price, 2), "round": None, "round_result": result,
                        "game_over": over, "player": player_dict(pid)})

    execute("update players set money = money - %s, current_airport = %s, country = %s, iso_country = %s "
            "where id = %s", (round(price, 2), ident, dest["country"], dest["iso_country"], pid))
    flight = {"from": from_ident, "to": ident, "to_name": dest["name"], "country": dest["country"],
              "distance_km": round(km), "price": round(price, 2)}

    if not final_leg:
        execute("update active_rounds set stops_done = stops_done + 1 where player_id = %s", (pid,))
        return jsonify({"ok": True, "flight": flight, "round": round_dict(pid), "round_result": None,
                        "game_over": None, "player": player_dict(pid)})

    result = finish_round(pid, rnd["target_country"], rnd["stops_required"], rnd["money_start"], True)
    over = end_game(pid, "no_money") if game_over(pid) else None  # the old loop checked this after each round
    return jsonify({"ok": True, "flight": flight, "round": None, "round_result": result,
                    "game_over": over, "player": player_dict(pid)})


@app.post("/api/round/abandon")
@login_required
def api_round_abandon():
    pid = g.pid
    rnd = round_dict(pid)
    if not rnd:
        raise ApiError(409, "no_round", "No round in progress.")
    result = finish_round(pid, rnd["target_country"], rnd["stops_required"], rnd["money_start"], False)
    over = end_game(pid, "no_money") if game_over(pid) else None
    return jsonify({"ok": True, "round": None, "round_result": result, "game_over": over,
                    "player": player_dict(pid)})


@app.get("/api/scores")
@login_required
def api_scores():
    top = query("select username, points from players order by points desc limit 5")
    rows = query("select played_at, target_country, stops, money_spent, score, completed from scores "
                 "where player_id = %s order by id desc limit 5", (g.pid,))
    last = [{"played_at": r["played_at"].strftime("%Y-%m-%d %H:%M"),
             "type": "reset" if r["target_country"] == "RESET" else "round",
             "target_country": r["target_country"] if r["target_country"] != "RESET" else None,
             "stops": r["stops"], "money_spent": float(r["money_spent"]),
             "score": r["score"], "reached": bool(r["completed"])} for r in rows]
    return jsonify({"ok": True, "top_players": top, "last_rounds": last})


@app.post("/api/reset")
@login_required
def api_reset():
    reset_player(g.pid)
    return jsonify({"ok": True, "player": player_dict(g.pid), "round": None})


# ==================== startup ====================

with app.app_context():
    ensure_tables()
    db().commit()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
