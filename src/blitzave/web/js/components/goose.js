// BlitZave — the goose itself: a small drawing with a long neck, and what moves
// it. Vibecoded (AGENTS.md "Two zones"). goose-bar.js is what you ask it with.
//
// It moves when you do, and only then. It looks up as the pointer comes near,
// ruffles its feathers when you reach it and takes hold of the pointer, runs the
// bar open, and reads along while you type. Left alone it's a still picture, and
// nothing in this file runs. It never speaks first.
//
// It doesn't know what an answer says, so it can't have a face for one: every
// answer gets the same nod (web/DESIGN.md, "Goose").

import { calm } from "../ui.js";

// Everything is drawn on a square of 120, with its nest, 56 across, in the middle.
const NEST = { x: 60, y: 60, r: 28 };
const NECK = { x: 63, y: 80 }; // where it starts
const REST = { x: 58, y: 53, yaw: -48, pitch: 0, roll: 0, beak: 0 };
const HEAD = 12.5; // the head's radius
const TIP = 23; // from the middle of the head to the tip of the beak
const NEAR = 170; // it looks up when the pointer is this close
const REACH = 66; // it lets go of the pointer when it's this far

const TUFT = "M-3.6 2C-5.6-1.5-5-4.5-3-6.2c.2 1.7.9 2.7 1.8 3.3C-1-5.2.2-7 2.2-7.6 1.8-5.5 2.1-4 2.9-3.1 3.9-1.6 4 .4 3.4 2z";
const FEATHER = "M0-6.5C3.2-3.6 3.6.8.5 5L0 7l-.6-2C-3.6.8-3.2-3.6 0-6.5z";
const BOW = "M0 0C-3-4.5-7.5-5-8-3.2S-8 2.8-7.5 3.8-3 3.5 0 0C3-4.5 7.5-5 8-3.2S8 2.8 7.5 3.8 3 3.5 0 0z";
// Three passes make one outline around all of it: a line, its shade, the white.
// Each has a name, how much bigger it is drawn, and how far it's moved.
const PASSES = [["line", 1.4, 0], ["shade", 0, 0], ["white", -0.9, -0.7]];

const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
const sin = (degrees) => Math.sin((degrees * Math.PI) / 180);
const cos = (degrees) => Math.cos((degrees * Math.PI) / 180);
const n = (value) => value.toFixed(2);

/** Two circles and the skin around them: half a beak, from any side. */
function beakPath(from, r1, to, r2) {
  const far = Math.hypot(to.x - from.x, to.y - from.y);
  if (far <= r1 - r2 + 0.01) return `M${n(from.x - r1)} ${n(from.y)}a${r1} ${r1} 0 1 1 ${2 * r1} 0a${r1} ${r1} 0 1 1 ${-2 * r1} 0z`;
  const along = Math.atan2(to.y - from.y, to.x - from.x);
  const open = Math.acos((r1 - r2) / far);
  const on = (c, r, angle) => `${n(c.x + r * Math.cos(angle))} ${n(c.y + r * Math.sin(angle))}`;
  return `M${on(from, r1, along + open)}A${r1} ${r1} 0 1 1 ${on(from, r1, along - open)}L${on(to, r2, along - open)}A${r2} ${r2} 0 0 1 ${on(to, r2, along + open)}z`;
}

/** The neck: a curve from the body to the head that straightens as it's pulled. */
function neckCurve(head) {
  const long = Math.hypot(head.x - NECK.x, head.y - NECK.y);
  const pull = clamp((long - 34) / 46, 0, 1);
  const p = [
    NECK,
    { x: NECK.x + 3 * (1 - pull), y: NECK.y - long * 0.42 },
    { x: head.x + (1 - pull) * 2 + pull * (NECK.x - head.x) * 0.42, y: head.y + long * 0.42 },
    head,
  ];
  const at = (t) => {
    const [a, b, c, d] = [(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3];
    return { x: a * p[0].x + b * p[1].x + c * p[2].x + d * p[3].x, y: a * p[0].y + b * p[1].y + c * p[2].y + d * p[3].y };
  };
  const path = `M${p[0].x} ${p[0].y}C${n(p[1].x)} ${n(p[1].y)} ${n(p[2].x)} ${n(p[2].y)} ${n(p[3].x)} ${n(p[3].y)}`;
  return { at, path, thick: 12 * clamp(Math.sqrt(34 / long), 0.62, 1.08) };
}

/** Its feathers: flat along the neck when it's calm, on end when it's ruffled. */
function ruffPath(neck, ruffle) {
  if (ruffle < 0.02) return "";
  let path = "";
  for (let t = 0.02; t < 0.72; t += 0.17) {
    const a = neck.at(t);
    const b = neck.at(t + 0.17);
    const long = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const [ux, uy] = [(b.x - a.x) / long, (b.y - a.y) / long];
    for (const side of [-1, 1]) {
      const edge = (c, out) => `${n(c.x - uy * side * out)} ${n(c.y + ux * side * out)}`;
      const tip = { x: b.x + ux * 2, y: b.y + uy * 2 };
      path += `M${edge(a, neck.thick * 0.3)}L${edge(tip, neck.thick / 2 + ruffle * 5.5)}L${edge(b, neck.thick * 0.3)}z`;
    }
  }
  return path;
}

function drawing() {
  const body = PASSES.map(
    ([name, , shift]) => `
      <g class="bird-${name}" transform="translate(${shift} ${shift})">
        <ellipse data-body cx="63" cy="93" clip-path="url(#bird-nest)"></ellipse><path data-ruff></path><path data-neck></path><path data-tuft d="${TUFT}"></path><circle data-head></circle>
      </g>`,
  ).join("");
  const eye = `<g data-eye><ellipse rx="2.1" ry="2.5"></ellipse><circle cx=".7" cy="-.9" r=".75"></circle></g>`;
  return `
    <div class="bird-nest"><svg viewBox="0 0 120 120">
      <clipPath id="bird-nest"><circle cx="${NEST.x}" cy="${NEST.y}" r="${NEST.r}"></circle></clipPath>
      ${body}
      <g data-bow class="bird-bow"><path d="${BOW}"></path><circle r="2.2"></circle></g>
      <g data-face>${eye}${eye}<path data-under class="bird-under"></path><path data-beak class="bird-beak"></path></g>
    </svg></div>
    <svg class="bird-air" viewBox="0 0 120 120"></svg>`;
}

/** Draws the goose in `bird`. `awake` says whether it may notice the pointer. */
export function hatch(bird, awake) {
  bird.innerHTML = drawing();
  const [nest, air] = bird.children; // the goose goes off with its nest; its feathers stay in the air
  const parts = {};
  for (const name of ["body", "ruff", "neck", "tuft", "head", "bow", "face", "eye", "under", "beak"]) parts[name] = [...nest.querySelectorAll(`[data-${name}]`)];

  // Where it is, how fast it's going, and where it wants to be.
  const now = { ...REST };
  const speed = Object.fromEntries(Object.keys(REST).map((key) => [key, 0]));
  let goal = { ...REST };

  let mood = "rest"; // "look" at the pointer, "hold" it, or "read" with the bar open
  let pointer = { x: 0, y: 0, far: Infinity };
  let along = 0; // how far along the line it reads, 0 to 1
  let up = false; // or up at the answer
  let thinking = false;
  let way = -1; // which way it runs
  let clock = 0;
  let frame = 0;
  const began = {}; // when each short act started

  /** How much of an act is left: 1 as it starts, 0 once it's over. */
  const left = (act, ms) => (act in began ? clamp(1 - (clock - began[act]) / ms, 0, 1) : 0);
  const begin = (...acts) => calm() || acts.forEach((act) => (began[act] = performance.now()));

  /** Where a spot on the head is seen: degrees to its side, degrees up, and how far out. */
  function spot(head, side, above, far) {
    const x = sin(side) * cos(above);
    const z = cos(side) * cos(above);
    const y = sin(above) * cos(head.pitch) + z * sin(head.pitch);
    const depth = z * cos(head.pitch) - sin(above) * sin(head.pitch);
    return { x: (x * cos(head.yaw) + depth * sin(head.yaw)) * far, y: -y * far, z: depth * cos(head.yaw) - x * sin(head.yaw) };
  }

  /** Sets the goal for this moment. Returns how stiff the spring to it is, and how damped. */
  function aim() {
    let spring = left("loose", 900) ? [190, 8] : [210, 21]; // it wobbles after letting go
    goal = { ...REST };
    if (mood === "look" && pointer.far <= NEST.r && !left("ruffle", 460)) mood = "hold";

    if (left("run", 380)) {
      goal = { ...REST, x: REST.x + way * 15, y: REST.y + 3, yaw: way * 80, beak: 0.5 };
    } else if (thinking && mood === "read") {
      goal = { ...REST, y: REST.y - 4, yaw: 8 + 44 * Math.sin(clock / 420), pitch: 26, roll: 7 * Math.sin(clock / 420) };
    } else if (mood === "read") {
      goal = { ...REST, y: REST.y - 1, yaw: up ? 26 : 34 + 40 * along, pitch: up ? 30 : -4 };
    } else if (left("ruffle", 460)) {
      goal = { ...REST, y: REST.y - 12, yaw: 0, pitch: -6 };
    } else if (mood === "look") {
      const dx = pointer.x - now.x;
      const dy = pointer.y - now.y;
      goal.x += clamp(dx * 0.06, -5, 5);
      goal.y -= 11 * clamp((NEAR - pointer.far) / 90, 0, 1); // the closer you are, the taller it is
      goal.yaw = clamp((Math.atan2(dx, 34) * 180) / Math.PI, -80, 80);
      goal.pitch = clamp((Math.atan2(-dy, 48) * 180) / Math.PI, -46, 42);
    } else if (mood === "hold") {
      // The beak stays on the pointer, and the head goes wherever that takes it.
      const dx = pointer.x - REST.x;
      const dy = pointer.y - (REST.y - 12);
      const lean = Math.min(1, Math.hypot(dx, dy) / 16) / (Math.hypot(dx, dy) || 1);
      goal.yaw = 74 * dx * lean;
      goal.pitch = clamp(-58 * dy * lean, -58, 44);
      const tip = spot(now, 0, -7, TIP - 2);
      goal.x = pointer.x - tip.x;
      goal.y = pointer.y - tip.y;
      goal.beak = 0.4;
      spring = [900, 50];
    }
    if (left("loose", 220) || left("honk", 240)) goal.beak = 1;
    return spring;
  }

  function tick(time) {
    // Four small steps a frame: in one big one, a stiff spring on a slow screen runs away.
    const step = clamp((time - clock) / 4000, 0, 0.008);
    clock = Math.max(clock, time);
    const [stiff, damp] = aim();
    let moving = (thinking && mood === "read") || ["run", "ruffle", "nod", "blink", "loose", "honk"].some((act) => left(act, 900));
    for (const key in now) {
      for (let i = 0; i < 4; i++) {
        speed[key] += ((goal[key] - now[key]) * stiff - speed[key] * damp) * step;
        now[key] += speed[key] * step;
      }
      moving ||= Math.abs(goal[key] - now[key]) > 0.02 || Math.abs(speed[key]) > 0.2;
    }
    if (!moving) stand(); // the last hair of the way, so it always comes to rest the same
    draw();
    frame = moving ? requestAnimationFrame(tick) : 0;
  }

  /** Where it wants to be, at once. */
  function stand() {
    Object.assign(now, goal);
    for (const key in speed) speed[key] = 0;
  }

  function wake() {
    if (calm()) {
      // The same goose, already there: it doesn't travel.
      aim();
      stand();
      draw();
    } else if (!frame) {
      clock = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }

  function draw() {
    // The short acts play over whatever it's doing.
    const head = { ...now };
    const shake = left("ruffle", 700);
    const ruffle = shake ? Math.sin(Math.PI * shake ** 0.7) : 0;
    const waddle = left("run", 460);
    const nod = Math.abs(Math.sin(Math.PI * 2 * left("nod", 620)));
    head.yaw = clamp(head.yaw + 66 * ruffle * Math.sin(shake * 28), -85, 85);
    head.roll += 10 * ruffle * Math.sin(shake * 28 + 1.2) + 10 * Math.sin(waddle * 16) * waddle;
    head.y -= 3 * Math.abs(Math.sin(waddle * 16)) * waddle - 3 * nod;
    head.pitch -= 24 * nod;
    const lids = left("blink", 170) ? Math.max(0.08, Math.abs(2 * left("blink", 170) - 1)) : 1;

    const neck = neckCurve(head);
    neck.thick *= 1 + ruffle * 0.16;
    const ruff = ruffPath(neck, ruffle);
    const crown = spot({ ...head, pitch: head.pitch * 0.4 }, 0, 80, HEAD - 1.5); // it leans less than the head, so it always shows
    PASSES.forEach(([, grow], i) => {
      parts.body[i].setAttribute("rx", n(21 + grow + ruffle * 2));
      parts.body[i].setAttribute("ry", n(18 + grow + ruffle * 3));
      parts.ruff[i].setAttribute("d", ruff);
      parts.neck[i].setAttribute("d", neck.path);
      parts.neck[i].setAttribute("stroke-width", n(neck.thick + grow * 2));
      parts.head[i].setAttribute("cx", n(head.x));
      parts.head[i].setAttribute("cy", n(head.y));
      parts.head[i].setAttribute("r", HEAD + grow);
      parts.tuft[i].setAttribute("transform", `translate(${n(head.x + crown.x)} ${n(head.y + crown.y)}) rotate(${n(head.roll + head.yaw * 0.2)}) scale(${n(1 + ruffle * 0.45)})`);
    });
    const collar = neck.at(0.14);
    parts.bow[0].setAttribute("transform", `translate(${n(collar.x)} ${n(collar.y)}) rotate(${n((NECK.x - head.x) * -0.5)})`);

    parts.face[0].setAttribute("transform", `translate(${n(head.x)} ${n(head.y)}) rotate(${n(head.roll)})`);
    [-54, 54].forEach((side, i) => {
      const eye = spot(head, side, 24, HEAD * 0.95);
      parts.eye[i].setAttribute("transform", `translate(${n(eye.x)} ${n(eye.y)}) scale(${n(clamp((eye.z - 0.1) * 2.2, 0, 1))} ${n(lids)})`);
    });
    // Head on, a beak is wide and flat; from the side, long.
    const root = spot(head, 0, -6, 9);
    const wide = `translate(${n(root.x)} ${n(root.y)}) scale(${n(1 + 0.4 * cos(head.yaw) * cos(head.pitch))} .9) translate(${n(-root.x)} ${n(-root.y)})`;
    parts.under[0].setAttribute("transform", wide);
    parts.beak[0].setAttribute("transform", wide);
    parts.under[0].setAttribute("d", beakPath(spot(head, 0, -16, 8.5), 3.8, spot(head, 0, -15 - head.beak * 26, TIP - 2.5), 1.9));
    parts.beak[0].setAttribute("d", beakPath(root, 4.5, spot(head, 0, -7 + head.beak * 7, TIP), 2.2));
  }

  /** Three feathers come loose and drift down. */
  function shed() {
    for (const [i, side] of [-1, 0.35, 1].entries()) {
      const feather = document.createElementNS(air.namespaceURI, "path");
      feather.setAttribute("d", FEATHER);
      air.append(feather);
      const x = 60 + side * (26 + 10 * Math.random());
      const turn = side * (60 + 80 * Math.random());
      feather.animate(
        [
          { transform: "translate(60px, 62px) rotate(0deg) scale(0.4)", opacity: 1, easing: "cubic-bezier(0.1, 0.7, 0.3, 1)" },
          { transform: `translate(${x}px, ${18 + 10 * Math.random()}px) rotate(${turn}deg) scale(1)`, opacity: 1, offset: 0.3, easing: "ease-in-out" },
          { transform: `translate(${x + side * 4 - 8}px, 44px) rotate(${turn - 50}deg) scale(1)`, opacity: 1, offset: 0.65, easing: "ease-in-out" },
          { transform: `translate(${x + side * 10}px, 72px) rotate(${turn + 20}deg) scale(1)`, opacity: 0 },
        ],
        { duration: 1500 + i * 180, fill: "forwards" }, // it stays faded until it's taken away
      ).onfinish = () => feather.remove();
    }
  }

  function leave() {
    pointer = { ...pointer, far: Infinity };
    if (mood !== "look" && mood !== "hold") return;
    mood = "rest";
    wake();
  }

  // Until the pointer is near, this only measures how far off it is. A finger has
  // no pointer to hold.
  document.addEventListener(
    "pointermove",
    (event) => {
      if (event.pointerType === "touch") return;
      if (calm() || !awake()) {
        leave();
        return;
      }
      const box = nest.getBoundingClientRect();
      const px = (NEST.r * 2) / box.width;
      const x = NEST.x + (event.clientX - box.left - box.width / 2) * px;
      const y = NEST.y + (event.clientY - box.top - box.height / 2) * px;
      const was = pointer.far;
      pointer = { x, y, far: Math.hypot(x - NEST.x, y - NEST.y) };
      if (pointer.far >= NEAR && mood === "rest") return;
      if (mood === "hold" && pointer.far > REACH) {
        mood = "look";
        begin("loose", "blink");
      } else if (mood !== "hold") {
        mood = pointer.far < NEAR ? "look" : "rest";
        if (pointer.far <= NEST.r && was > NEST.r) {
          begin("ruffle", "blink");
          shed();
        }
      }
      wake();
    },
    { passive: true },
  );
  document.documentElement.addEventListener("pointerleave", leave);

  draw();
  return {
    /** Runs the bar open (-1), or home again (1). */
    run(to) {
      way = to;
      mood = to < 0 ? "read" : "rest";
      along = 0;
      up = false;
      begin("run");
      wake();
    },
    /** Reads along: `share` is how much of the line is filled, 0 to 1. */
    read(share) {
      along = clamp(share, 0, 1);
      up = false;
      speed.y += 34; // it dips with every key
      wake();
    },
    /** Works on it, until told it's done. */
    think(on) {
      thinking = on;
      wake();
    },
    /** Nods, and looks up at the answer that came. */
    nod() {
      if (mood !== "read") return;
      up = true;
      begin("nod", "blink");
      wake();
    },
    /** Opens its beak wide. There's no sound. */
    honk() {
      begin("honk");
      wake();
    },
  };
}
