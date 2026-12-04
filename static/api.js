// api.js - talks to the Flask backend (app.py).
// app.js still calls the same functions as before and gets the same shapes,
// so app.js needs only the small changes listed in the chat.

// Where the Python server runs. Change this to your PythonAnywhere address,
// for example 'https://yourname.pythonanywhere.com'.
// Use '' if the page is served by Flask itself (python app.py).
var API_URL = '';

var current = null;   // last known player, used for the start point of a flight

// ---------- helpers ----------

async function request(method, path, body) {
  var options = {
    method: method,
    credentials: 'include'          // send the login cookie to the server
  };
  if (body !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(body);
  }

  var res;
  try {
    res = await fetch(API_URL + path, options);
  } catch (e) {
    throw { error: 'Cannot reach the server.' };
  }

  var data = {};
  try {
    data = await res.json();
  } catch (e) {
    // no JSON in the answer
  }

  if (!res.ok || data.ok === false) {
    throw { error: data.error || 'Server error (' + res.status + ').' };
  }
  return data;
}

// server player -> the shape app.js uses
function toPlayer(p) {
  current = {
    username: p.name,
    money: p.money,
    points: p.points,
    airport: p.airport_ident,
    airportName: p.airport_name,
    country: p.country,
    lat: p.latitude,
    lon: p.longitude
  };
  return current;
}

// server player -> the round object app.js uses (null if no round is going on)
function toRound(p) {
  if (!p.target) return null;
  return { target: p.target, stops: p.stops_needed, done: p.stops_done };
}

async function getScores() {
  return request('GET', '/api/scores');
}

// ---------- the api object used by app.js ----------

var api = {
  login: async function (name, pass) {
    var data = await request('POST', '/api/login', { username: name, password: pass });
    return toPlayer(data.player);
  },

  register: async function (name, pass) {
    var data = await request('POST', '/api/register', { username: name, password: pass });
    return toPlayer(data.player);
  },

  logout: async function () {
    await request('POST', '/api/logout');
    current = null;
    return { ok: true };
  },

  // is the browser still logged in? (used when the page loads)
  me: async function () {
    var data = await request('GET', '/api/player');
    return { player: toPlayer(data.player), round: toRound(data.player) };
  },

  countries: async function () {
    var data = await request('GET', '/api/countries');
    return data.countries;
  },

  airports: async function (country) {
    var data = await request('GET', '/api/airports?country=' + encodeURIComponent(country));
    return data.airports.map(function (a) {
      return { ident: a.ident, name: a.name, lat: a.latitude, lon: a.longitude };
    });
  },

  startRound: async function () {
    var data = await request('POST', '/api/round/start');
    toPlayer(data.player);
    if (data.game_over) {
      var s = await getScores();
      return { gameOver: true, finalScore: s.game_score };
    }
    return { target: data.player.target, stops: data.player.stops_needed, done: 0 };
  },

  quote: async function (ident) {
    var data = await request('GET', '/api/quote?ident=' + encodeURIComponent(ident));
    return { km: data.km, price: data.price };
  },

  fly: async function (ident) {
    var from = { lat: current.lat, lon: current.lon };
    var data = await request('POST', '/api/fly', { ident: ident });
    var player = toPlayer(data.player);

    // not enough money for this ticket
    if (data.flown === false) {
      var lost = await getScores();
      return { failed: true, gameOver: true, finalScore: lost.game_score, player: player };
    }

    var res = {
      from: from,
      to: { lat: player.lat, lon: player.lon },
      player: player,
      done: data.player.stops_done,
      reached: data.round_won === true,
      score: 0,
      gameOver: data.game_over === true && data.round_won !== true,
      finalScore: 0
    };

    if (res.reached || res.gameOver) {
      var s = await getScores();
      res.finalScore = s.game_score;
      if (res.reached) {
        res.score = s.history[0].score;   // newest row = the round just won
      }
    }
    return res;
  },

  reset: async function () {
    var data = await request('POST', '/api/reset');
    return toPlayer(data.player);
  },

  scores: async function () {
    var s = await getScores();
    return {
      top: s.top,
      last: s.history.slice(0, 5).map(function (r) {
        return { target: r.target, stops: r.stops, score: r.score };
      })
    };
  }
};
