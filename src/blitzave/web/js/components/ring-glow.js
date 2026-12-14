// BlitZave — the living glow behind Home's ring. Dots leave the ring and, as
// they drift away, fade, shrink and thin out. Decoration only: it says
// nothing about the money and looks the same every day.
//
// Light on the CPU, since Home is a page left open: one small canvas, about 30
// frames a second, and nothing at all while the tab is hidden or once Home is
// gone. With reduced motion it's a still picture.

const DOTS = 900;
const FRAME_MS = 33;
const RING = 0.245; // where dots start, as a share of the canvas's width
const EDGE = 0.46; // where the last of them is gone

// Every dot is fixed by its number, so a still frame is always the same one.
function dot(i) {
  const random = (n) => {
    const x = Math.sin(i * 127.1 + n * 311.7) * 43758.5453;
    return x - Math.floor(x);
  };
  return {
    angle: random(1) * 2 * Math.PI,
    start: random(2), // how far along its way it already is
    life: 18000 + random(3) * 20000, // ms from the ring to gone
    reach: 0.25 + random(4) ** 2 * 0.75, // most stay close, so it's thickest at the ring
    size: 0.7 + random(5) * 1.1,
    sway: (random(6) - 0.5) * 0.4,
  };
}

/** The ring's two colors (#rrggbb), blended all the way round with no seam. */
function colorAt(angle, from, to) {
  const share = (1 + Math.cos(angle - Math.PI / 4)) / 2;
  const channel = (hex, n) => parseInt(hex.slice(1 + 2 * n, 3 + 2 * n), 16);
  const mixed = [0, 1, 2].map((n) => Math.round(channel(from, n) + (channel(to, n) - channel(from, n)) * share));
  return `rgb(${mixed.join(" ")})`;
}

export function startRingGlow(canvas) {
  const context = canvas.getContext("2d");
  const [from, to] = ["--ring-from", "--ring-to"].map((name) => getComputedStyle(canvas).getPropertyValue(name).trim());
  const dots = Array.from({ length: DOTS }, (_, i) => dot(i)).map((d) => ({ ...d, color: colorAt(d.angle, from, to) }));
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  let side = 0;

  function fit() {
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    side = canvas.clientWidth;
    canvas.width = canvas.height = Math.round(side * scale);
    context.setTransform(scale, 0, 0, scale, 0, 0);
  }

  function draw(now) {
    if (canvas.clientWidth !== side) fit();
    context.clearRect(0, 0, side, side);
    for (const d of dots) {
      const along = (d.start + now / d.life) % 1;
      const away = along * d.reach;
      const radius = side * (RING + (EDGE - RING) * away);
      const angle = d.angle + d.sway * along;
      // Eases in at the ring so none pops into place, then fades as it goes.
      context.globalAlpha = Math.min(along / 0.08, 1) * (1 - along) ** 1.5 * 0.55;
      context.fillStyle = d.color;
      context.beginPath();
      context.arc(
        side / 2 + radius * Math.cos(angle),
        side / 2 + radius * Math.sin(angle),
        d.size * (1 - 0.6 * along),
        0,
        2 * Math.PI,
      );
      context.fill();
    }
  }

  let last = -Infinity;
  function frame(now) {
    if (!canvas.isConnected) return; // Home was left: stop for good
    if (now - last >= FRAME_MS) {
      last = now;
      draw(still.matches ? 0 : now);
    }
    if (!still.matches) requestAnimationFrame(frame); // the browser pauses this in a hidden tab
  }
  requestAnimationFrame(frame);
}
