import { useEffect, useRef } from "react";

/**
 * Falling rain drawn over the map, as heavy as the basin's rain at the current hour of the replay.
 * Purely visual: it never covers controls (pointer-events: none) and stays off for reduced motion.
 */
export function RainOverlay({ mmPerHour }: { mmPerHour: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const target = useRef(mmPerHour);
  target.current = mmPerHour;

  useEffect(() => {
    const el = canvas.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    let raf = 0;
    let w = 0;
    let h = 0;
    const resize = () => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      w = el.clientWidth;
      h = el.clientHeight;
      el.width = Math.round(w * dpr);
      el.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    // A fixed pool of drops placed on a deterministic lattice; intensity decides how many are drawn.
    const POOL = 700;
    const drops = Array.from({ length: POOL }, (_, i) => ({
      x: ((i * 7919) % 1000) / 1000,
      y: ((i * 104729) % 1000) / 1000,
      speed: 0.55 + ((i * 31) % 45) / 100,
      len: 9 + ((i * 17) % 12),
    }));
    let last = performance.now();
    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      ctx.clearRect(0, 0, w, h);
      const mmh = target.current;
      const n = Math.min(POOL, Math.round(mmh * 38));
      if (n > 0) {
        ctx.strokeStyle = "rgba(205, 232, 255, 0.55)";
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        for (let i = 0; i < n; i++) {
          const d = drops[i];
          d.y += d.speed * dt * 1.6;
          d.x += d.speed * dt * 0.18;
          if (d.y > 1) d.y -= 1;
          if (d.x > 1) d.x -= 1;
          const x = d.x * w;
          const y = d.y * h;
          ctx.moveTo(x, y);
          ctx.lineTo(x + d.len * 0.18, y + d.len);
        }
        ctx.stroke();
        if (mmh > 6) {
          ctx.fillStyle = `rgba(20, 40, 60, ${Math.min(0.18, (mmh - 6) / 60)})`;
          ctx.fillRect(0, 0, w, h);
        }
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, []);

  return <canvas ref={canvas} className="rain-canvas" aria-hidden="true" />;
}
