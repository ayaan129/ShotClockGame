// The steal: a baseline camera behind the basket, looking out at the half court.
// You stand in the free-throw circle with your back to us; four of theirs spread
// around the 3-point line, one of them holding the ball (the server decides who).
//
// It fills the window behind the scoreboard and is drawn like the arena: chunky
// 4px art pixels, a crowd in the home team's colors around the floor, outlined
// sprites for the players.
//
//   StealScene.mount(canvas, game, area)  draw it; area = { top, bottom } is the band of
//                                         the window (css px) left free for the action
//   StealScene.layout(area)               redraw for a new window size
//   StealScene.reveal(outcome, onCall, onDone)
//   StealScene.stop()
// mount and layout return { boxes }: each opponent's click area in css px.
//
// Court coordinates are in feet: X across (0 = the middle, + = right as the
// camera sees it), d out from the near baseline toward half court, h up.

const StealScene = (() => {
  const PX = 4;                    // css px per art pixel, the same as the arena
  const CAM_D = -14;               // the camera hangs 14 ft behind the baseline...
  const CAM_LOW = 36;              // ...36 ft up, looking out over the basket (higher on tall, narrow screens)
  const BASKET_D = 5.25;

  const SKIN = ["#ffdbac", "#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#5c3a1e"];
  const HAIR = ["#1b1b1b", "#2e1c10", "#5a3a1e", "#b8893f", "#1b1b1b", "#0f0f0f"];
  const WOOD = ["#dba86e", "#d7a369", "#deac73", "#d4a065", "#d9a56b"];
  const LINE = [247, 243, 234];
  const INK = "#07090d";
  const STANDS = [20, 25, 34];

  // Four spots just outside the arc (radius 23.75 ft around the basket), left to right.
  const SPOTS = [-62, -26, 26, 62].map((deg) => {
    const a = (deg * Math.PI) / 180, r = 25;
    return { X: r * Math.sin(a), d: BASKET_D + r * Math.cos(a) };
  });
  const USER_SPOT = { X: 0, d: 21.5 };   // the middle of the free-throw semicircle

  let canvas = null, ctx = null;
  let W = 0, H = 0, CX = 0, F = 100, Y0 = 0, CAM_H = CAM_LOW;
  let bg = null;                         // stands + floor, rebuilt per size
  let fans = [];                         // in the stands, drawn each frame so they can jump
  let teams = null;                      // { user, opp, home, away, userIsHome }
  let players = [];                      // the four opponents + you
  let seedKey = "";
  let anim = null;
  let last = {};                         // the last frame's options, to redraw after a resize
  const spr = document.createElement("canvas");
  const sil = document.createElement("canvas");

  // ---------------------------------------------------------------------------
  // Projection and color helpers
  // ---------------------------------------------------------------------------

  function project(X, d, h = 0) {
    const z = d - CAM_D;
    return { x: CX + (F * X) / z, y: Y0 + (F * (CAM_H - h)) / z, s: F / z };
  }

  function rgb(hex) {
    const n = parseInt(hex.slice(1), 16);
    return [n >> 16, (n >> 8) & 255, n & 255];
  }
  function mix(a, b, t) { return a.map((v, i) => Math.round(v + (b[i] - v) * t)); }
  const shade = (hex, t) => mix(rgb(hex), [0, 0, 0], t);
  const css = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
  const luminance = (hex) => { const [r, g, b] = rgb(hex); return 0.299 * r + 0.587 * g + 0.114 * b; };

  // A small seeded random, so the same possession looks the same on every redraw.
  function seeded(seed) {
    let h = 2166136261;
    for (const ch of seed) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
    return () => {
      h = Math.imul(h ^ (h >>> 15), 2246822507);
      h = Math.imul(h ^ (h >>> 13), 3266489909);
      return ((h ^= h >>> 16) >>> 0) / 4294967296;
    };
  }

  // ---------------------------------------------------------------------------
  // Framing: fit the players into the free band of the window
  // ---------------------------------------------------------------------------

  function frameCamera(area) {
    W = Math.ceil(innerWidth / PX);
    H = Math.ceil(innerHeight / PX);
    CX = W / 2;
    const top = area.top / PX + 3;
    const bottom = Math.max(top + 30, area.bottom / PX - 2);
    const zNear = Math.min(...SPOTS.map((s) => s.d)) - CAM_D;
    const zFar = Math.max(...SPOTS.map((s) => s.d)) - CAM_D;
    const spread = Math.max(...SPOTS.map((s) => Math.abs(s.X) / (s.d - CAM_D)));
    CAM_H = CAM_LOW;
    let kFeet = CAM_H / zNear;            // near wings' feet: lowest point
    let kHead = (CAM_H - 8) / zFar;       // far slots' marks over their heads: highest point
    const fitHeight = (bottom - top) / (kFeet - kHead);
    const fitWidth = (W / 2 - 8) / spread;
    const biggest = 6 * zNear;            // nearest player at most 6 art px per foot
    F = Math.max(30, Math.min(fitHeight, fitWidth, biggest));
    if (fitWidth < fitHeight) {
      // a tall, narrow window: raise the camera so the court spreads down the screen
      const target = (bottom - top) * 0.8;
      CAM_H = Math.min(110, Math.max(CAM_LOW, (target / F - 8 / zFar) / (1 / zNear - 1 / zFar)));
      kFeet = CAM_H / zNear;
      kHead = (CAM_H - 8) / zFar;
    }
    // spare room goes mostly above the players, so the court runs up toward the board
    const spare = bottom - top - (kFeet - kHead) * F;
    Y0 = bottom - spare * 0.3 - kFeet * F;
  }

  // ---------------------------------------------------------------------------
  // The backdrop: stands, courtside boards and the floor, built once per size
  // ---------------------------------------------------------------------------

  function buildBackdrop() {
    const off = document.createElement("canvas");
    off.width = W; off.height = H;
    const g = off.getContext("2d");
    g.fillStyle = css(STANDS);
    g.fillRect(0, 0, W, H);

    // risers: a lighter step every row behind the far end
    g.fillStyle = "rgb(35,42,54)";
    for (let k = 0; k < 40; k++) {
      const p = project(0, 100 + 3 * k, 2.2 * k);
      if (p.y < -2) break;
      g.fillRect(0, Math.round(p.y), W, 1);
    }

    // courtside LED board along the far end, in home colors like the arena's
    const b0 = project(0, 99, 0), b1 = project(0, 99, 3);
    const half = (F * 34) / (99 - CAM_D);
    const by = Math.round(b1.y), bh = Math.max(2, Math.round(b0.y - b1.y));
    g.fillStyle = INK;
    g.fillRect(Math.round(CX - half) - 1, by - 1, Math.round(half * 2) + 2, bh + 2);
    g.fillStyle = css(shade(teams.home.primary, 0.25));
    g.fillRect(Math.round(CX - half), by, Math.round(half * 2), bh);
    g.fillStyle = teams.home.secondary;
    const mark = Math.max(4, Math.round(half / 5));
    for (let x = CX - half + mark / 2; x + mark < CX + half; x += mark * 2) {
      g.fillRect(Math.round(x), by + Math.floor(bh / 3), mark, Math.max(1, Math.round(bh / 3)));
    }

    // the floor, pixel by pixel; everything that isn't floor stays transparent
    const img = g.createImageData(W, H);
    const paint = shade(teams.home.primary, 0.12);
    const apron = shade(teams.home.primary, 0.45);
    const circle = rgb(teams.home.primary);
    const woods = WOOD.map(rgb);
    const avgWood = rgb("#d9a66b");
    for (let y = Math.max(0, Math.ceil(Y0 + 1)); y < H; y++) {
      const z = (F * CAM_H) / (y + 0.5 - Y0);
      const d = z + CAM_D;
      if (d > 100) continue;
      const tol = 0.75 * Math.max(z / F, (z * z) / (F * CAM_H));   // a line is about 1 px wide
      const boardsShow = (F * 1.1) / z >= 2;                         // boards blur together far away
      const far = Math.min(1, Math.max(0, (d - 20) / 80));           // 0 near .. 1 at the far end
      for (let x = 0; x < W; x++) {
        const X = ((x + 0.5 - CX) * z) / F;
        const ax = Math.abs(X);
        if (ax > 30) continue;
        let c;
        if (ax > 25 + tol || d > 94 + tol) {
          c = apron;
        } else {
          const m = d > 47 ? 94 - d : d;        // the far half mirrors the near one
          const board = Math.floor((X + 100) / 1.1);
          c = boardsShow ? woods[(board * 7 + Math.floor((d + board * 3.7) / 9)) % woods.length] : avgWood;
          if (ax < 8 && m < 19) c = paint;
          if (Math.hypot(X, d - 47) < 6) c = circle;
          const onLine =
            Math.abs(ax - 25) < tol || Math.abs(d - 94) < tol ||                 // sidelines, far baseline
            (m < 19 && Math.abs(ax - 8) < tol) ||                                // lane lines
            (ax < 8 && Math.abs(m - 19) < tol) ||                                // free-throw line
            (m >= 19 && Math.abs(Math.hypot(X, m - 19) - 6) < tol) ||            // FT circle, top half
            (m < 19 && Math.abs(Math.hypot(X, m - 19) - 6) < tol &&
              Math.floor(Math.atan2(m - 19, X) * 6) % 2 === 0) ||                // ...dashed bottom half
            (m < 14 && Math.abs(ax - 22) < tol) ||                               // corner threes
            (m >= 14 && Math.abs(Math.hypot(X, m - BASKET_D) - 23.75) < tol) ||  // the arc
            Math.abs(d - 47) < tol ||                                            // half court
            Math.abs(Math.hypot(X, d - 47) - 6) < tol;                           // center circle
          if (onLine) c = LINE;
          // a glossy band of light across the near floor, like the arena's finish
          const gloss = Math.max(0, 1 - Math.abs(d - 24) / 16) * 0.09;
          c = mix(c, [255, 245, 225], gloss);
        }
        c = mix(c, [40, 20, 6], 0.32 * far * far);   // the far floor a little darker
        const i = (y * W + x) * 4;
        img.data[i] = c[0]; img.data[i + 1] = c[1]; img.data[i + 2] = c[2]; img.data[i + 3] = 255;
      }
    }
    const floorLayer = document.createElement("canvas");
    floorLayer.width = W; floorLayer.height = H;
    floorLayer.getContext("2d").putImageData(img, 0, 0);
    g.drawImage(floorLayer, 0, 0);

    // darken the edges, so the eye settles on the players
    const v = g.createRadialGradient(W / 2, H * 0.6, Math.min(W, H) * 0.35, W / 2, H * 0.6, Math.max(W, H) * 0.85);
    v.addColorStop(0, "rgba(0,0,0,0)");
    v.addColorStop(1, "rgba(0,0,0,0.5)");
    g.fillStyle = v;
    g.fillRect(0, 0, W, H);
    return off;
  }

  // The crowd: rows rising behind the far baseline and along both sidelines.
  function buildFans() {
    const rand = seeded(`${seedKey}:fans`);
    const pick = (list) => list[Math.floor(rand() * list.length)];
    const shirt = () => {
      const r = rand();
      if (r < 0.55) return { color: teams.home.primary, side: "home" };
      if (r < 0.8) return { color: teams.home.secondary, side: "home" };
      if (r < 0.88) return { color: pick(["#f4f4f4", "#1d1d1d", "#6b7280"]), side: "home" };
      return { color: teams.away.primary, side: "away" };
    };
    const out = [];
    const MAX_FS = 1.45;                      // the arena's front-row fans are this big
    // Seats sit on a fine grid; up close, where real-size fans would be huge, more of
    // the grid is used so the crowd stays the arena's size and stays packed.
    const add = (X, d, h, i, j) => {
      const p = project(X, d, h);
      const natural = p.s * 0.36;             // art px per fan-sprite unit (a fan is ~9 units tall)
      const every = Math.max(1, Math.min(4, Math.round((4 * MAX_FS) / natural)));
      if (i % every || j % every) return;
      const fs = Math.min(natural, MAX_FS);
      if (p.y < -12 || p.y > H + 12 || p.x < -12 || p.x > W + 12 || fs < 0.15) return;
      if (rand() < 0.1) return;               // an empty seat here and there
      const s = shirt();
      const haze = Math.min(0.7, Math.max(0, (d - CAM_D - 60) / 140));
      out.push({
        x: p.x, y: p.y, fs, z: d - CAM_D, side: s.side, phase: rand() * 6.28, energy: 0.5 + rand() * 0.5,
        shirt: css(mix(rgb(s.color), STANDS, haze)),
        shirtTop: css(mix(shade(s.color, 0.18), STANDS, haze)),
        skin: css(mix(rgb(pick(SKIN)), STANDS, haze)),
        hair: css(mix(rgb(pick(HAIR)), STANDS, haze)),
      });
    };
    for (let k = 0; k < 160; k++) {           // far end: a row every 0.75 ft of depth
      const d = 101 + 0.75 * k, h = 1 + 0.55 * k;
      if (project(0, d, h + 4).y < -12) break;
      for (let j = 0; j < 248; j++) add(-80 + 0.65 * j, d, h, k, j);
    }
    for (const side of [-1, 1]) {             // along the sidelines
      for (let k = 0; k < 120; k++) {
        const X = side * (32 + 0.75 * k), h = 1 + 0.55 * k;
        for (let j = 0; j < 200; j++) add(X, -30 + 0.65 * j, h, k, j);
      }
    }
    return out.sort((a, b) => b.z - a.z);
  }

  function drawFans(cheer) {
    for (const f of fans) {
      const s = f.fs;
      const head = Math.max(1, Math.round(4 * s));
      const bw = Math.max(2, Math.round(6 * s));
      const bh = Math.max(1, Math.round(5 * s));
      let dy = 0, armsUp = false;
      if (cheer && f.side === cheer.side) {
        dy = -Math.round(Math.abs(Math.sin(cheer.t / 110 + f.phase)) * 3 * s * f.energy);
        armsUp = Math.sin(cheer.t / 160 + f.phase) > -0.2;
      }
      const x = Math.round(f.x - bw / 2), y = Math.round(f.y - head - bh) + dy;
      const hx = x + Math.floor((bw - head) / 2);
      ctx.fillStyle = f.shirt; ctx.fillRect(x, y + head, bw, bh);
      if (bh > 2) { ctx.fillStyle = f.shirtTop; ctx.fillRect(x, y + head, bw, 1); }
      ctx.fillStyle = f.skin; ctx.fillRect(hx, y, head, head);
      if (head > 1) { ctx.fillStyle = f.hair; ctx.fillRect(hx, y, head, Math.max(1, Math.round(s))); }
      if (armsUp) {
        const arm = Math.max(1, Math.round(s)), armH = Math.max(2, Math.round(5 * s));
        ctx.fillStyle = f.shirt;
        ctx.fillRect(x - arm, y, arm, armH);
        ctx.fillRect(x + bw, y, arm, armH);
      }
    }
  }

  // ---------------------------------------------------------------------------
  // Players: blocky sprites with a dark outline, like the rest of the arena
  // ---------------------------------------------------------------------------

  // 3x5 digits for jersey numbers
  const DIGITS = ["111101101101111", "010110010010111", "111001111100111", "111001111001111", "101101111001001",
                  "111100111001111", "111100111101111", "111001001010010", "111101111101111", "111101111001111"];

  function drawNumber(g, n, cx, top, color, maxW) {
    const str = String(n);
    const w = str.length * 4 - 1;
    if (w > maxW) return;
    g.fillStyle = color;
    let x = Math.round(cx - w / 2);
    for (const ch of str) {
      const bits = DIGITS[+ch];
      for (let i = 0; i < 15; i++) if (bits[i] === "1") g.fillRect(x + (i % 3), top + Math.floor(i / 3), 1, 1);
      x += 4;
    }
  }

  function drawBall(g, x, y, s) {
    const r = Math.max(1, Math.round(0.5 * s));
    const cx = Math.round(x), cy = Math.round(y);
    g.fillStyle = INK;
    for (let dy = -r - 1; dy <= r + 1; dy++) {
      const w = Math.round(Math.sqrt(Math.max(0, (r + 1.2) ** 2 - dy * dy)));
      g.fillRect(cx - w, cy + dy, w * 2 + 1, 1);
    }
    g.fillStyle = "#e0702a";
    for (let dy = -r; dy <= r; dy++) {
      const w = Math.round(Math.sqrt(Math.max(0, (r + 0.2) ** 2 - dy * dy)));
      g.fillRect(cx - w, cy + dy, w * 2 + 1, 1);
    }
    if (r >= 2) {
      g.fillStyle = "#ffa45c";
      g.fillRect(cx - Math.ceil(r / 2), cy - Math.ceil(r / 2), 1, 1);   // a glint
      g.fillStyle = "#6b2a0a";
      g.fillRect(cx - r, cy, r * 2 + 1, 1);
      g.fillRect(cx, cy - r, 1, r * 2 + 1);
    }
  }

  // One player into context g, standing at (x, y) with s px per foot.
  // facing: "front" | "back"; pose: "ready" (opponents), "guard" (you, arms out), "shoot".
  function paintPlayer(g, pl, x, y, s, withBall) {
    const { colors, facing, pose, skin, hair, shoe, number } = pl;
    const box = (fx, fy, w, h, color) => {
      const l = Math.round(x + fx * s), r = Math.round(x + (fx + w) * s);
      const t = Math.round(y - (fy + h) * s), b = Math.round(y - fy * s);
      g.fillStyle = color;
      g.fillRect(l, t, Math.max(1, r - l), Math.max(1, b - t));
    };
    const trim = colors.secondary;
    const dark = css(shade(colors.primary, 0.28));
    const wide = pose === "guard" ? 0.3 : 0;

    // shoes with a stripe in the team's second color, then socks and legs
    box(-0.68 - wide, 0, 0.56, 0.34, shoe);
    box(0.12 + wide, 0, 0.56, 0.34, shoe);
    if (s >= 4) { box(-0.68 - wide, 0.12, 0.56, 0.1, trim); box(0.12 + wide, 0.12, 0.56, 0.1, trim); }
    box(-0.52 - wide, 0.34, 0.34, 0.4, "#f4f4f4");
    box(0.18 + wide, 0.34, 0.34, 0.4, "#f4f4f4");
    box(-0.52 - wide * 0.6, 0.74, 0.34, 1.36, skin);
    box(0.18 + wide * 0.6, 0.74, 0.34, 1.36, skin);
    // shorts: side trim and a darker right side for some shape
    box(-0.74, 2.05, 1.48, 1.15, colors.primary);
    box(0.36, 2.05, 0.38, 1.15, dark);
    if (s >= 3) { box(-0.74, 2.05, 0.16, 1.15, trim); box(0.58, 2.05, 0.16, 1.15, trim); }
    // arms
    if (pose === "guard") {
      box(-1.62, 4.2, 0.95, 0.34, skin);   // out to the sides
      box(0.67, 4.2, 0.95, 0.34, skin);
      box(-1.7, 4.2, 0.34, 0.8, skin);     // hands up
      box(1.36, 4.2, 0.34, 0.8, skin);
    } else if (pose === "shoot") {
      box(-0.64, 4.9, 0.34, 1.7, skin);
      box(0.3, 4.9, 0.34, 1.7, skin);
    } else {
      box(-1.04, 3.0, 0.34, 2.0, skin);
      box(0.7, 3.0, 0.34, 2.0, skin);
    }
    // jersey: body, shaded side, trim at the arm holes
    box(-0.72, 3.2, 1.44, 1.95, colors.primary);
    box(0.36, 3.2, 0.36, 1.95, dark);
    if (s >= 3) { box(-0.72, 4.6, 0.16, 0.55, trim); box(0.56, 4.6, 0.16, 0.55, trim); }
    if (facing === "front" && s >= 3) box(-0.2, 4.85, 0.4, 0.3, skin);   // V-neck
    const numTop = Math.round(y - (facing === "back" ? 4.8 : 4.5) * s);
    if (s >= 3.2) drawNumber(g, number, x, numTop, pl.numberColor, Math.round(1.3 * s));
    // head
    box(-0.16, 5.1, 0.32, 0.22, skin);
    box(-0.36, 5.3, 0.72, 0.82, skin);
    if (facing === "back") {
      box(-0.38, 5.45, 0.76, 0.72, hair);
    } else {
      box(-0.38, 5.9, 0.76, 0.26, hair);
      if (s >= 4.5) { box(-0.22, 5.6, 0.12, 0.12, INK); box(0.1, 5.6, 0.12, 0.12, INK); }
    }
    if (withBall) drawBall(g, x + 1.05 * s, y - 3.3 * s, s);
  }

  // Draw a player as a sprite with a 1px dark outline, so it reads on the floor.
  function drawPlayer(pl, x, y, s, withBall) {
    const w = Math.ceil(4.6 * s) + 8, h = Math.ceil(7.4 * s) + 8;
    spr.width = w; spr.height = h;
    sil.width = w; sil.height = h;
    const g = spr.getContext("2d");
    const ox = Math.round(x) - Math.floor(w / 2), oy = Math.round(y) - (h - 4);
    paintPlayer(g, pl, x - ox, y - oy, s, withBall);
    const k = sil.getContext("2d");
    k.drawImage(spr, 0, 0);
    k.globalCompositeOperation = "source-in";
    k.fillStyle = INK;
    k.fillRect(0, 0, w, h);
    // shadow on the floor, then the outline, then the player
    ctx.fillStyle = "rgba(0,0,0,0.35)";
    const sw = Math.round((2 + (pl.pose === "guard" ? 0.6 : 0)) * s);
    ctx.fillRect(Math.round(x - sw / 2), Math.round(y - 0.1 * s), sw, Math.max(1, Math.round(0.3 * s)));
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) ctx.drawImage(sil, ox + dx, oy + dy);
    ctx.drawImage(spr, ox, oy);
  }

  function makePlayers(game) {
    const rand = seeded(`${game.id}:${game.log.length}`);
    const pick = (list) => list[Math.floor(rand() * list.length)];
    const numberColor = (c) =>
      Math.abs(luminance(c.primary) - luminance(c.secondary)) > 60 ? c.secondary
        : luminance(c.primary) > 150 ? "#111111" : "#ffffff";
    const used = new Set();
    const number = () => {
      let n;
      do { n = Math.floor(rand() * 35); } while (used.has(n));
      used.add(n);
      return n;
    };
    const base = (colors, facing, pose) => ({
      colors, facing, pose, skin: pick(SKIN), hair: pick(HAIR),
      shoe: rand() < 0.6 ? "#f2f2f2" : "#1d1d1d", number: number(), numberColor: numberColor(colors),
    });
    const opp = SPOTS.map((spot, i) => ({ ...base(teams.opp, "front", "ready"), ...spot, index: i }));
    const you = { ...base(teams.user, "back", "guard"), ...USER_SPOT, you: true };
    return [...opp, you];
  }

  // ---------------------------------------------------------------------------
  // Drawing a frame
  // ---------------------------------------------------------------------------

  function frame(opts = {}) {
    last = opts;
    const { ball = null, marks = {}, ring = null, cheer = null } = opts;
    ctx.drawImage(bg, 0, 0);
    drawFans(cheer);
    const placed = players.map((pl) => ({ pl, ...project(pl.X, pl.d) })).sort((a, b) => a.y - b.y);
    for (const { pl, x, y, s } of placed) {
      if (ring && ring.index === pl.index) {
        // a pixel ring on the floor around whoever really had it
        ctx.fillStyle = ring.color;
        const rx = 1.4 * s, ry = Math.max(1.5, 0.5 * s);
        for (let a = 0; a < 64; a++) {
          const t = (a / 64) * Math.PI * 2;
          ctx.fillRect(Math.round(x + Math.cos(t) * rx), Math.round(y + Math.sin(t) * ry), 1, 1);
        }
      }
      drawPlayer(pl, x, y, s, ball && ball.holder === pl);
      const mark = marks[pl.index];
      if (mark) {
        const m = Math.max(2, Math.round(0.6 * s));
        const t = Math.round(y - 7.4 * s) - m;
        ctx.fillStyle = INK;
        ctx.fillRect(Math.round(x - m / 2) - 1, t - 1, m + 2, m + 2);
        ctx.fillStyle = mark;
        ctx.fillRect(Math.round(x - m / 2), t, m, m);
      }
    }
    if (ball && ball.at) drawBall(ctx, ball.at.x, ball.at.y, ball.at.s);
  }

  // Each opponent's clickable area in css px, roomy enough for a thumb.
  function hitBoxes() {
    return players.filter((pl) => !pl.you).map((pl) => {
      const { x, y, s } = project(pl.X, pl.d);
      const w = Math.max(3 * s, 13), h = Math.max(8 * s, 17);
      return { left: (x - w / 2) * PX, top: (y - h + 0.6 * s) * PX, width: w * PX, height: h * PX };
    });
  }

  function layout(area) {
    frameCamera(area);
    canvas.width = W;
    canvas.height = H;
    canvas.style.width = `${W * PX}px`;
    canvas.style.height = `${H * PX}px`;
    ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    bg = buildBackdrop();
    fans = buildFans();
    frame(last);
    return { boxes: hitBoxes() };
  }

  // ---------------------------------------------------------------------------
  // Reveal: what happened on the guess
  // ---------------------------------------------------------------------------

  const ease = (t) => (t < 0 ? 0 : t > 1 ? 1 : t * t * (3 - 2 * t));
  const lerp = (a, b, t) => a + (b - a) * t;

  function reveal(outcome, onCall, onDone) {
    const you = players.find((pl) => pl.you);
    const picked = players[outcome.picked];
    const handler = players[outcome.ball_handler];
    const start = { X: you.X, d: you.d };
    const handlerStart = { X: handler.X, d: handler.d };
    const userSide = teams.userIsHome ? "home" : "away";
    const happy = outcome.kind === "steal" ? userSide : userSide === "home" ? "away" : "home";
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const DURATION = 1900;
    let called = false;
    const t0 = performance.now();
    cancelAnimationFrame(anim);

    const step = (now) => {
      const t = reduce ? DURATION : now - t0;
      // you lunge toward the player you picked
      const lunge = ease(t / 450) * (outcome.kind === "steal" ? 0.75 : 0.55);
      you.X = lerp(start.X, picked.X, lunge);
      you.d = lerp(start.d, picked.d, lunge);
      const marks = { [outcome.picked]: outcome.kind === "steal" ? "#4ade80" : "#ff5d5d" };
      const ring = t > 250 ? { index: outcome.ball_handler, color: Math.floor(t / 160) % 2 ? "#ffb000" : "#fff3c4" } : null;
      const cheer = t > 450 && !reduce ? { side: happy, t } : null;
      let ball = { holder: handler };

      if (outcome.kind === "steal" && t > 600) {
        // the ball comes to you
        const k = ease((t - 600) / 450);
        const a = project(handler.X, handler.d, 3.3), b = project(you.X, you.d, 4.4);
        ball = { at: { x: lerp(a.x + 1.05 * a.s, b.x, k), y: lerp(a.y, b.y, k), s: lerp(a.s, b.s, k) } };
      } else if (outcome.kind === "three" && t > 550) {
        // a jumper toward the basket behind the camera: the ball grows and drops out of view
        handler.pose = "shoot";
        const k = ease((t - 550) / 1000);
        const a = project(handler.X, handler.d, 7);
        ball = { at: { x: lerp(a.x, CX, k), y: lerp(a.y, H + 20, k) - Math.sin(k * Math.PI) * H * 0.25, s: lerp(a.s, F / 8, k) } };
      } else if (outcome.kind === "and_one" && t > 500) {
        // a drive into the paint
        const k = ease((t - 500) / 900);
        handler.X = lerp(handlerStart.X, 1.5, k);
        handler.d = lerp(handlerStart.d, 13.5, k);
      }

      frame({ ball, marks, ring, cheer });
      if (!called && t > 450) { called = true; onCall(); }
      if (t < DURATION) {
        anim = requestAnimationFrame(step);
      } else {
        setTimeout(onDone, reduce ? 1400 : 500);
      }
    };
    anim = requestAnimationFrame(step);
  }

  return {
    mount(el, game, area) {
      cancelAnimationFrame(anim);
      canvas = el;
      const userIsHome = game.user_is_home;
      teams = {
        user: game.user.colors, opp: game.opponent.colors, userIsHome,
        home: userIsHome ? game.user.colors : game.opponent.colors,
        away: userIsHome ? game.opponent.colors : game.user.colors,
      };
      seedKey = game.id;
      players = makePlayers(game);
      last = {};
      return layout(area);
    },
    layout(area) { return canvas ? layout(area) : { boxes: [] }; },
    reveal,
    stop() { cancelAnimationFrame(anim); },
  };
})();
