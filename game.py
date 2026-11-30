"""
The rules of the game. No Flask, no SQL.
If you want to change how the game plays, you change this file.
"""

from geopy.distance import geodesic

import database


START_MONEY = 20000.0      # money a new game starts with
PRICE_PER_KM = 0.10       # ticket price = kilometres * this
POINTS_FOR_GOAL = 100     # base points for reaching the target country
POINTS_PER_STOP = 5       # extra points for every stop you made
EURO_PER_POINT = 100      # 1 extra point for every 100 EUR left over


def ticket_price(from_ident, to_ident):
    """Returns (kilometres, price in euros) between two airports."""
    start = database.get_airport(from_ident)
    end = database.get_airport(to_ident)

    if start is None or end is None:
        return None, None

    start_point = (float(start["latitude_deg"]), float(start["longitude_deg"]))
    end_point = (float(end["latitude_deg"]), float(end["longitude_deg"]))

    km = geodesic(start_point, end_point).km
    return km, km * PRICE_PER_KM


def round_score(stops, money_left):
    """Score for one finished round."""
    return (POINTS_FOR_GOAL
            + POINTS_PER_STOP * stops
            + int(money_left // EURO_PER_POINT))


def stops_needed(player_id):
    """The game gets harder: one more stop for every round you have won."""
    return 1 + database.completed_rounds_since_reset(player_id)


def is_game_over(player_id):
    """
    True when the player cannot fly anywhere any more:
    money is gone, or money is less than the cheapest flight abroad.
    """
    player = database.get_player(player_id)
    money = float(player["money"])

    if money <= 0:
        return True

    km = database.cheapest_km_to_any_other_country(player["current_airport"])
    if km is None:
        return False

    return money < km * PRICE_PER_KM


def can_reach_country(player_id, country_name):
    """Does the player still have enough money to reach this country?"""
    player = database.get_player(player_id)
    km = database.cheapest_km_to_country(player["current_airport"], country_name)

    if km is None:
        return False

    return float(player["money"]) >= km * PRICE_PER_KM