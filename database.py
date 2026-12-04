"""
Everything that talks to MySQL lives here.
No game rules, no Flask. Only database.
"""

import mysql.connector
import config


connection = mysql.connector.connect(
    host=config.DB_HOST,
    port=config.DB_PORT,
    database=config.DB_NAME,
    user=config.DB_USER,
    password=config.DB_PASSWORD,
    autocommit=True
)


# ============================================================
# THREE SMALL HELPERS
# Every function below uses one of these, so we never repeat
# the cursor / execute / fetch / close lines.
# ============================================================

def query_all(sql, params=()):
    """Run a SELECT and return every row as a dictionary."""
    cursor = connection.cursor(dictionary=True)
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    cursor.close()
    return rows


def query_one(sql, params=()):
    """Run a SELECT and return the first row, or None."""
    rows = query_all(sql, params)
    if len(rows) == 0:
        return None
    return rows[0]


def run(sql, params=()):
    """Run an INSERT, UPDATE or CREATE. Returns the new id if there is one."""
    cursor = connection.cursor()
    cursor.execute(sql, params)
    new_id = cursor.lastrowid
    cursor.close()
    return new_id


# ============================================================
# DISTANCE IN SQL
# This formula gives the distance in kilometres between two
# airports on the globe. We need it to find the cheapest flight
# without loading every airport into Python.
# ============================================================

DISTANCE_KM = """
    6371 * acos(least(1, greatest(-1,
        cos(radians(a.latitude_deg)) * cos(radians(b.latitude_deg)) *
        cos(radians(b.longitude_deg) - radians(a.longitude_deg)) +
        sin(radians(a.latitude_deg)) * sin(radians(b.latitude_deg))
    )))
"""

PLAYABLE_TYPES = "('large_airport', 'small_airport')"


# ============================================================
# TABLE SETUP
# ============================================================

def ensure_scores_table():
    run("""
        CREATE TABLE IF NOT EXISTS scores (
            id INT AUTO_INCREMENT PRIMARY KEY,
            player_id INT NOT NULL,
            target_country VARCHAR(100),
            stops INT,
            money_spent DECIMAL(10,2),
            money_left DECIMAL(10,2),
            score INT,
            completed TINYINT(1),
            played_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)


# ============================================================
# PLAYERS
# ============================================================

def find_start_airport():
    """
    The airport a new game starts from.
    EFHK if the database has it, otherwise any large airport in Finland,
    otherwise any large airport at all. This way the game never starts
    from a code that does not exist.
    """
    row = query_one("SELECT ident FROM airport WHERE ident = 'EFHK'")
    if row is not None:
        return row["ident"]

    row = query_one("""
        SELECT airport.ident
        FROM airport
        JOIN country ON airport.iso_country = country.iso_country
        WHERE country.name = 'Finland' AND airport.type = 'large_airport'
        LIMIT 1
    """)
    if row is not None:
        return row["ident"]

    row = query_one("SELECT ident FROM airport WHERE type = 'large_airport' LIMIT 1")
    if row is not None:
        return row["ident"]

    return None


def get_player(player_id):
    return query_one("""
        SELECT id, username, money, points, current_airport
        FROM players
        WHERE id = %s
    """, (player_id,))


def find_by_username(username):
    return query_one("""
        SELECT id, username, password
        FROM players
        WHERE username = %s
    """, (username,))


def create_player(username, password_hash, start_money, start_ident):
    return run("""
        INSERT INTO players (username, password, money, points, current_airport)
        VALUES (%s, %s, %s, 0, %s)
    """, (username, password_hash, start_money, start_ident))


def move_player(player_id, price, ident):
    run("""
        UPDATE players
        SET money = money - %s,
            current_airport = %s
        WHERE id = %s
    """, (round(price, 2), ident, player_id))


def set_airport(player_id, ident):
    run("UPDATE players SET current_airport = %s WHERE id = %s",
        (ident, player_id))


def add_points(player_id, amount):
    run("UPDATE players SET points = points + %s WHERE id = %s",
        (amount, player_id))


def reset_player(player_id, start_money, start_ident):
    run("""
        UPDATE players
        SET money = %s, points = 0, current_airport = %s
        WHERE id = %s
    """, (start_money, start_ident, player_id))


# ============================================================
# AIRPORTS AND COUNTRIES
# ============================================================

def get_airport(ident):
    return query_one("""
        SELECT ident, name, latitude_deg, longitude_deg, iso_country
        FROM airport
        WHERE ident = %s
    """, (ident,))


def country_of_airport(ident):
    return query_one("""
        SELECT country.name, country.iso_country
        FROM country
        JOIN airport ON airport.iso_country = country.iso_country
        WHERE airport.ident = %s
    """, (ident,))


def all_countries():
    return query_all("""
        SELECT DISTINCT country.name
        FROM country
        JOIN airport ON airport.iso_country = country.iso_country
        WHERE airport.type IN """ + PLAYABLE_TYPES + """
        ORDER BY country.name
    """)


def airports_in_country(country_name):
    """Large airports first. If the country has none, take the small ones."""
    large = query_all("""
        SELECT airport.ident, airport.name,
               airport.latitude_deg, airport.longitude_deg
        FROM airport
        JOIN country ON airport.iso_country = country.iso_country
        WHERE country.name = %s AND airport.type = 'large_airport'
        ORDER BY airport.name
    """, (country_name,))

    if len(large) > 0:
        return large

    return query_all("""
        SELECT airport.ident, airport.name,
               airport.latitude_deg, airport.longitude_deg
        FROM airport
        JOIN country ON airport.iso_country = country.iso_country
        WHERE country.name = %s AND airport.type = 'small_airport'
        ORDER BY airport.name
        LIMIT 60
    """, (country_name,))


def random_other_country(current_ident):
    """Pick a random country that is not the one the player is in now."""
    row = query_one("""
        SELECT DISTINCT country.name
        FROM country
        JOIN airport ON country.iso_country = airport.iso_country
        WHERE airport.type IN """ + PLAYABLE_TYPES + """
          AND country.iso_country <> (SELECT iso_country FROM airport
                                      WHERE ident = %s)
        ORDER BY RAND()
        LIMIT 1
    """, (current_ident,))

    if row is None:
        return None
    return row["name"]


def cheapest_km_to_any_other_country(ident):
    """Distance to the nearest airport that is NOT in the current country."""
    row = query_one("""
        SELECT MIN(""" + DISTANCE_KM + """) AS km
        FROM airport a
        JOIN airport b ON b.iso_country <> a.iso_country
        WHERE a.ident = %s AND b.type IN """ + PLAYABLE_TYPES, (ident,))

    if row is None or row["km"] is None:
        return None
    return float(row["km"])


def cheapest_km_to_country(ident, country_name):
    """Distance to the nearest airport inside one named country."""
    row = query_one("""
        SELECT MIN(""" + DISTANCE_KM + """) AS km
        FROM airport a
        JOIN country c ON c.name = %s
        JOIN airport b ON b.iso_country = c.iso_country
        WHERE a.ident = %s AND b.type IN """ + PLAYABLE_TYPES,
        (country_name, ident))

    if row is None or row["km"] is None:
        return None
    return float(row["km"])


# ============================================================
# SCORES
# ============================================================

def save_score(player_id, target, stops, spent, money_left, score, completed):
    run("""
        INSERT INTO scores (player_id, target_country, stops,
                            money_spent, money_left, score, completed)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (player_id, target, stops, round(spent, 2),
          round(money_left, 2), score, completed))


def completed_rounds_since_reset(player_id):
    """
    Counts only the rounds won after the last reset,
    so a new game starts easy again.
    """
    row = query_one("""
        SELECT COUNT(*) AS wins
        FROM scores
        WHERE player_id = %s AND completed = 1
          AND id > (SELECT COALESCE(MAX(id), 0) FROM scores
                    WHERE player_id = %s AND target_country = 'RESET')
    """, (player_id, player_id))

    return int(row["wins"])


def game_total_score(player_id):
    row = query_one("""
        SELECT COALESCE(SUM(score), 0) AS total
        FROM scores
        WHERE player_id = %s
          AND id > (SELECT COALESCE(MAX(id), 0) FROM scores
                    WHERE player_id = %s AND target_country = 'RESET')
    """, (player_id, player_id))

    return int(row["total"])


def top_players(limit=5):
    return query_all("""
        SELECT username, points
        FROM players
        ORDER BY points DESC
        LIMIT %s
    """, (limit,))


def last_rounds(player_id, limit=8):
    return query_all("""
        SELECT played_at, target_country, stops, money_spent, score, completed
        FROM scores
        WHERE player_id = %s
        ORDER BY id DESC
        LIMIT %s
    """, (player_id, limit))
