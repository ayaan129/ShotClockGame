// The steal mini-game: a half court seen from a camera raised behind the
// basket, looking out past your player (back to the camera, at the top of the
// free-throw circle) at the four opponents on the 3-point arc. One of them has
// the ball; the server decides which. Drawn at low resolution and scaled up.
//
//   StealScene.mount(canvas, game)      draw the scene; returns the 4 hit boxes
//   StealScene.reveal(outcome, onCall, onDone)   play out what happened
//
// Court coordinates are in feet: X across the court (negative = left, as the
// camera sees it), d out from the baseline toward half court.

const StealScene = (() => {
  const W = 320, H = 200;          // art pixels
  const F = 175;                   // focal length, px: a long lens, so near and far players are closer in size
  const CAM_D = -14;               // camera sits 14 ft behind the baseline...
  const CAM_H = 36;                // ...36 ft up, looking out over the basket
  const Y0 = -57.5;                // screen y of the horizon
  const CX = W / 2;

  const SKIN = ["#ffdbac", "#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#5c3a1e"];
  const HAIR = ["#1b1b1b", "#2e1c10", "#5a3a1e", "#b8893f", "#1b1b1b", "#0f0f0f"];
  const WOOD = ["#dba86e", "#d7a369", "#deac73", "#d4a065", "#d9a56b"];
  const LINE = [244, 241, 234];

  // Four spots just outside the arc (radius 23.75 ft around the basket), left to right.
  const BASKET_D = 5.25;
  const SPOT_ANGLES = [-62, -26, 26, 62];
  const SPOTS = SPOT_ANGLES.map((deg) => {
    const a = (deg * Math.PI) / 180, r = 25;
    return { X: r * Math.sin(a), d: BASKET_D + r * Math.cos(a) };
  });
  const USER_SPOT = { X: 0, d: 21.5 };   // the middle of the free-throw semicircle

  let ctx = null, canvas = null, floor = null;
  let teams = null;                      // { user, opp, home } colors
  let players = [];                      // the four opponents + you
  let anim = null;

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
  function shade(hex, t) { return mix(rgb(hex), [0, 0, 0], t); }
  const css = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
  const luminance = (hex) => { const [r, g, b] = rgb(hex); return 0.299 * r + 0.587 * g + 0.114 * b; };

  // A small seeded random, so each possession's players look the same on every redraw.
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
  // The floor, drawn once per scene, pixel by pixel
  // ---------------------------------------------------------------------------

  function buildFloor(home) {
    const img = ctx.createImageData(W, H);
    const paint = shade(home.primary, 0.12);
    const apron = shade(home.primary, 0.55);
    const stands = [11, 14, 20];
    const woods = WOOD.map(rgb);
    for (let y = 0; y < H; y++) {
      const z = (F * CAM_H) / (y + 0.5 - Y0);
      const d = z + CAM_D;
      const tol = 0.7 * Math.max(z / F, (z * z) / (F * CAM_H));   // a line is about 1 px wide
      for (let x = 0; x < W; x++) {
        const X = ((x + 0.5 - CX) * z) / F;
        const ax = Math.abs(X);
        let c;
        if (ax > 31) {
          c = stands;
        } else if (ax > 25 + tol) {
          c = apron;
        } else {
          // maple boards run toward half court; each board a slightly different tone
          const board = Math.floor((X + 100) / 1.1);
          c = woods[(board * 7 + Math.floor((d + board * 3.7) / 9)) % woods.length];
          if (ax < 8 && d < 19) c = paint;
          const onLine =
            Math.abs(ax - 25) < tol ||                                              // sidelines
            (d < 19 && Math.abs(ax - 8) < tol) ||                                   // lane lines
            (ax < 8 && Math.abs(d - 19) < tol) ||                                   // free-throw line
            (d >= 19 && Math.abs(Math.hypot(X, d - 19) - 6) < tol) ||               // FT circle, top half
            (d < 19 && Math.abs(Math.hypot(X, d - 19) - 6) < tol &&
              Math.floor(Math.atan2(d - 19, X) * 6) % 2 === 0) ||                   // ...dashed bottom half
            (d < 14 && Math.abs(ax - 22) < tol) ||                                  // corner threes
            (d >= 14 && Math.abs(Math.hypot(X, d - BASKET_D) - 23.75) < tol) ||     // the arc
            Math.abs(d - 47) < tol ||                                               // half court
            (d < 47 && Math.abs(Math.hypot(X, d - 47) - 6) < tol);                  // center circle
          if (onLine) c = LINE;
          // a soft gloss band across the middle of the floor
          const gloss = Math.max(0, 1 - Math.abs(y - 120) / 70) * 0.08;
          c = mix(c, [255, 255, 255], gloss);
        }
        // darken toward the top and edges
        const vig = Math.min(1, (y / H) * 1.6) * 0.25 + 0.75;
        const side = 1 - Math.pow(Math.abs(x - CX) / CX, 3) * 0.25;
        const k = vig * side;
        const i = (y * W + x) * 4;
        img.data[i] = c[0] * k; img.data[i + 1] = c[1] * k; img.data[i + 2] = c[2] * k; img.data[i + 3] = 255;
      }
    }
    const off = document.createElement("canvas");
    off.width = W; off.height = H;
    off.getContext("2d").putImageData(img, 0, 0);
    return off;
  }

  // ---------------------------------------------------------------------------
  // Players
  // ---------------------------------------------------------------------------

  // 3x5 digits for jersey numbers
  const DIGITS = ["111101101101111", "010110010010111", "111001111100111", "111001111001111", "101101111001001",
                  "111100111001111", "111100111101111", "111001001010010", "111101111101111", "111101111001111"];

  function drawNumber(n, cx, top, p, color, maxW) {
    const str = String(n);
    const w = str.length * 3 * p + (str.length - 1) * p;
    if (w > maxW) return;
    ctx.fillStyle = color;
    let x = Math.round(cx - w / 2);
    for (const ch of str) {
      const bits = DIGITS[+ch];
      for (let i = 0; i < 15; i++) {
        if (bits[i] === "1") ctx.fillRect(x + (i % 3) * p, top + Math.floor(i / 3) * p, p, p);
      }
      x += 4 * p;
    }
  }

  // One player, standing at screen (x, y) with s px per foot. facing: "front" | "back".
  // pose: "ready" (opponents), "guard" (you, arms out), "shoot" (arms up).
  function drawPlayer(pl, x, y, s) {
    const { colors, facing, pose, skin, hair, shoe, number } = pl;
    const box = (fx, fy, w, h, color) => {
      const l = Math.round(x + fx * s), r = Math.round(x + (fx + w) * s);
      const t = Math.round(y - (fy + h) * s), b = Math.round(y - fy * s);
      ctx.fillStyle = color;
      ctx.fillRect(l, t, Math.max(1, r - l), Math.max(1, b - t));
    };
    const trim = colors.secondary;
    const wide = pose === "guard" ? 0.3 : 0;

    // shadow
    ctx.fillStyle = "rgba(0,0,0,0.35)";
    ctx.fillRect(Math.round(x - (0.95 + wide) * s), Math.round(y - 0.12 * s), Math.round((1.9 + 2 * wide) * s), Math.max(1, Math.round(0.28 * s)));
    // shoes, with a stripe in the team's second color
    box(-0.66 - wide, 0, 0.52, 0.3, shoe);
    box(0.14 + wide, 0, 0.52, 0.3, shoe);
    box(-0.66 - wide, 0.1, 0.52, 0.08, trim);
    box(0.14 + wide, 0.1, 0.52, 0.08, trim);
    // socks and legs
    box(-0.52 - wide, 0.3, 0.3, 0.42, "#f4f4f4");
    box(0.22 + wide, 0.3, 0.3, 0.42, "#f4f4f4");
    box(-0.52 - wide * 0.6, 0.72, 0.3, 1.4, skin);
    box(0.22 + wide * 0.6, 0.72, 0.3, 1.4, skin);
    // shorts with side trim and waistband
    box(-0.72, 2.05, 1.44, 1.15, colors.primary);
    box(-0.72, 2.05, 0.12, 1.15, trim);
    box(0.6, 2.05, 0.12, 1.15, trim);
    box(-0.72, 3.1, 1.44, 0.1, trim);
    // arms
    if (pose === "guard") {
      box(-1.6, 4.25, 0.95, 0.26, skin);   // arms out to the sides
      box(0.65, 4.25, 0.95, 0.26, skin);
      box(-1.68, 4.25, 0.28, 0.75, skin);  // hands up
      box(1.4, 4.25, 0.28, 0.75, skin);
    } else if (pose === "shoot") {
      box(-0.62, 4.9, 0.26, 1.6, skin);
      box(0.36, 4.9, 0.26, 1.6, skin);
    } else {
      box(-0.98, 3.0, 0.28, 2.0, skin);
      box(0.7, 3.0, 0.28, 2.0, skin);
    }
    // jersey: body, trim at the arm holes and neck
    box(-0.7, 3.2, 1.4, 1.95, colors.primary);
    box(-0.7, 4.55, 0.14, 0.6, trim);
    box(0.56, 4.55, 0.14, 0.6, trim);
    if (facing === "front") box(-0.2, 4.85, 0.4, 0.3, skin);   // V-neck
    const jw = Math.round(1.1 * s);
    const p = s >= 9 ? 2 : 1;
    const numTop = Math.round(y - (facing === "back" ? 4.85 : 4.55) * s);
    if (s >= 3.4) drawNumber(number, x, numTop, p, pl.numberColor, jw);
    // head
    box(-0.15, 5.1, 0.3, 0.22, skin);
    box(-0.34, 5.3, 0.68, 0.8, skin);
    if (facing === "back") {
      box(-0.36, 5.45, 0.72, 0.7, hair);
    } else {
      box(-0.36, 5.92, 0.72, 0.24, hair);
      if (s >= 5) {
        box(-0.2, 5.62, 0.12, 0.1, "#1a1a1a");
        box(0.08, 5.62, 0.12, 0.1, "#1a1a1a");
      }
    }
  }

  function drawBall(x, y, s) {
    const r = Math.max(2, Math.round(0.45 * s));
    ctx.fillStyle = "#e0702a";
    ctx.beginPath();
    ctx.arc(Math.round(x), Math.round(y), r, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#3a1a08";
    ctx.fillRect(Math.round(x - r), Math.round(y), r * 2, 1);
    ctx.fillRect(Math.round(x), Math.round(y - r), 1, r * 2);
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

  function frame({ ball = null, marks = {}, ring = null } = {}) {
    ctx.drawImage(floor, 0, 0);
    const placed = players.map((pl) => ({ pl, ...project(pl.X, pl.d) })).sort((a, b) => a.y - b.y);
    for (const { pl, x, y, s } of placed) {
      if (ring && ring.index === pl.index) {
        ctx.strokeStyle = ring.color;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(Math.round(x), Math.round(y), 1.3 * s, 0.5 * s, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
      drawPlayer(pl, x, y, s);
      const mark = marks[pl.index];
      if (mark) {
        ctx.fillStyle = mark;
        const t = Math.round(y - 7.2 * s);
        ctx.fillRect(Math.round(x - 1), t, 3, 3);
      }
      if (ball && ball.holder === pl) drawBall(x + 0.95 * s, y - 3.4 * s, s);
    }
    if (ball && ball.at) drawBall(ball.at.x, ball.at.y, ball.at.s);
  }

  // Each opponent's clickable area, in % of the canvas, for the page's buttons.
  function hitBoxes() {
    return players.filter((pl) => !pl.you).map((pl) => {
      const { x, y, s } = project(pl.X, pl.d);
      const w = Math.max(2.2 * s, 22), h = Math.max(7 * s, 40);
      return {
        left: ((x - w / 2) / W) * 100, top: ((y - h + 0.3 * s) / H) * 100,
        width: (w / W) * 100, height: (h / H) * 100,
      };
    });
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
      let ball = { holder: handler };

      if (outcome.kind === "steal" && t > 600) {
        // the ball comes to you
        const k = ease((t - 600) / 450);
        const a = project(handler.X, handler.d, 3.4), b = project(you.X, you.d, 4.4);
        ball = { at: { x: lerp(a.x + 0.95 * a.s, b.x, k), y: lerp(a.y, b.y, k), s: lerp(a.s, b.s, k) } };
      } else if (outcome.kind === "three" && t > 550) {
        // a jumper toward the basket, behind the camera: the ball grows and drops out of view
        handler.pose = "shoot";
        const k = ease((t - 550) / 1000);
        const a = project(handler.X, handler.d, 7);
        ball = { at: { x: lerp(a.x, CX, k), y: lerp(a.y, H + 30, k) - Math.sin(k * Math.PI) * 40, s: lerp(a.s, 14, k) } };
      } else if (outcome.kind === "and_one" && t > 500) {
        // a drive into the paint
        const k = ease((t - 500) / 900);
        handler.X = lerp(handlerStart.X, 1.5, k);
        handler.d = lerp(handlerStart.d, 13.5, k);
      }

      frame({ ball, marks, ring });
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
    mount(el, game) {
      cancelAnimationFrame(anim);
      canvas = el;
      canvas.width = W;
      canvas.height = H;
      ctx = canvas.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      const home = game.user_is_home ? game.user.colors : game.opponent.colors;
      teams = { user: game.user.colors, opp: game.opponent.colors, home };
      floor = buildFloor(home);
      players = makePlayers(game);
      frame();
      return hitBoxes();
    },
    reveal,
    stop() { cancelAnimationFrame(anim); },
  };
})();
