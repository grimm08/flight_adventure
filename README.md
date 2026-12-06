# Flight Adventure

A web game made as a school project. The player starts at Helsinki airport (EFHK) with 10,000 EUR. The game picks a random target country, and the player flies there through a number of stops, choosing the airports on a map. Money is spent on tickets, so every flight has to be planned.

## How the game works

- A new game starts in Helsinki with 10,000 EUR.
- At the start of a round the game picks a random target country.
- Stops per round = 1 + rounds won. The player flies through the stops and then to the target.
- A ticket costs 0.10 EUR per km. The distance is calculated in Python with `geodesic()`.
- Reaching the target gives 100 points, plus 5 per stop and 1 per 100 EUR left.
- The game is over when the player cannot afford any flight to another country.
- Airports are large airports, or small ones if a country has no large ones.

## How it is built

```
Browser (HTML, CSS, JavaScript, Leaflet map)
   |  fetch + JSON
Flask server (app.py routes, game.py rules)
   |  SQL
MariaDB / MySQL database (airports, countries, players, scores)
```

The browser never talks to the database. `static/api.js` is the only browser file that sends requests to the server.

## Files

| File | What it does |
|---|---|
| `app.py` | The web server. 11 API routes (register, login, logout, player, countries, airports, round/start, quote, fly, reset, scores) and the page itself |
| `game.py` | The game rules: ticket price, score, stops per round, game over |
| `database.py` | All the SQL queries |
| `config.py` | Database login and secret key (do not put this on GitHub) |
| `requirements.txt` | Python packages |
| `templates/index.html` | The page |
| `static/style.css` | Colors and layout |
| `static/app.js` | Buttons, pop-ups, map and game screen |
| `static/api.js` | Sends requests to the server |
| `static/airplane.js` | Flying plane on the home page |
| `static/img/` | Images |

## How to run it

1. **Install the packages.** In the project folder run:
   `pip install -r requirements.txt`
2. **Set up the database.**
   - Import `lp1.sql` (the course database, not included in this repository) so the database `flight_game` has the `airport` and `country` tables.
   - Create the `players` table:
     ```sql
     CREATE TABLE IF NOT EXISTS players (
         id INT AUTO_INCREMENT PRIMARY KEY,
         username VARCHAR(50) NOT NULL UNIQUE,
         password VARCHAR(255) NOT NULL,
         money DECIMAL(12,2) NOT NULL DEFAULT 10000,
         points INT NOT NULL DEFAULT 0,
         current_airport VARCHAR(40)
     );
     ```
   - The `scores` table is created automatically when the server starts.
3. **Edit `config.py`.** Set `DB_USER` and `DB_PASSWORD` to your own database login. The database user needs a normal password (the MariaDB Windows login does not work with Python).
4. **Start the server.** Run `app.py`.
5. **Open the game.** Go to `http://127.0.0.1:5000` in the browser. Do not open `index.html` as a file, because the page needs the server. An internet connection is needed for the map.

## Notes

- The game runs on a local computer. A normal web hosting folder cannot run Flask or the database.
- Passwords are hashed. The round state (target and stops done) is kept on the server in the session, and finished rounds are saved in the `scores` table.
- The contact form on the home page only shows a thank-you message, it does not send anything yet.
- The leaderboard shows the top 5 players by points.
- Keep `config.py` out of GitHub (add it to `.gitignore`).

## Team

- **Inocent** Frontend (html, css, js)
- **Joonas:** Testing
- **Akil:** code patching / editing
- **Filmon:** backend (tietokanta/database)
