// The pixel-art arena behind the page: rafters, a crowd in the home team's
// colors, and the court. Drawn at low resolution and scaled up, so every
// "art pixel" is a crisp PX x PX block.
//
// Depth comes from perspective (back rows of fans are smaller and darker, floor
// planks get thinner toward the far sideline) and a vignette around the edges.
//
// The screen, top to bottom (in art pixels; H is the canvas height):
//   0 .. standsTop (12% of H)      dark rafters, trusses, a row of lights, LED ribbon
//   standsTop .. courtTop (64%)    the stands: rows of fans, small in back, big in front
//   courtTop - 9 .. courtTop       courtside LED boards in home colors
//   courtTop .. floorTop           painted apron and the far sideline
//   floorTop .. H                  hardwood, center circle and the half-court line
//
// Public API, used by app.js and steal.js:
//   Arena.setTeams(homeColors, awayColors)   who's in the stands
//   Arena.cheer("home" | "away", strength)   that side's fans jump (strength 0..1)
//   Arena.celebrate()                        green light show for a home bucket
//   Arena.setTension(0..1)                   restless crowd late in the game
//   Arena.floorRow()                         where the hardwood starts (steal.js meets it)
//
// Everything animates at a low FPS on purpose, for the retro look.

const Arena = (() => {
  const PX = 4;
  const FPS = 12;
  const ROW_HEIGHT = 10;      // art pixels per row of seats, at scale 1
  const SEAT_SPACING = 8;
  const MARGIN = 12;          // extra art pixels drawn past each edge, so nothing is cut short
  const canvas = document.getElementById("arena");
  const ctx = canvas.getContext("2d");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const SKIN = ["#ffdbac", "#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#5c3a1e"];
  const HAIR = ["#1b1b1b", "#2e1c10", "#5a3a1e", "#b8893f", "#8a8a8a", "#1b1b1b"];
  // Light maple with only slight board-to-board variation, like a modern NBA floor.
  const WOOD = ["#dba86e", "#d7a369", "#deac73", "#d4a065", "#d9a56b"];

  // State. W and H are the canvas size in art pixels, not screen pixels.
  let W = 0, H = 0;
  let home = { primary: "#555b66", secondary: "#9aa3b2" };
  let away = { primary: "#3a3f48", secondary: "#c9ced6" };
  let rows = [];      // rows of seats, back to front: { y, h, scale }
  let fans = [];
  let planks = [];
  let floorRows = [];
  let excitement = { home: 0, away: 0 };   // set by cheer(), fades a little every frame
  let tension = 0;                         // 0 calm, 0.5 last minute, 1 last 30 seconds
  let frame = 0;                           // animation frame counter, drives every wiggle
  let glow = 0;       // frames left of the green home-score light show

  const GREEN = "#2bff7a";
  const GREEN_DIM = "#0f7a3a";
  const GLOW_FRAMES = 3 * FPS;
  // While the light show runs, the accent lights blink between bright and dim green.
  const celebrating = () => glow > 0;
  const blinkOn = () => reduceMotion || Math.floor(frame / 4) % 2 === 0;

  const standsTop = () => Math.round(H * 0.12);
  const courtTop = () => Math.round(H * 0.64);

  function pick(list) { return list[Math.floor(Math.random() * list.length)]; }

  // A fan's shirt: mostly home colors, some neutral, a few away fans.
  function shirt() {
    const r = Math.random();
    if (r < 0.55) return { color: home.primary, side: "home" };
    if (r < 0.80) return { color: home.secondary, side: "home" };
    if (r < 0.88) return { color: pick(["#f4f4f4", "#1d1d1d", "#6b7280"]), side: "home" };
    return { color: away.primary, side: "away" };
  }

  // ---------------------------------------------------------------------------
  // Layout (built once per size or team change)
  // ---------------------------------------------------------------------------

  // Rows grow from small (back, far away) to big (front, close).
  function buildCrowd() {
    rows = [];
    fans = [];
    const top = standsTop() + 2;
    const bottom = courtTop() - 10;
    for (let y = top, i = 0; ; i++) {
      const t = (y - top) / Math.max(1, bottom - top);
      const scale = 0.55 + t * 0.9;
      const h = Math.max(5, Math.round(ROW_HEIGHT * scale));
      if (y + h > bottom) break;
      rows.push({ y, h, scale, t });
      const spacing = Math.max(5, Math.round(SEAT_SPACING * scale));
      const offset = i % 2 ? Math.floor(spacing / 2) : 0;
      for (let x = -MARGIN - 6 + offset; x < W + MARGIN + 6; x += spacing) {
        if (Math.random() < 0.12) continue;   // an empty seat here and there
        const s = shirt();
        fans.push({
          x: x + Math.floor(Math.random() * 2),
          y,
          scale,
          depth: t,
          skin: pick(SKIN),
          hair: pick(HAIR),
          shirt: s.color,
          side: s.side,
          phase: Math.random() * Math.PI * 2,
          energy: 0.5 + Math.random() * 0.5,
          hat: Math.random() < 0.12 ? (Math.random() < 0.5 ? home.primary : home.secondary) : null,
        });
      }
      y += h;
    }
  }

  // Floor planks: thin and short near the far sideline, wide and long up close.
  // Detail (seams, joints, grain) only appears where rows are tall enough to read.
  const APRON = 6;            // art pixels of painted apron along the far sideline
  function floorTop() { return courtTop() + APRON + 1; }

  function buildFloor() {
    planks = [];
    floorRows = [];
    const top = floorTop();
    for (let y = top; y < H; ) {
      const t = (y - top) / Math.max(1, H - top);
      const h = Math.max(3, Math.round(3 + t * 5));
      floorRows.push({ y, h, t });
      let x = -MARGIN - Math.floor(Math.random() * 80);
      while (x < W + MARGIN) {
        const w = Math.round((60 + Math.random() * 60) * (0.6 + t * 0.8));
        const grain = [];
        if (h >= 5) {
          for (let i = 0; i < Math.floor(w / 24); i++) {
            grain.push({
              x: 3 + Math.floor(Math.random() * Math.max(1, w - 10)),
              y: 1 + Math.floor(Math.random() * (h - 2)),
              w: 3 + Math.floor(Math.random() * 6),
            });
          }
        }
        planks.push({ x, y, w, h, t, color: pick(WOOD), grain });
        x += w;
      }
      y += h;
    }
  }

  // Phones show and hide the address bar while you scroll, which changes the
  // window's height. Size the canvas to the tallest the window gets and only
  // redraw the scene when the width changes or the window grows past that, so
  // scrolling doesn't stretch or reshuffle the arena.
  function viewportHeight() {
    const probe = document.createElement("div");
    probe.style.cssText = "position:fixed;top:0;height:100lvh;width:0;visibility:hidden";
    document.body.appendChild(probe);
    const large = probe.offsetHeight;
    probe.remove();
    return Math.max(innerHeight, large || 0);
  }

  let sizedFor = { w: 0, h: 0 };
  function resize() {
    const w = innerWidth, h = viewportHeight();
    if (w === sizedFor.w && h <= sizedFor.h) return;
    sizedFor = { w, h };
    W = Math.ceil(w / PX);
    H = Math.ceil(h / PX);
    canvas.width = W;
    canvas.height = H;
    canvas.style.width = `${W * PX}px`;
    canvas.style.height = `${H * PX}px`;
    ctx.imageSmoothingEnabled = false;
    buildCrowd();
    buildFloor();
    draw();
  }

  // Drawing helpers: a filled block snapped to whole art pixels, and a color
  // darkened by `amount` (0.1 = 10% darker).
  function rect(x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.max(1, Math.round(w)), Math.max(1, Math.round(h)));
  }

  function shade(hex, amount) {
    const n = parseInt(hex.slice(1), 16);
    const f = (c) => Math.max(0, Math.round(c * (1 - amount)));
    return `rgb(${f(n >> 16)}, ${f((n >> 8) & 255)}, ${f(n & 255)})`;
  }

  // ---------------------------------------------------------------------------
  // Scene
  // ---------------------------------------------------------------------------

  function drawRafters() {
    const top = standsTop();
    rect(-MARGIN, 0, W + MARGIN * 2, top, "#07090d");
    // steel trusses
    for (let x = -24; x < W + MARGIN; x += 24) {
      for (let i = 0; i < 12; i++) {
        rect(x + i, 4 + i * 0.5, 1, 1, "#1a2130");
        rect(x + 23 - i, 4 + i * 0.5, 1, 1, "#1a2130");
      }
    }
    rect(-MARGIN, 3, W + MARGIN * 2, 1, "#1f2838");
    rect(-MARGIN, 10, W + MARGIN * 2, 1, "#1f2838");
    // a row of arena lights
    for (let x = -12; x < W + MARGIN; x += 18) {
      const on = (Math.floor(frame / 6) + x) % 37 !== 0;
      const color = celebrating()
        ? ((Math.floor(frame / 3) + Math.floor(x / 18)) % 2 ? GREEN : GREEN_DIM)
        : on ? "#fff4c2" : "#6b6447";
      rect(x, top - 11, 3, 2, color);
      rect(x - 1, top - 9, 5, 1, "#2a3242");
    }
    drawFascia(top - 6);
  }

  // The LED ribbon that rings the upper level, with lights chasing in home colors.
  function drawFascia(y) {
    rect(-MARGIN, y, W + MARGIN * 2, 6, "#05070a");
    const colors = celebrating() ? [GREEN, GREEN_DIM, "#b6ffd2"] : [home.primary, home.secondary, "#ffb000"];
    const speed = celebrating() ? 5 : 2;
    for (let x = -MARGIN; x < W + MARGIN; x += 2) {
      const band = Math.floor((x + MARGIN + frame * speed) / 18) % colors.length;
      rect(x, y + 1, 1, 4, colors[band]);
    }
    rect(-MARGIN, y + 5, W + MARGIN * 2, 1, "#2a3242");
  }

  function drawStands() {
    const top = standsTop();
    rect(-MARGIN, top, W + MARGIN * 2, courtTop() - top + 2, "#141922");
    // seat rows: the step at the bottom of each row grows with the row
    for (const r of rows) {
      const step = Math.max(2, Math.round(3 * r.scale));
      rect(-MARGIN, r.y + r.h - step, W + MARGIN * 2, step, "#232a36");
      rect(-MARGIN, r.y + r.h - step, W + MARGIN * 2, 1, "#2e3746");
    }
  }

  // One fan. How much they move depends on their side's excitement (a cheer:
  // bounce with arms up), else on the game's tension (fidgeting), else an
  // occasional idle bob. Each fan's random phase keeps them out of sync.
  function drawFan(f) {
    const s = f.scale;
    const ex = excitement[f.side] * f.energy;
    const restless = tension * f.energy;
    let dy = 0;
    let armsUp = false;
    if (ex > 0.08) {
      dy = -Math.round(Math.abs(Math.sin(frame * 0.9 + f.phase)) * 3 * s * Math.min(1, ex * 1.4));
      armsUp = ex > 0.25 || Math.sin(frame * 0.5 + f.phase) > 0.3;
    } else if (restless > 0.3) {
      dy = Math.sin(frame * 0.35 + f.phase) > 0.85 ? -1 : 0;
      armsUp = Math.sin(frame * 0.13 + f.phase * 3) > 0.93;
    } else {
      dy = Math.sin(frame * 0.08 + f.phase) > 0.97 ? -1 : 0;
    }

    const head = Math.max(2, Math.round(4 * s));
    const bodyW = Math.max(3, Math.round(6 * s));
    const bodyH = Math.max(3, Math.round(5 * s));
    const arm = Math.max(1, Math.round(s));
    const x = f.x;
    const y = f.y + dy;
    const hx = x + Math.floor((bodyW - head) / 2);

    // body
    rect(x, y + head, bodyW, bodyH, f.shirt);
    rect(x, y + head, bodyW, 1, shade(f.shirt, 0.18));
    // head + hair (or a team cap)
    rect(hx, y, head, head, f.skin);
    if (f.hat) {
      rect(hx, y - 1, head, 2, f.hat);
      rect(hx + head - 1, y, 2, 1, f.hat);
    } else {
      rect(hx, y, head, Math.max(1, Math.round(s)), f.hair);
    }
    // arms in the air
    if (armsUp) {
      const armH = Math.round(5 * s);
      rect(x - arm, y, arm, armH, f.shirt);
      rect(x + bodyW, y, arm, armH, f.shirt);
      rect(x - arm, y - 1, arm, 1, f.skin);
      rect(x + bodyW, y - 1, arm, 1, f.skin);
    }
  }

  function drawCrowd() {
    for (const f of fans) drawFan(f);
    // farther rows fade into the dark, like haze across a big arena
    for (const r of rows) {
      ctx.fillStyle = `rgba(7, 9, 13, ${0.62 * (1 - r.t)})`;
      ctx.fillRect(-MARGIN, r.y - 2, W + MARGIN * 2, r.h);
    }
  }

  function drawCourt() {
    const top = courtTop();
    const floor = floorTop();

    // courtside LED boards: one continuous strip in home colors
    rect(-MARGIN, top - 9, W + MARGIN * 2, 9, "#06080b");
    const party = celebrating();
    rect(-MARGIN, top - 8, W + MARGIN * 2, 7, party ? (blinkOn() ? "#0b5a2a" : "#06331a") : shade(home.primary, 0.25));
    for (let x = -MARGIN; x < W + MARGIN; x += 64) {
      rect(x + 20, top - 6, 24, 3, party ? (blinkOn() ? GREEN : GREEN_DIM) : home.secondary);   // a simple wordmark
      rect(x + 63, top - 8, 1, 7, "#06080b");         // panel seam
    }
    rect(-MARGIN, top - 8, W + MARGIN * 2, 1, "rgba(255, 255, 255, 0.18)");

    // hardwood
    for (const p of planks) {
      rect(p.x, p.y, p.w, p.h, p.color);
      if (p.h >= 4) {
        rect(p.x, p.y + p.h - 1, p.w, 1, shade(p.color, 0.08));    // a faint seam between rows
        rect(p.x + p.w - 1, p.y, 1, p.h - 1, shade(p.color, 0.1)); // and at each board's end
      }
      for (const g of p.grain) rect(p.x + g.x, p.y + g.y, g.w, 1, shade(p.color, 0.05));
    }

    // depth: the far floor is a little darker, then a glossy band of light
    for (const r of floorRows) {
      ctx.fillStyle = `rgba(40, 20, 6, ${0.3 * (1 - r.t) ** 2})`;
      ctx.fillRect(-MARGIN, r.y, W + MARGIN * 2, r.h);
    }
    const gloss = ctx.createLinearGradient(0, floor, 0, H);
    gloss.addColorStop(0, "rgba(255, 245, 225, 0)");
    gloss.addColorStop(0.45, "rgba(255, 245, 225, 0.10)");
    gloss.addColorStop(1, "rgba(255, 245, 225, 0)");
    ctx.fillStyle = gloss;
    ctx.fillRect(-MARGIN, floor, W + MARGIN * 2, H - floor);
    // soft reflections of the arena lights in the finish
    for (let x = W * 0.12; x < W; x += W * 0.19) {
      const g = ctx.createLinearGradient(0, floor, 0, floor + (H - floor) * 0.6);
      g.addColorStop(0, "rgba(255, 248, 230, 0.07)");
      g.addColorStop(1, "rgba(255, 248, 230, 0)");
      ctx.fillStyle = g;
      ctx.fillRect(Math.round(x) - 4, floor, 9, Math.round((H - floor) * 0.6));
      ctx.fillRect(Math.round(x) - 1, floor, 3, Math.round((H - floor) * 0.45));
    }

    // apron along the far sideline, then a clean white sideline
    rect(-MARGIN, top, W + MARGIN * 2, APRON, home.primary);
    rect(-MARGIN, top + APRON - 1, W + MARGIN * 2, 1, shade(home.primary, 0.3));
    rect(-MARGIN, top + APRON, W + MARGIN * 2, 1, "#f7f3ea");

    // center circle: painted in home colors with a white outline, squashed by perspective
    const cx = Math.round(W / 2);
    const cy = H + 4;
    const rx = Math.min(52, Math.round(W * 0.2));
    const ry = Math.round(rx * 0.48);
    for (let y = Math.max(floor, cy - ry); y < H; y++) {
      const half = Math.round(rx * Math.sqrt(Math.max(0, 1 - ((y - cy) / ry) ** 2)));
      if (!half) continue;
      rect(cx - half, y, half * 2, 1, "#f7f3ea");                     // outline
      if (half > 2) rect(cx - half + 2, y, half * 2 - 4, 1, home.primary);
    }
    // half-court line, crisp and white
    rect(cx - 1, floor, 2, H - floor, "#f7f3ea");
  }

  // Darken the edges, so the eye settles on the middle of the arena.
  function drawVignette() {
    const g = ctx.createRadialGradient(W / 2, H * 0.55, Math.min(W, H) * 0.35, W / 2, H * 0.55, Math.max(W, H) * 0.8);
    g.addColorStop(0, "rgba(0, 0, 0, 0)");
    g.addColorStop(1, "rgba(0, 0, 0, 0.55)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  }

  // One full frame, painted back to front.
  function draw() {
    if (!W) return;
    drawRafters();
    drawStands();
    drawCrowd();
    drawCourt();
    drawVignette();
  }

  // ---------------------------------------------------------------------------
  // Loop
  // ---------------------------------------------------------------------------

  // Runs every animation frame but only redraws FPS times a second. Excitement
  // decays 5% per frame, so a cheer dies down over a couple of seconds.
  let last = 0;
  function loop(t) {
    requestAnimationFrame(loop);
    if (t - last < 1000 / FPS) return;
    last = t;
    frame++;
    excitement.home *= 0.95;
    excitement.away *= 0.95;
    if (glow > 0) glow--;
    draw();
  }

  addEventListener("resize", resize);
  resize();
  if (!reduceMotion) requestAnimationFrame(loop);

  return {
    // The first art-pixel row of hardwood (under the far apron and sideline), for
    // scenes that swap in their own floor and want to meet the stands seamlessly.
    floorRow: () => floorTop(),
    setTeams(homeColors, awayColors) {
      home = homeColors;
      away = awayColors;
      glow = 0;                  // a new game starts without the light show
      buildCrowd();
      draw();
    },
    cheer(side, strength = 1) {
      excitement[side] = Math.min(1, excitement[side] + strength);
      if (reduceMotion) draw();
    },
    // Home bucket: the accent lights go green for a few seconds.
    celebrate() {
      glow = GLOW_FRAMES;
      if (reduceMotion) {
        draw();
        setTimeout(() => { glow = 0; draw(); }, 3000);
      }
    },
    setTension(value) {
      tension = value;
    },
  };
})();
