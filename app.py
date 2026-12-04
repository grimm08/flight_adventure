"""
The web server. This file turns Python into something the browser
can talk to. Every function with @app.route is one address.

Run it with:   python app.py
Then open:     http://127.0.0.1:5000
"""

import os

from flask import Flask, render_template, request, jsonify, session
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash

import config
import database
import game


app = Flask(__name__)
app.secret_key = config.SECRET_KEY

# Frontend on another address (metropolia / Live Server) must be allowed to
# call this server and send the login cookie.
CORS(app, supports_credentials=True, origins=[
    "https://users.metropolia.fi",
    "http://127.0.0.1:5000", "http://localhost:5000",
    "http://127.0.0.1:5500", "http://localhost:5500",
])

# On PythonAnywhere (https, different site than the frontend) the cookie
# must be SameSite=None + Secure. Locally the defaults work.
if os.environ.get("PYTHONANYWHERE_DOMAIN"):
    app.config["SESSION_COOKIE_SAMESITE"] = "None"
    app.config["SESSION_COOKIE_SECURE"] = True

database.ensure_scores_table()

START_AIRPORT = database.find_start_airport()
print("Aloituskenttä:", START_AIRPORT)

if START_AIRPORT is None:
    print("VAROITUS: airport-taulusta ei löytynyt yhtään large_airport-kenttää.")


# ============================================================
# SMALL HELPERS
# ============================================================

def current_player_id():
    """Who is logged in right now? None if nobody."""
    return session.get("player_id")


def player_state(player_id):
    """The data the browser needs to draw the screen."""
    player = database.get_player(player_id)
    airport = database.get_airport(player["current_airport"])

    # Old rows may point at an airport code this database does not have.
    if airport is None and START_AIRPORT is not None:
        database.set_airport(player_id, START_AIRPORT)
        player = database.get_player(player_id)
        airport = database.get_airport(player["current_airport"])

    place = database.country_of_airport(player["current_airport"])

    return {
        "name": player["username"],
        "money": round(float(player["money"]), 2),
        "points": int(player["points"]),
        "airport_ident": player["current_airport"],
        "airport_name": airport["name"] if airport else player["current_airport"],
        "country": place["name"] if place else "",
        "latitude": float(airport["latitude_deg"]) if airport else 0.0,
        "longitude": float(airport["longitude_deg"]) if airport else 0.0,
        "target": session.get("target"),
        "stops_needed": session.get("stops_needed", 0),
        "stops_done": session.get("stops_done", 0),
        "game_over": game.is_game_over(player_id)
    }


def error(message, code=400):
    return jsonify({"ok": False, "error": message}), code


# ============================================================
# THE PAGE ITSELF
# ============================================================

@app.route("/")
def home():
    return render_template("index.html")


# ============================================================
# LOGIN, REGISTER, LOGOUT
# ============================================================

@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if username == "" or password == "":
        return error("Täytä molemmat kentät.")

    if len(password) < 4:
        return error("Salasanan pitää olla vähintään 4 merkkiä.")

    if database.find_by_username(username) is not None:
        return error("Käyttäjänimi on jo varattu.")

    password_hash = generate_password_hash(password)
    player_id = database.create_player(username, password_hash,
                                       game.START_MONEY, START_AIRPORT)

    session.clear()
    session["player_id"] = player_id

    return jsonify({"ok": True, "player": player_state(player_id)})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    row = database.find_by_username(username)
    if row is None:
        return error("Käyttäjänimeä ei löydy.")

    if not check_password_hash(row["password"], password):
        return error("Väärä salasana.")

    session.clear()
    session["player_id"] = row["id"]

    return jsonify({"ok": True, "player": player_state(row["id"])})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/player")
def get_player():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    return jsonify({"ok": True, "player": player_state(player_id)})


# ============================================================
# COUNTRIES AND AIRPORTS (used by the dropdown menus)
# ============================================================

@app.route("/api/countries")
def get_countries():
    rows = database.all_countries()
    names = []
    for row in rows:
        names.append(row["name"])

    return jsonify({"ok": True, "countries": names})


@app.route("/api/airports")
def get_airports():
    country = request.args.get("country", "")
    rows = database.airports_in_country(country)

    airports = []
    for row in rows:
        airports.append({
            "ident": row["ident"],
            "name": row["name"],
            "latitude": float(row["latitude_deg"]),
            "longitude": float(row["longitude_deg"])
        })

    return jsonify({"ok": True, "airports": airports})


# ============================================================
# PLAYING
# ============================================================

@app.route("/api/round/start", methods=["POST"])
def start_round():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    player = database.get_player(player_id)
    target = database.random_other_country(player["current_airport"])

    if target is None:
        return error("Kohdemaata ei löytynyt.")

    if not game.can_reach_country(player_id, target):
        finish_round(player_id, target, 0, float(player["money"]), False)
        return jsonify({
            "ok": True,
            "game_over": True,
            "message": "Rahat eivät riitä mihinkään lentoon. Peli päättyi.",
            "player": player_state(player_id)
        })

    session["target"] = target
    session["stops_needed"] = game.stops_needed(player_id)
    session["stops_done"] = 0
    session["money_start"] = float(player["money"])

    return jsonify({
        "ok": True,
        "game_over": False,
        "message": "Kohdemaa on " + target + ". Tee "
                   + str(session["stops_needed"])
                   + " välilaskua ennen kuin lennät perille.",
        "player": player_state(player_id)
    })


@app.route("/api/quote")
def quote():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    player = database.get_player(player_id)
    km, price = game.ticket_price(player["current_airport"],
                                  request.args.get("ident", ""))
    if km is None:
        return error("Lentokenttää ei löytynyt.")

    return jsonify({"ok": True, "km": round(km), "price": round(price, 2)})


@app.route("/api/fly", methods=["POST"])
def fly():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    if session.get("target") is None:
        return error("Aloita ensin kierros.")

    data = request.get_json()
    to_ident = data.get("ident")

    player = database.get_player(player_id)
    from_ident = player["current_airport"]

    if to_ident == from_ident:
        return error("Olet jo tällä kentällä.")

    km, price = game.ticket_price(from_ident, to_ident)
    if km is None:
        missing = []
        if database.get_airport(from_ident) is None:
            missing.append("lähtökenttä " + str(from_ident))
        if database.get_airport(to_ident) is None:
            missing.append("kohdekenttä " + str(to_ident))
        return error("Ei löydy tietokannasta: " + ", ".join(missing))

    money = float(player["money"])

    # Not enough money -> the round is lost
    if price > money:
        finish_round(player_id, session["target"],
                     session["stops_done"], session["money_start"], False)
        return jsonify({
            "ok": True,
            "flown": False,
            "game_over": True,
            "message": "Lippu maksaa " + str(round(price, 2))
                       + " € mutta sinulla on vain " + str(round(money, 2))
                       + " €. Kierros hävisi.",
            "player": player_state(player_id)
        })

    # Charge the ticket and move the player
    destination = database.country_of_airport(to_ident)
    if destination is None:
        return error("Lentokentän maata ei löytynyt.")

    database.move_player(player_id, price, to_ident)

    airport = database.get_airport(to_ident)
    base_message = ("Lensit " + airport["name"] + " ("
                    + str(round(km)) + " km, " + str(round(price, 2)) + " €).")

    # Did we land in the target country?
    if destination["name"] == session["target"]:
        if session["stops_done"] >= session["stops_needed"]:
            score = finish_round(player_id, session["target"],
                                 session["stops_done"],
                                 session["money_start"], True)
            return jsonify({
                "ok": True,
                "flown": True,
                "round_won": True,
                "game_over": False,
                "message": base_message + " Pääsit perille! Kierroksen pisteet: "
                           + str(score) + ".",
                "player": player_state(player_id)
            })

        session["stops_done"] = session["stops_done"] + 1
        missing = session["stops_needed"] - session["stops_done"]
        return jsonify({
            "ok": True,
            "flown": True,
            "round_won": False,
            "game_over": game.is_game_over(player_id),
            "message": base_message + " Olet kohdemaassa liian aikaisin. "
                       + "Tee vielä " + str(missing) + " välilaskua muualla.",
            "player": player_state(player_id)
        })

    # A normal stop in some other country
    session["stops_done"] = session["stops_done"] + 1
    done = session["stops_done"]
    needed = session["stops_needed"]

    if done >= needed:
        extra = " Välilaskut tehty. Lennä nyt kohdemaahan: " + session["target"] + "."
    else:
        extra = (" Välilaskuja tehty " + str(done) + "/" + str(needed) + ".")

    over = game.is_game_over(player_id)
    if over:
        finish_round(player_id, session["target"], done,
                     session["money_start"], False)
        extra = " Rahat loppuivat. Peli päättyi."

    return jsonify({
        "ok": True,
        "flown": True,
        "round_won": False,
        "game_over": over,
        "message": base_message + extra,
        "player": player_state(player_id)
    })


def finish_round(player_id, target, stops, money_start, reached):
    """Save the round into the scores table and clear the round state."""
    player = database.get_player(player_id)
    money_left = float(player["money"])
    spent = money_start - money_left

    if reached:
        score = game.round_score(stops, money_left)
        database.add_points(player_id, score)
    else:
        score = 0

    database.save_score(player_id, target, stops, spent,
                        money_left, score, reached)

    session["target"] = None
    session["stops_needed"] = 0
    session["stops_done"] = 0

    return score


@app.route("/api/reset", methods=["POST"])
def reset():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    database.reset_player(player_id, game.START_MONEY, START_AIRPORT)
    database.save_score(player_id, "RESET", 0, 0, game.START_MONEY, 0, False)

    session["target"] = None
    session["stops_needed"] = 0
    session["stops_done"] = 0

    return jsonify({
        "ok": True,
        "message": "Uusi peli aloitettu Helsingistä.",
        "player": player_state(player_id)
    })


# ============================================================
# SCORES AND HISTORY
# ============================================================

@app.route("/api/scores")
def scores():
    player_id = current_player_id()
    if player_id is None:
        return error("Et ole kirjautunut.", 401)

    top = database.top_players(5)
    rounds = database.last_rounds(player_id, 8)

    history = []
    for row in rounds:
        history.append({
            "played_at": row["played_at"].strftime("%d.%m.%Y %H:%M"),
            "target": row["target_country"],
            "stops": row["stops"],
            "spent": float(row["money_spent"]),
            "score": row["score"],
            "completed": bool(row["completed"])
        })

    return jsonify({
        "ok": True,
        "top": top,
        "history": history,
        "game_score": database.game_total_score(player_id)
    })


if __name__ == "__main__":
    app.run(debug=True)
