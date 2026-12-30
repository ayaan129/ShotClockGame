// Shot Clock web UI. All game logic lives on the server (engine/);
// this file only draws the state it gets back and sends button presses.
//
// Other files on the page:
//   arena.js  the pixel-art arena behind everything (crowd, stands, court)
//   steal.js  the full-window court scene for the steal minigame
//   style.css every look; index.html is just the empty containers
//
// How a click turns into a new screen:
//
//   click / key  ->  handle(button)        reads the button's data-* attributes
//                ->  act(body)             POST /api/games/{id}/actions
//                ->  game = response       the server's full game state
//                ->  recordNewLines        adds to the play-by-play summary
//                ->  describeMoment        the jumbotron's big line (BUCKET!, TURNOVER...)
//                ->  react                 crowd cheers and green home lights
//                ->  render                jumbotron + ring band + buttons
//                ->  ShotClock.reset       a fresh 24 if you have the ball
//
// Sections below, in order: constants and state, server calls, teams and the
// crowd, play-by-play bookkeeping, rendering (jumbotron, band, buttons), the
// steal minigame, the 24-second decision clock, and input handling.

const DEFENSES = [
  { id: "man_pressure", name: "Press", desc: "Forces turnovers, but gives up easier shots" },
  { id: "zone", name: "Zone", desc: "Takes away 2s, leaves 3s more open" },
  { id: "prevent_threes", name: "Prevent", desc: "Takes away 3s, opens up the lane" },
];

const BOOSTS = {
  weakness: "🔥 WEAKNESS",
  good_look: "✅ GOOD LOOK",
  clutch_three: "🧊 CLUTCH 3",
};

const REVEALS = {
  weakness: "🔥 You found their weakness!",
  even: "➖ Even matchup.",
  strength: "🧱 They defend this well.",
};

let game = null;            // latest state from the server (see game_view in web/app.py)
// Which panel the buttons area shows. Lives only in the browser:
//   main        plays (offense) or defenses (defense), plus situational buttons
//   shots       a play was picked: choose 2 or 3 (ui also holds play, hold, info)
//   holdPlay    holding for the last shot: pick the play to run at the buzzer
//   steal       the steal court is up, waiting for a pick
//   stealReveal the steal court is playing out the result; buttons stay hidden
let ui = { mode: "main" };
let entries = [];           // play-by-play with clock, score and tone, oldest first
let message = null;         // the jumbotron's big line: { text, tone }
let busy = false;           // true while a request is in flight; blocks double clicks

// Small helpers used everywhere below.

const $ = (id) => document.getElementById(id);
const pct = (x) => `${Math.round(x * 100)}%`;
const pct1 = (x) => `${(x * 100).toFixed(1)}%`;
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------------------------------------------------------------------------
// Server calls
// ---------------------------------------------------------------------------

// fetch() wrapper: sends JSON, returns parsed JSON, and turns an error
// response into a thrown Error carrying the server's message and status.
async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    const err = new Error(detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// Runs one server round trip with every button disabled, and shows any
// error as a toast. All the functions that talk to the server go through this.
let expired = false;
async function withBusy(fn) {
  if (busy) return;
  busy = true;
  setDisabled(true);
  try {
    await fn();
  } catch (err) {
    toast(err.message);
    // The server forgot this game (it restarted or slept): deal a new one.
    if (err.status === 404 && game) expired = true;
  } finally {
    busy = false;
    setDisabled(false);
  }
  if (expired) {
    expired = false;
    newGame("random");
  }
}

// Start over: "random" (optionally a replayed seed) or "daily".
function newGame(mode, seed = null) {
  return withBusy(async () => {
    game = await api("/api/games", { method: "POST", body: JSON.stringify({ mode, seed }) });
    revealToken++;
    leaveSteal();
    ui = { mode: "main" };
    entries = [periodEntry(game)];
    message = openingMessage(game);
    setTeams(game);
    render({ fresh: true });
    ShotClock.reset();
  });
}

// Send one decision to the server and redraw everything from the reply.
// body matches ActionRequest in web/app.py, e.g. { type: "defense", defense: "zone" }.
function act(body) {
  return withBusy(async () => {
    const before = game;
    game = await api(`/api/games/${game.id}/actions`, { method: "POST", body: JSON.stringify(body) });
    ui = { mode: "main" };
    recordNewLines(before, game);
    message = describeMoment(before, game);
    react(before, game);
    render({ before });
    ShotClock.reset();
  });
}

// A play was picked: fetch its shot chances and boosts, then show the 2 / 3 buttons.
function pickPlay(play, hold = false) {
  return withBusy(async () => {
    const info = await api(`/api/games/${game.id}/shots?play=${encodeURIComponent(play)}`);
    ui = { mode: "shots", play, hold, info };
    render();
  });
}

// ---------------------------------------------------------------------------
// Teams, home court and the crowd
// ---------------------------------------------------------------------------

const homeTeam = (g) => (g.user_is_home ? g.user : g.opponent);
const awayTeam = (g) => (g.user_is_home ? g.opponent : g.user);

// Push both teams' colors into CSS variables (--home, --away...) and the arena canvas.
function setTeams(g) {
  const home = homeTeam(g).colors;
  const away = awayTeam(g).colors;
  const root = document.documentElement.style;
  root.setProperty("--home", home.primary);
  root.setProperty("--home-2", home.secondary);
  root.setProperty("--away", away.primary);
  root.setProperty("--away-2", away.secondary);
  root.setProperty("--band-fg", textOn(home.primary));
  Arena.setTeams(home, away);
  clearTimeout(celebrateTimer);
  $("band").classList.remove("celebrate");
  Arena.setTension(0);
}

// Score changes and stops make the right side of the crowd go wild.
function react(before, after) {
  const userSide = after.user_is_home ? "home" : "away";
  const oppSide = after.user_is_home ? "away" : "home";
  const userPts = after.user_score - before.user_score;
  const oppPts = after.opp_score - before.opp_score;
  if (userPts > 0) Arena.cheer(userSide, userPts >= 3 ? 1 : 0.7);
  if (oppPts > 0) Arena.cheer(oppSide, oppPts >= 3 ? 1 : 0.7);
  const homePts = after.user_is_home ? userPts : oppPts;
  if (homePts > 0) celebrateHome();
  const stop = !before.user_has_ball && oppPts === 0 && after.log.length > before.log.length;
  if (stop) Arena.cheer(userSide, 0.45);
  Arena.setTension(after.is_over ? 0 : after.seconds_left <= 30 ? 1 : after.seconds_left <= 60 ? 0.5 : 0);
  if (after.is_over) {
    const homeWon = (after.user_is_home && after.result === "WIN") || (!after.user_is_home && after.result === "LOSS");
    if (after.result !== "PUSH") Arena.cheer(homeWon ? "home" : "away", 1);
  }
}

// A home bucket turns the arena's accent lights and the ring band green.
let celebrateTimer;
function celebrateHome() {
  Arena.celebrate();
  const band = $("band");
  band.classList.remove("celebrate");
  void band.offsetWidth;            // restart the blink if it's already running
  band.classList.add("celebrate");
  clearTimeout(celebrateTimer);
  celebrateTimer = setTimeout(() => band.classList.remove("celebrate"), 3000);
}

// The jumbotron's big line for what just happened.
function describeMoment(before, after) {
  if (after.period > before.period) return { text: after.period === 5 ? "OVERTIME!" : `${periodShort(after.period)}!`, tone: "neutral" };
  if (after.is_over) {
    return { text: `FINAL · ${after.result === "WIN" ? "YOU WIN!" : after.result === "LOSS" ? "YOU LOSE" : "TIE GAME"}`,
             tone: after.result === "WIN" ? "good" : after.result === "LOSS" ? "bad" : "neutral" };
  }
  if (after.last_steal) return stealCall(after.last_steal);
  const line = after.log[after.log.length - 1] || "";
  const userPts = after.user_score - before.user_score;
  const oppPts = after.opp_score - before.opp_score;
  const wasOffense = before.user_has_ball;
  if (/timeout/i.test(line)) return { text: "TIMEOUT", tone: "neutral" };
  if (/shot clock violation/i.test(line)) return { text: "SHOT CLOCK!", tone: "bad" };
  if (/free throws/i.test(line)) {
    // Your free throws after their foul, or theirs after yours.
    const made = wasOffense ? userPts : oppPts;
    const good = wasOffense ? made === 2 : made === 0;
    const bad = wasOffense ? made === 0 : made === 2;
    return { text: `${wasOffense ? "FOULED · " : ""}FREE THROWS ${made}/2`, tone: good ? "good" : bad ? "bad" : "neutral" };
  }
  if (userPts === 3) return { text: "FROM DOWNTOWN!", tone: "good" };
  if (userPts > 0) return { text: "BUCKET!", tone: "good" };
  if (oppPts > 0) return { text: `${after.opponent.abbreviation} SCORES`, tone: "bad" };
  if (/turnover/i.test(line)) return wasOffense ? { text: "TURNOVER", tone: "bad" } : { text: "TAKEAWAY!", tone: "good" };
  return wasOffense ? { text: "NO GOOD", tone: "bad" } : { text: "DEFENSE!", tone: "good" };
}

// The big call after a steal attempt.
function stealCall(st) {
  if (st.kind === "steal") return { text: "COOKIES", tone: "good" };
  return st.kind === "three" ? { text: "THREE", tone: "bad" } : { text: "AND 1", tone: "bad" };
}

// Readable text on any team color.
function textOn(hex) {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [n >> 16, (n >> 8) & 255, n & 255];
  return 0.299 * r + 0.587 * g + 0.114 * b > 150 ? "#07090d" : "#ffffff";
}

// ---------------------------------------------------------------------------
// Play-by-play bookkeeping
// ---------------------------------------------------------------------------

// The short name of a period, for the scoreboard: 4TH, OT, 2OT...
const periodShort = (period) => (period === 4 ? "4TH" : period === 5 ? "OT" : `${period - 4}OT`);

// A section heading in the summary, at the start of a period.
function periodEntry(g, text = "") {
  return { kind: "period", title: g.period_name.toUpperCase(), text,
           when: clock(g.seconds_left), score: `${g.user_score}-${g.opp_score}` };
}

// Lines from one action, oldest first. When regulation (or an overtime) ends
// tied, the engine logs a "Tied at the end..." line and starts the next period
// in the same action, so the lines before it belong to the old period at 0:00.
function recordNewLines(before, after) {
  const fresh = after.log.slice(before.log.length);
  const tone = after.user_score > before.user_score ? "good" : after.opp_score > before.opp_score ? "bad" : "";
  const score = `${after.user_score}-${after.opp_score}`;
  let inNewPeriod = after.period === before.period;
  for (const text of fresh) {
    if (!inNewPeriod && /^Tied at the end/.test(text)) {
      entries.push(periodEntry(after, text));
      inNewPeriod = true;
      continue;
    }
    entries.push({ text, tone, score, when: inNewPeriod ? clock(after.seconds_left) : "0:00" });
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

// Redraw after any change: scoreboard, the ring band's newest line, and buttons.
function render({ before = null, fresh = false } = {}) {
  renderJumbotron(before);
  if (fresh) {
    Band.show({ text: openingMessage(game).text }, branding(game));
  } else if (before && game.is_over) {
    const final = finalBand(game);
    Band.show(final, final);
  } else if (before && game.log.length > before.log.length) {
    const tone = game.is_over
      ? { WIN: "good", LOSS: "bad", PUSH: "" }[game.result]
      : entries.at(-1)?.tone || "";
    Band.show({ text: game.log[game.log.length - 1], tag: bandTag(before, game), tone }, branding(game));
  }
  renderControls();
}

// The main screen's first line, from the score you inherit.
function openingMessage(g) {
  const d = g.start_score_diff;
  if (d < 0) return { text: "COMEBACK TIME", tone: "neutral" };
  if (d > 0) return { text: "CLOSE IT OUT", tone: "neutral" };
  return { text: "ALL TIED UP", tone: "neutral" };
}

// A team's abbreviation as a little badge in its colors.
function chip(team) {
  const c = team.colors;
  return `<span class="team-chip" style="--chip-bg:${c.primary};--chip-fg:${textOn(c.primary)};--chip-edge:${c.secondary}">${esc(team.abbreviation)}</span>`;
}

// A side panel of the cube: the team's color strip and a shot-clock face.
// (Timeouts live in the bars under the score; possession in the clock box.)
function sidePanel(g, team, which) {
  return `
    <div class="face side ${which}">
      <div class="side-screen led-screen" style="--strip:${team.colors.primary};--strip-2:${team.colors.secondary}">
        <span class="side-strip" aria-hidden="true"></span>
        ${shotClockHtml("side")}
      </div>
    </div>`;
}

// A shot-clock face: the seconds left to decide, inside a ring that drains.
// ShotClock (below) keeps every face on the page up to date.
function shotClockHtml(size) {
  return `
    <div class="shotclock ${size}" ${size === "side" ? 'aria-hidden="true"' : 'role="timer" aria-label="Seconds left to decide"'}>
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <circle class="sc-track" cx="24" cy="24" r="20"></circle>
        <circle class="sc-ring" cx="24" cy="24" r="20" pathLength="100"></circle>
      </svg>
      <span class="sc-num">24</span>
    </div>`;
}

// Your timeouts as long LED bars: 3 slots in regulation, 2 in overtime.
function timeoutBars(g) {
  const slots = g.period > 4 ? 2 : 3;
  return Array.from({ length: slots }, (_, i) =>
    `<span class="to-bar ${i < g.user_timeouts ? "on" : ""}"></span>`).join("");
}

// One team's end of the score bar. Home sits on the left, like a real arena board.
function bugTeam(g, team, score, { isUser, isHome }) {
  const scoreEl = `<span class="led score" data-score="${isUser ? "user" : "opp"}">${score}</span>`;
  const you = isUser ? '<span class="you" title="Your team" aria-label="Your team">★</span>' : "";
  return isHome
    ? `<div class="bug-team left">${chip(team)}${you}${scoreEl}</div>`
    : `<div class="bug-team right">${scoreEl}${you}${chip(team)}</div>`;
}

// Possession lights built into the clock box, one pointing at each team. The
// one for the team with the ball is lit; both always take the same space.
function possArrow(g, team, isHome) {
  const lit = !g.is_over && g.user_has_ball === (team === g.user);
  return `<span class="poss ${isHome ? "home" : "away"} ${lit ? "on" : ""}"
    ${lit ? `title="${esc(team.abbreviation)} ball"` : 'aria-hidden="true"'}>${isHome ? "◀" : "▶"}</span>`;
}

// Rebuilds the whole scoreboard cube from `game`. `before` (the previous
// state) is only passed right after an action, to animate what changed.
function renderJumbotron(before) {
  const g = game;
  const home = homeTeam(g);
  const away = awayTeam(g);
  const homeIsUser = g.user_is_home;
  const low = g.seconds_left <= 24 && !g.is_over;
  const flash = before && message?.tone === "good";

  $("scoreboard").innerHTML = `
    ${sidePanel(g, home, "left")}
    <div class="face front">
      <div class="main-screen led-screen">
        <div class="video ${flash ? "flash" : ""}">
          <div class="message ${message?.tone || ""} ${before ? "pop" : ""}">${esc(message?.text || "")}</div>
          <div class="video-sub">${esc(away.abbreviation)} @ ${esc(home.abbreviation)} · ${g.is_over ? (g.period > 4 ? `FINAL/${periodShort(g.period)}` : "FINAL") : esc(g.period_name.toUpperCase())}</div>
        </div>
        <div class="bug">
          ${bugTeam(g, home, homeIsUser ? g.user_score : g.opp_score, { isUser: homeIsUser, isHome: true })}
          <div class="bug-mid">
            ${possArrow(g, home, true)}
            <div class="time">
              <span class="period">${g.is_over ? "FINAL" : periodShort(g.period)}</span>
              <span class="clock ${low ? "low" : ""}">${clock(g.seconds_left)}</span>
            </div>
            ${possArrow(g, away, false)}
          </div>
          ${bugTeam(g, away, homeIsUser ? g.opp_score : g.user_score, { isUser: !homeIsUser, isHome: false })}
        </div>
        <div class="to-row ${homeIsUser ? "left" : "right"}" role="img" aria-label="Your timeouts left: ${g.user_timeouts}">
          <span class="to-label">★ ${esc(g.user.abbreviation)} TIMEOUTS</span>
          <span class="to-bars">${timeoutBars(g)}</span>
        </div>
      </div>
    </div>
    ${sidePanel(g, away, "right")}`;

  if (before) {
    if (g.user_score !== before.user_score) bump("user");
    if (g.opp_score !== before.opp_score) bump("opp");
  }
}

// Pops a score that just changed (the .bump animation in style.css).
function bump(who) {
  document.querySelector(`[data-score="${who}"]`)?.classList.add("bump");
}

// At the buzzer the band shows only FINAL and the winner, on both sides of the ring.
function finalBand(g) {
  const tone = { WIN: "good", LOSS: "bad" }[g.result] || "";
  if (g.result === "PUSH") return { tag: "FINAL", tone, text: "TIE GAME" };
  const winner = g.result === "WIN" ? g.user : g.opponent;
  return { tag: "FINAL", tone, text: `${winner.name} WINS` };
}

// The line that rides on the other side of the ring from the latest play.
function branding(g) {
  return { tag: "SHOT CLOCK", text: `${awayTeam(g).name} at ${homeTeam(g).name}` };
}

// A short label in front of each play-by-play line on the band.
function bandTag(before, after) {
  if (after.is_over) return "FINAL";
  if (after.period > before.period) return periodShort(after.period);
  const userPts = after.user_score - before.user_score;
  const oppPts = after.opp_score - before.opp_score;
  if (userPts > 0) return `+${userPts} ${after.user.abbreviation}`;
  if (oppPts > 0) return `+${oppPts} ${after.opponent.abbreviation}`;
  return clock(after.seconds_left);
}

// The ring band under the board. It's one long loop of text, longer than the
// visible front: the extra length is the back of the board, out of sight. Each
// of the three band pieces (left end, front, right end) shows its own slice of
// the loop, so text comes around the right end, crosses the front, turns away
// around the left end and disappears behind, then comes round again.
const Band = (() => {
  const SPEED = 75;          // px per second
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let pieces = [];           // { strip, start, width } for left, front, right
  let visible = 0;           // total visible length across the three pieces
  let loop = 0;              // the whole ring: front + sides + the hidden back
  let offset = 0;            // how far the ring has turned
  let items = [];            // { html, at } positions along the ring
  let current = null;        // the latest { tag, tone, text } and the branding line
  let lastT = null;

  function measure() {
    const rig = document.querySelector(".rig");
    rig.style.setProperty("--cube-h", `${$("scoreboard").offsetHeight}px`);
    let start = 0;
    pieces = [...document.querySelectorAll("#band .band-led")].map((led) => {
      const piece = { strip: led.querySelector(".band-strip"), start, width: led.clientWidth };
      start += piece.width;
      return piece;
    });
    visible = start;
    loop = Math.max(visible * 2, 1200);
  }

  function itemHtml({ tag, tone, text }) {
    return `${tag ? `<span class="tag ${tone || ""}">${esc(tag)}</span>` : ""}<span>${esc(text.toUpperCase())}</span>`;
  }

  // Each item is drawn twice, one loop apart, so it wraps around seamlessly.
  function build() {
    const html = items.map(({ html, at }) =>
      `<span class="band-item" style="left:${at}px">${html}</span>` +
      `<span class="band-item" style="left:${at + loop}px">${html}</span>`).join("");
    for (const p of pieces) p.strip.innerHTML = html;
  }

  function place() {
    for (const p of pieces) p.strip.style.transform = `translateX(${-(p.start + offset)}px)`;
  }

  function tick(t) {
    requestAnimationFrame(tick);
    if (lastT !== null && pieces.length) {
      offset = (offset + (SPEED * Math.min(t - lastT, 100)) / 1000) % loop;
      place();
    }
    lastT = t;
  }

  function layout() {
    if (!current) return;
    measure();
    // The newest line starts just around the right end, about to come into view.
    const enter = (offset + visible) % loop;
    items = [
      { html: itemHtml(current.message), at: enter },
      { html: itemHtml(current.branding), at: (enter + loop / 2) % loop },
    ];
    build();
    if (reduceMotion) {
      // No scrolling: park the newest line in the middle of the front.
      const width = pieces[1].strip.querySelector(".band-item")?.offsetWidth || 0;
      offset = (enter - pieces[1].start - (pieces[1].width - width) / 2 + loop) % loop;
    }
    place();
  }

  addEventListener("resize", layout);
  if (!reduceMotion) requestAnimationFrame(tick);

  return {
    show(message, branding) {
      current = { message, branding };
      $("band-sr").textContent = `${message.tag ? `${message.tag}: ` : ""}${message.text}`;
      layout();
    },
  };
})();

// A button. `key` is the keyboard shortcut shown in its corner.
function choice({ key, title, sub = "", big = "", extra = "", special = false, data }) {
  const attrs = Object.entries(data).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ");
  return `
    <button class="choice ${special ? "special" : ""}" data-key="${key}" ${attrs}>
      <span class="key">${key}</span>
      <span class="choice-title">${title}</span>
      ${big ? `<span class="choice-big">${big}</span>` : ""}
      ${sub ? `<span class="choice-sub">${sub}</span>` : ""}
      ${extra}
    </button>`;
}

// Draws the buttons panel for the current ui.mode (see the list at the top).
function renderControls() {
  const g = game;
  const el = $("controls");
  if (ui.mode === "stealReveal") return;   // the court scene is playing out; leave it be

  if (g.is_over) {
    const margin = Math.abs(g.user_score - g.opp_score);
    const ot = g.period > 4 ? ` in ${g.period === 5 ? "overtime" : periodShort(g.period)}` : "";
    const text = { WIN: `You won by ${margin}${ot}.`, LOSS: `You lost by ${margin}${ot}.`, PUSH: "Tied at the buzzer." }[g.result];
    el.innerHTML = `
      <div class="final">
        <p class="final-result ${g.result}">${g.result === "PUSH" ? "TIE" : g.result}</p>
        <p>${text} Final: ${esc(g.user.abbreviation)} ${g.user_score} – ${g.opp_score} ${esc(g.opponent.abbreviation)}</p>
        <div class="row">
          <button class="px-btn primary" data-new="random">NEW GAME</button>
          ${g.seed !== null ? `<button class="px-btn" data-replay="${g.seed}">REPLAY</button>` : ""}
          <button class="px-btn" data-new="daily">DAILY</button>
        </div>
        <button class="px-btn small summary-open" data-summary data-key="p">VIEW PLAY-BY-PLAY<span class="key-hint"> (P)</span></button>
      </div>`;
    return;
  }

  if (ui.mode === "steal") return renderSteal(el);
  if (ui.mode === "shots") return renderShots(el);
  if (ui.mode === "holdPlay") return renderPlays(el, { hold: true });
  if (g.user_has_ball) return renderPlays(el, { hold: false });
  return renderDefense(el);
}

// Offense: the three plays, then any situational buttons the server allows
// (game.actions). hold=true is the last-shot play picker, with plays only.
function renderPlays(el, { hold }) {
  const g = game;
  let key = 1;
  const plays = g.plays.map((p) => choice({
    key: key++,
    title: p.name,
    sub: `${pct(p.turnover_risk)} turnover risk`,
    data: { play: p.id, hold: hold ? "1" : "" },
  })).join("");

  let specials = "";
  if (!hold) {
    const t = g.tuning;
    if (g.actions.includes("catch_and_shoot")) {
      specials += choice({
        key: key++, special: true, title: "🎯 Catch & shoot",
        sub: `${pct(t.catch_and_shoot_turnover_risk)} turnover risk · wide-open look`,
        data: { play: "catch_and_shoot" },
      });
    }
    if (g.actions.includes("timeout")) {
      specials += choice({
        key: key++, special: true, title: "⏸ Timeout",
        sub: "Sets up an inbounds play with a catch-and-shoot option",
        data: { act: "timeout" },
      });
    }
    if (g.actions.includes("run_out_clock")) {
      specials += choice({
        key: key++, special: true, title: "⌛ Run out the clock",
        sub: `Dribble out the last ${g.seconds_left}s, no shot. They may foul you`,
        data: { act: "run_out" },
      });
    }
    if (g.actions.includes("hold_for_last_shot")) {
      specials += choice({
        key: key++, special: true, title: "⏳ Hold for last shot",
        sub: "Run the clock out, shoot at the buzzer",
        data: { mode: "holdPlay" },
      });
    }
  }

  const heading = hold ? "LAST SHOT. PICK THE PLAY"
    : g.inbounds_play_pending ? "INBOUNDS PLAY. CALL IT"
    : "YOUR BALL. CALL A PLAY";

  el.innerHTML = `
    <div class="panel-head">${shotClockHtml("mini")}<h2>${heading}</h2><span class="hint">keys 1–${key - 1}</span></div>
    ${hold ? '<div class="reveal inbounds">⏳ The clock will run out on this possession.</div>' : ""}
    ${g.cpu_may_foul ? `<div class="reveal strength">✋ ${esc(g.opponent.abbreviation)} is behind and may foul you to stop the clock. You'd shoot 2 free throws.</div>` : ""}
    <div class="grid">${plays}</div>
    ${specials ? `<div class="section-label">SITUATIONAL</div><div class="grid">${specials}</div>` : ""}
    ${hold ? '<button class="back" data-back>◀ Back</button>' : ""}`;
}

// After a play is picked: reveal the matchup, then show 2 and 3 with their
// chances and boosts. The keys are 2 and 3 so the key matches the points.
function renderShots(el) {
  const { info, hold, play } = ui;
  const isCatch = play === "catch_and_shoot";
  const playName = isCatch ? "Catch & shoot" : game.plays.find((p) => p.id === play).name;
  const weaknessBoost = info.shots[0].boosts.find((b) => b.id === "weakness");
  const reveal = isCatch
    ? '<div class="reveal inbounds">🎯 Wide-open look off the inbound.</div>'
    : `<div class="reveal ${info.matchup}">${REVEALS[info.matchup]}${
        weaknessBoost ? ` Attacking it is worth +${pct(weaknessBoost.amount)} on your shot.` : ""}</div>`;

  const shots = info.shots.map((s) => choice({
    key: s.value,
    title: s.name,
    big: pct(s.pct),
    sub: s.boosts.length ? `chance to make (${pct(s.base_pct)} before boosts)` : "chance to make",
    extra: s.boosts.length
      ? `<span class="boosts">${s.boosts.map((b) =>
          `<span class="boost ${b.id}">${BOOSTS[b.id]} +${pct(b.amount)}</span>`).join("")}</span>`
      : "",
    data: { shot: s.value },
  })).join("");

  el.innerHTML = `
    <div class="panel-head">${shotClockHtml("mini")}<h2>${esc(playName.toUpperCase())}${hold ? " (LAST SHOT)" : ""}. WHICH SHOT?</h2><span class="hint">keys 2 / 3</span></div>
    ${reveal}
    <div class="grid shots">${shots}</div>`;
}

// ---------------------------------------------------------------------------
// The steal minigame
// ---------------------------------------------------------------------------

// The whole window becomes the court, behind the scoreboard. steal.js draws
// it; this part shows/hides it and lays invisible buttons over the 4 players.
//
//   "Go for steal" -> ui steal -> renderSteal (court up, picks placed)
//   pick a player  -> stealPick -> server decides -> StealScene.reveal plays it
//                  -> onCall: COOKIES / THREE / AND 1 on court, band, crowd
//                  -> onDone: leaveSteal, back to the normal panel
const stage = () => $("steal-stage");

// The part of the window under the scoreboard and above the caption.
function stealArea() {
  const top = $("band").getBoundingClientRect().bottom;
  const caption = stage().querySelector(".steal-caption");
  const bottom = innerHeight - (caption.hidden ? 0 : caption.offsetHeight + 16);
  return { top, bottom };
}

// One transparent button over each player, sized from StealScene's hit boxes.
function placePicks(boxes) {
  stage().querySelector(".steal-picks").innerHTML = boxes.map((b, i) => `
    <button class="steal-pick" data-steal="${i}" data-key="${i + 1}"
      style="left:${b.left}px;top:${b.top}px;width:${b.width}px;height:${b.height}px"
      aria-label="Jump the ${esc(game.tuning.steal_spots[i])}"><span class="key">${i + 1}</span></button>`).join("");
}

// Hide the normal layout and bring up the court, ready for a pick.
function renderSteal(el) {
  el.innerHTML = "";
  scrollTo(0, 0);
  document.body.classList.add("stealing");
  const st = stage();
  st.hidden = false;
  st.querySelector(".steal-call").hidden = true;
  st.querySelector(".steal-caption").hidden = false;
  st.querySelector(".steal-canvas").setAttribute("aria-label",
    `You at the free-throw circle, four ${game.opponent.name} players on the 3-point line`);
  const { boxes } = StealScene.mount(st.querySelector(".steal-canvas"), game, stealArea());
  placePicks(boxes);
}

// Put the page back to normal. Safe to call when the court isn't up.
function leaveSteal() {
  StealScene.stop();
  document.body.classList.remove("stealing");
  const st = stage();
  st.hidden = true;
  st.querySelector(".steal-picks").innerHTML = "";
}

// Resizing redraws the court and moves the click areas with the players.
addEventListener("resize", () => {
  if (stage().hidden) return;
  const { boxes } = StealScene.layout(stealArea());
  if (ui.mode === "steal") placePicks(boxes);
});

// Send the guess, then play it out on the court before moving on.
let revealToken = 0;   // bumped by each reveal and each new game, so a stale one stops
function stealPick(target) {
  return withBusy(async () => {
    const before = game;
    const after = await api(`/api/games/${game.id}/actions`, { method: "POST", body: JSON.stringify({ type: "steal", target }) });
    const token = ++revealToken;
    game = after;
    ui = { mode: "stealReveal" };
    recordNewLines(before, after);
    const st = stage();
    st.querySelector(".steal-picks").innerHTML = "";
    st.querySelector(".steal-caption").hidden = true;
    const outcome = after.last_steal;
    StealScene.reveal(outcome,
      () => {   // the call: jumbotron, crowd, band, and the call on the court
        if (token !== revealToken) return;
        message = stealCall(outcome);
        react(before, after);
        renderJumbotron(before);
        const call = st.querySelector(".steal-call");
        call.textContent = message.text;
        call.className = `steal-call ${message.tone}`;
        call.hidden = false;
        if (outcome.kind === "steal") {
          Band.show({ text: after.log.at(-1), tag: "STEAL", tone: "good" }, branding(after));
        } else {
          Band.show({ text: "You reach I teach", tag: bandTag(before, after), tone: "bad" }, branding(after));
        }
      },
      () => {   // done: back to the game
        if (token !== revealToken) return;
        leaveSteal();
        ui = { mode: "main" };
        if (after.is_over) {
          message = describeMoment(before, after);
          renderJumbotron(null);
          const final = finalBand(after);
          Band.show(final, final);
        }
        renderControls();
        ShotClock.reset();
      });
  });
}

// Defense: the three defenses, then steal / foul when the server allows them.
function renderDefense(el) {
  const g = game;
  let key = 1;
  const defenses = DEFENSES.map((d) => choice({
    key: key++, title: d.name, sub: d.desc, data: { defense: d.id },
  })).join("");

  let specials = "";
  if (g.actions.includes("go_for_steal")) {
    specials += choice({
      key: key++, special: true, title: "🎲 Go for steal",
      sub: `Guess which of the 4 on the arc has the ball (${pct(g.tuning.steal_success_rate)}). Guess wrong and they score`,
      data: { mode: "steal" },
    });
  }
  if (g.actions.includes("foul")) {
    specials += choice({
      key: key++, special: true, title: "✋ Foul",
      sub: "They shoot 2 free throws, then you get the ball",
      data: { act: "foul" },
    });
  }

  el.innerHTML = `
    <div class="panel-head"><h2>${esc(g.opponent.abbreviation)} BALL. PICK A DEFENSE</h2><span class="hint">keys 1–${key - 1}</span></div>
    <div class="grid">${defenses}</div>
    ${specials ? `<div class="section-label">SITUATIONAL</div><div class="grid">${specials}</div>` : ""}`;
}

// The end-of-game summary: every line in order, with a heading for each period.
function openSummary() {
  const g = game;
  $("summary-final").innerHTML = `
    <span class="final-result ${g.result}">${g.result === "PUSH" ? "TIE" : g.result}</span>
    <span>${chip(g.user)} ${g.user_score} – ${g.opp_score} ${chip(g.opponent)}</span>
    <span class="summary-period">${g.period > 4 ? `FINAL/${periodShort(g.period)}` : "FINAL"}</span>`;
  $("feed").innerHTML = entries.map((e) => e.kind === "period"
    ? `<li class="feed-period">
         <span class="period-title">${esc(e.title)}</span>
         <span class="when">${e.when}</span>
         ${e.text ? `<span class="period-note">${esc(e.text)}</span>` : ""}
         <span class="score-at">${e.score}</span>
       </li>`
    : `<li class="${e.tone}">
         <span class="when">${e.when}</span>
         <span>${esc(e.text)}</span>
         <span class="score-at">${e.score}</span>
       </li>`).join("");
  const dialog = $("summary");
  dialog.showModal();
  $("feed").scrollTop = 0;
}

// ---------------------------------------------------------------------------
// Decision shot clock: 24 seconds to make each call
// ---------------------------------------------------------------------------

// Offense only: starts fresh after every action while you have the ball, and
// running out is a shot clock violation (a turnover). On defense it sits dark.
// The game clock drains along with it, and your play uses exactly the time you
// took. Like a real shot clock, it never runs longer than the game clock.
// It pauses while the tab is hidden and while a request is on its way.
const SHOT_CLOCK_SECONDS = 24;
const ShotClock = (() => {
  let deadline = null;     // performance.now() when time is up; null when stopped
  let paused = null;       // seconds left, while the tab is hidden
  let length = SHOT_CLOCK_SECONDS;   // this possession's clock: 24, or less near the end

  const left = () => (deadline === null ? null : Math.max(0, (deadline - performance.now()) / 1000));

  function draw() {
    const t = paused ?? left();
    const idle = t === null;
    const text = idle ? "--" : t > 5 ? String(Math.ceil(t)) : t.toFixed(1);
    // the ring drains in tenth-of-a-second steps, like an LED clock
    const share = idle ? 0 : Math.ceil(t * 10) / (length * 10);
    // the game clock runs down with you while you decide
    const gameClock = document.querySelector(".bug .clock");
    if (gameClock && game && !idle) {
      const used = length - t;
      gameClock.textContent = clock(Math.max(0, game.seconds_left - Math.floor(used)));
    }
    for (const el of document.querySelectorAll(".shotclock")) {
      el.classList.toggle("idle", idle);
      el.classList.toggle("low", !idle && t <= 5);
      el.querySelector(".sc-num").textContent = text;
      el.querySelector(".sc-ring").style.strokeDashoffset = String(100 - share * 100);
    }
  }

  function tick() {
    requestAnimationFrame(tick);
    draw();
    if (deadline !== null && paused === null && left() <= 0 && !busy) {
      deadline = null;
      expire();
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (deadline === null) return;
    if (document.hidden) {
      paused = left();
    } else if (paused !== null) {
      deadline = performance.now() + paused * 1000;
      paused = null;
    }
  });

  requestAnimationFrame(tick);
  return {
    reset() {
      paused = null;
      const onOffense = game && !game.is_over && game.user_has_ball;
      length = onOffense ? Math.min(SHOT_CLOCK_SECONDS, game.seconds_left) : SHOT_CLOCK_SECONDS;
      deadline = onOffense ? performance.now() + length * 1000 : null;
      draw();
    },
    // Whole seconds taken so far this possession (at least 1): what the play costs.
    secondsUsed() {
      const t = paused ?? left();
      if (t === null) return undefined;
      return Math.max(1, Math.min(length, Math.ceil(length - t)));
    },
  };
})();

// The decision clock hit 0 on offense: the server records a turnover.
function expire() {
  if (!game || game.is_over || !game.user_has_ball) return;
  toast("Shot clock violation! You ran out of time to call it.");
  act({ type: "violation" });
}

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------

// Every button carries data-* attributes saying what it does; this turns them
// into the right call. Clicks and number keys both end up here.
function handle(button) {
  const d = button.dataset;
  if (d.summary !== undefined) return openSummary();
  if (d.close !== undefined) return $("summary").close();
  if (d.new) return newGame(d.new);
  if (d.replay) return newGame("random", Number(d.replay));
  if (d.back !== undefined) { ui = { mode: "main" }; return renderControls(); }
  if (d.mode === "holdPlay") { ui = { mode: "holdPlay" }; return renderControls(); }
  if (d.mode === "steal") { ui = { mode: "steal" }; return renderControls(); }
  if (d.steal !== undefined) return stealPick(Number(d.steal));
  if (d.act) return act({ type: d.act });
  if (d.defense) return act({ type: "defense", defense: d.defense });
  if (d.play) return pickPlay(d.play, d.hold === "1");
  if (d.shot) {
    const shot = Number(d.shot);
    const seconds_used = ShotClock.secondsUsed();
    if (ui.play === "catch_and_shoot") return act({ type: "catch_and_shoot", shot, seconds_used });
    if (ui.hold) return act({ type: "hold", play: ui.play, shot });   // holding runs the whole clock
    return act({ type: "offense", play: ui.play, shot, seconds_used });
  }
}

document.addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button && !busy) handle(button);
});

// A click on the dim backdrop (outside the box) closes the summary.
$("summary").addEventListener("click", (e) => {
  if (e.target === e.currentTarget) e.currentTarget.close();
});

document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || busy || $("summary").open) return;
  // Esc backs out of the last-shot play picker. Once a play is picked, you're committed to it.
  if (e.key === "Escape" && ui.mode === "holdPlay") {
    ui = { mode: "main" };
    return renderControls();
  }
  const scope = stage().hidden ? $("controls") : stage();
  const button = scope.querySelector(`[data-key="${CSS.escape(e.key)}"]`);
  if (button) {
    e.preventDefault();
    handle(button);
  }
});

// Gray out every button while a request is in flight.
function setDisabled(disabled) {
  document.querySelectorAll("button").forEach((b) => { b.disabled = disabled; });
}

// A short message at the bottom of the screen (errors, shot clock violations).
let toastTimer;
function toast(text) {
  const el = $("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

// Kick things off: deal a random game as soon as the page loads.
newGame("random");
