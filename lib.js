/* Destination Board: pure logic (no DOM) so it can be tested in node. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PL = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var POSITIONS = ['DEL', 'GND', 'TWR', 'APP', 'DEP'];
  var TOWER_LEVEL = { TWR: 1, APP: 1, DEP: 1 };
  var PROFILES = {
    jet: { speed: 800, overhead: 25, label: 'Reaktiivlennuk' },
    turbo: { speed: 480, overhead: 15, label: 'Turbopropeller' },
    ga: { speed: 200, overhead: 6, label: 'Light aircraft' }
  };

  function haversineKm(lat1, lon1, lat2, lon2) {
    var R = 6371, rad = Math.PI / 180;
    var dLat = (lat2 - lat1) * rad, dLon = (lon2 - lon1) * rad;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.asin(Math.sqrt(a));
  }

  function estimateMinutes(km, profile) {
    var p = PROFILES[profile] || PROFILES.jet;
    return Math.round(km / p.speed * 60 + p.overhead);
  }

  function median(arr) {
    var s = arr.slice().sort(function (a, b) { return a - b; });
    var m = s.length >> 1;
    return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2);
  }

  function fmtDur(min) {
    var h = Math.floor(min / 60), m = Math.round(min % 60);
    return h + ':' + String(m).padStart(2, '0');
  }

  function pad2(n) { return String(n).padStart(2, '0'); }

  /* ---------- VATSIMi live-feed ---------- */

  function blankAtc() { return { any: false, twr: false, positions: [], atis: null }; }

  function parseLiveControllers(feed) {
    var out = {};
    var list = (feed && feed.controllers) || [];
    for (var i = 0; i < list.length; i++) {
      var c = list[i];
      var cs = String(c.callsign || '').toUpperCase();
      var parts = cs.split('_');
      if (parts.length < 2) continue;
      var icao = parts[0], suffix = parts[parts.length - 1];
      if (!/^[A-Z]{4}$/.test(icao)) continue;
      if (suffix === 'ATIS') {
        var e0 = out[icao] || (out[icao] = blankAtc());
        if (!e0.atis) e0.atis = { callsign: cs, freq: String(c.frequency), since: c.logon_time };
        continue;
      }
      if (POSITIONS.indexOf(suffix) < 0) continue;
      if (c.facility === 0 || String(c.frequency) === '199.998') continue;
      var e = out[icao] || (out[icao] = blankAtc());
      e.any = true;
      if (TOWER_LEVEL[suffix]) e.twr = true;
      e.positions.push({ pos: suffix, callsign: cs, freq: String(c.frequency), since: c.logon_time });
    }
    Object.keys(out).forEach(function (k) {
      out[k].positions.sort(function (a, b) { return POSITIONS.indexOf(a.pos) - POSITIONS.indexOf(b.pos); });
    });
    return out;
  }

  function parseEnroute(s) {
    var m = /^(\d{2})(\d{2})$/.exec(String(s || ''));
    if (!m) return null;
    var min = (+m[1]) * 60 + (+m[2]);
    return min > 0 ? min : null;
  }

  /* Flights filed on VATSIM from the departure airport: {EFHK: [{cs, arr, ac, enroute, status}]} */
  function parseLiveFlights(feed) {
    var byDep = {};
    function add(p, status) {
      var fp = p && p.flight_plan;
      if (!fp) return;
      var dep = String(fp.departure || '').toUpperCase();
      var arr = String(fp.arrival || '').toUpperCase();
      if (!/^[A-Z]{4}$/.test(dep) || !/^[A-Z]{4}$/.test(arr) || dep === arr) return;
      (byDep[dep] || (byDep[dep] = [])).push({
        cs: String(p.callsign || '').toUpperCase(),
        arr: arr,
        ac: fp.aircraft_short || '',
        enroute: parseEnroute(fp.enroute_time),
        deptime: fp.deptime || '',
        status: status
      });
    }
    var pilots = (feed && feed.pilots) || [];
    for (var i = 0; i < pilots.length; i++) {
      add(pilots[i], (pilots[i].groundspeed || 0) < 50 ? 'ground' : 'air');
    }
    var pre = (feed && feed.prefiles) || [];
    for (var j = 0; j < pre.length; j++) add(pre[j], 'prefile');
    return byDep;
  }

  function feedSummary(feed) {
    var ctrl = ((feed && feed.controllers) || []).filter(function (c) {
      return c.facility > 0 && !/_ATIS$/i.test(c.callsign || '');
    });
    return { pilots: ((feed && feed.pilots) || []).length, controllers: ctrl.length };
  }

  /* ---------- ATC ajalugu ---------- */

  /* Slot = (Monday=0)*24 + hour, UTC. Maps a local weekday/hour to a UTC slot. */
  function utcSlot(localWd, localHour, offsetMin) {
    var off = Math.round(offsetMin / 60) * 60;
    var week = 7 * 24 * 60;
    var t = (localWd * 24 + localHour) * 60 - off;
    var m = ((t % week) + week) % week;
    return Math.floor(m / 60);
  }

  /* Probabilities for the 24 local hours. weekday=null averages all days. */
  function hourProbs(stats, icao, kind, weekday, offsetMin) {
    var rec = stats && stats.airports && stats.airports[icao];
    var arr = rec ? rec[kind] : null;
    var days = weekday == null ? [0, 1, 2, 3, 4, 5, 6] : [weekday];
    var out = [];
    for (var h = 0; h < 24; h++) {
      var on = 0, tot = 0;
      for (var i = 0; i < days.length; i++) {
        var s = utcSlot(days[i], h, offsetMin);
        tot += stats && stats.samples ? stats.samples[s] : 0;
        on += arr ? arr[s] : 0;
      }
      out.push({ p: tot > 0 ? on / tot : null, n: tot });
    }
    return out;
  }

  /* Consecutive hours where p >= thr. Returns [[start, end), ...]; end may exceed 24. */
  function hourRanges(probs, thr) {
    var ranges = [], start = null;
    for (var h = 0; h < 24; h++) {
      var ok = probs[h].p != null && probs[h].p >= thr;
      if (ok && start === null) start = h;
      if (!ok && start !== null) { ranges.push([start, h]); start = null; }
    }
    if (start !== null) ranges.push([start, 24]);
    if (ranges.length > 1 && ranges[0][0] === 0 && ranges[ranges.length - 1][1] === 24) {
      var first = ranges.shift();
      ranges[ranges.length - 1][1] = 24 + first[1];
    }
    return ranges;
  }

  function fmtRange(r) { return pad2(r[0] % 24) + '–' + (r[1] === 24 ? '24' : pad2(r[1] % 24)); }

  function enoughData(probs) {
    var n = 0;
    for (var i = 0; i < probs.length; i++) n += probs[i].n;
    return n >= 24 * 4;
  }

  /* ---------- Lennujaamad ja kandidaadid ---------- */

  function searchAirports(list, q, limit) {
    q = String(q || '').trim();
    if (!q) return [];
    var U = q.toUpperCase(), L = q.toLowerCase();
    var scored = [];
    for (var i = 0; i < list.length; i++) {
      var a = list[i], s = 0;
      if (a[0] === U || (a[7] && a[7] === U)) s = 100;
      else if (a[0].indexOf(U) === 0) s = 80;
      else if (a[7] && a[7].indexOf(U) === 0) s = 70;
      else if (a[2] && a[2].toLowerCase().indexOf(L) === 0) s = 60;
      else if (a[1].toLowerCase().indexOf(L) >= 0 || (a[2] && a[2].toLowerCase().indexOf(L) >= 0)) s = 40;
      if (s) scored.push([s + (a[6] === 'L' ? 3 : a[6] === 'M' ? 1 : 0), a]);
    }
    scored.sort(function (x, y) { return y[0] - x[0]; });
    return scored.slice(0, limit || 8).map(function (x) { return x[1]; });
  }

  /*
   * Destination candidates.
   * mode 'real': only routes (flights.json) and flights filed on VATSIM.
   * mode 'all': every airport, duration estimated from distance.
   */
  function buildCandidates(o) {
    var from = o.airports.get(o.dep);
    if (!from) return [];
    var real = (o.flightsData && o.flightsData.routes && o.flightsData.routes[o.dep]) || [];
    var liv = (o.liveFlights && o.liveFlights[o.dep]) || [];
    var by = new Map();
    function get(icao) {
      var e = by.get(icao);
      if (!e) { e = { icao: icao, real: [], live: [] }; by.set(icao, e); }
      return e;
    }
    real.forEach(function (r) { get(r.to).real.push(r); });
    liv.forEach(function (f) { get(f.arr).live.push(f); });
    if (o.mode === 'all') {
      o.list.forEach(function (a) { if (a[0] !== o.dep) get(a[0]); });
    }
    var out = [];
    by.forEach(function (e) {
      var a = o.airports.get(e.icao);
      if (!a || e.icao === o.dep) return;
      var km = haversineKm(from[4], from[5], a[4], a[5]);
      var minutes, basis;
      var filed = e.live.filter(function (f) { return f.enroute; }).map(function (f) { return f.enroute; });
      if (e.real.length) { minutes = median(e.real.map(function (r) { return r.min; })); basis = 'real'; }
      else if (filed.length) { minutes = median(filed); basis = 'filed'; }
      else { minutes = estimateMinutes(km, o.profile); basis = 'est'; }
      if (Math.abs(minutes - o.target) > o.tol) return;
      out.push({ icao: e.icao, airport: a, km: Math.round(km), minutes: minutes, basis: basis, real: e.real, live: e.live });
    });
    return out;
  }

  return {
    PROFILES: PROFILES,
    haversineKm: haversineKm,
    estimateMinutes: estimateMinutes,
    median: median,
    fmtDur: fmtDur,
    pad2: pad2,
    parseLiveControllers: parseLiveControllers,
    parseLiveFlights: parseLiveFlights,
    parseEnroute: parseEnroute,
    feedSummary: feedSummary,
    utcSlot: utcSlot,
    hourProbs: hourProbs,
    hourRanges: hourRanges,
    fmtRange: fmtRange,
    enoughData: enoughData,
    searchAirports: searchAirports,
    buildCandidates: buildCandidates
  };
});
