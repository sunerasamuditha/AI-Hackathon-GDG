import { useEffect, useRef } from "react";
import { useMap } from "@vis.gl/react-google-maps";
import type { FlowCollection } from "../../lib/types";
import { canvasScale } from "./RainOverlay";

const ACTIVE_SPILL_M3S = 0.05;
const FRAME_MS = 33; // about 30 frames a second is plenty for moving dashes

interface Painter {
  repaint: () => void;
}

/**
 * Measured drainage paths drawn on a single canvas over the map (one Google Maps OverlayView): faint lines
 * everywhere, moving dashes where a tank is spilling at this hour, thicker for more water.
 *
 * One canvas replaces hundreds of animated map polylines (one repaint per frame instead of thousands of map
 * object updates). Its pixel size is capped (canvasScale) so a zoomed-out map never asks for a giant canvas.
 */
export function FlowCanvas({ flows, spill, flood }: { flows: FlowCollection; spill: Record<string, number>; flood: boolean }) {
  const map = useMap();
  const latest = useRef({ spill, flood });
  latest.current = { spill, flood };
  const painter = useRef<Painter | null>(null);

  useEffect(() => {
    if (!map || !window.google?.maps?.OverlayView) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const lines = flows.features.map((f) => ({
      id: f.properties.id,
      linked: Boolean(f.properties.to),
      minor: f.properties.size_class === "minor",
      latlngs: f.geometry.coordinates.map(([lng, lat]) => new google.maps.LatLng(lat, lng)),
    }));

    class FlowOverlay extends google.maps.OverlayView {
      canvas = document.createElement("canvas");
      screen: { id: string; linked: boolean; minor: boolean; xy: Float32Array }[] = [];
      offset = 0;
      raf = 0;
      last = 0;
      dpr = 1;

      onAdd() {
        this.canvas.style.position = "absolute";
        this.canvas.style.pointerEvents = "none";
        this.getPanes()?.overlayLayer.appendChild(this.canvas);
      }

      draw() {
        const proj = this.getProjection();
        const bounds = map!.getBounds();
        if (!proj || !bounds) return;
        const sw = proj.fromLatLngToDivPixel(bounds.getSouthWest());
        const ne = proj.fromLatLngToDivPixel(bounds.getNorthEast());
        if (!sw || !ne) return;
        const left = sw.x;
        const top = ne.y;
        const w = Math.max(1, Math.round(ne.x - sw.x));
        const h = Math.max(1, Math.round(sw.y - ne.y));
        const dpr = canvasScale(w, h, 1.5);
        this.dpr = dpr;
        Object.assign(this.canvas.style, { left: `${left}px`, top: `${top}px`, width: `${w}px`, height: `${h}px` });
        if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
          this.canvas.width = Math.round(w * dpr);
          this.canvas.height = Math.round(h * dpr);
        }
        this.screen = lines.map((l) => {
          const xy = new Float32Array(l.latlngs.length * 2);
          l.latlngs.forEach((ll, i) => {
            const p = proj.fromLatLngToDivPixel(ll);
            xy[i * 2] = ((p?.x ?? 0) - left) * dpr;
            xy[i * 2 + 1] = ((p?.y ?? 0) - top) * dpr;
          });
          return { id: l.id, linked: l.linked, minor: l.minor, xy };
        });
        this.paint();
      }

      paint() {
        const ctx = this.canvas.getContext("2d");
        if (!ctx) return;
        const { spill: q, flood: isFlood } = latest.current;
        const dpr = this.dpr;
        ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        let active = 0;
        // Quiet paths first, then the moving ones on top
        ctx.setLineDash([]);
        for (const s of this.screen) {
          if (isFlood && (q[s.id] ?? 0) > ACTIVE_SPILL_M3S) continue;
          ctx.strokeStyle = s.linked ? "rgba(189, 238, 255, 0.55)" : "rgba(189, 238, 255, 0.28)";
          ctx.lineWidth = (s.minor ? 1.1 : 1.8) * dpr;
          stroke(ctx, s.xy);
        }
        ctx.strokeStyle = "rgba(95, 211, 245, 0.95)";
        ctx.setLineDash([7 * dpr, 7 * dpr]);
        ctx.lineDashOffset = -this.offset * dpr;
        for (const s of this.screen) {
          const flow = isFlood ? (q[s.id] ?? 0) : 0;
          if (flow <= ACTIVE_SPILL_M3S) continue;
          active += 1;
          ctx.lineWidth = (1.6 + Math.min(3, Math.log10(1 + flow * 8) * 1.5)) * dpr;
          stroke(ctx, s.xy);
        }
        // Animate only while water is moving and motion is welcome; otherwise one still frame is enough
        if (active > 0 && !reduced && !this.raf) this.raf = requestAnimationFrame(this.tick);
      }

      tick = (t: number) => {
        this.raf = 0;
        if (t - this.last < FRAME_MS) {
          this.raf = requestAnimationFrame(this.tick);
          return;
        }
        const dt = this.last ? Math.min(100, t - this.last) : FRAME_MS;
        this.last = t;
        this.offset = (this.offset + (dt / 1000) * 18) % 14;
        this.paint();
      };

      onRemove() {
        cancelAnimationFrame(this.raf);
        this.raf = 0;
        this.canvas.remove();
      }
    }

    const overlay = new FlowOverlay();
    overlay.setMap(map);
    painter.current = { repaint: () => overlay.paint() };
    return () => {
      painter.current = null;
      overlay.setMap(null);
    };
  }, [map, flows]);

  // A new hour of the replay: repaint with the new spill (the overlay keeps its projected paths)
  useEffect(() => {
    painter.current?.repaint();
  }, [spill, flood]);

  return null;
}

function stroke(ctx: CanvasRenderingContext2D, xy: Float32Array) {
  if (xy.length < 4) return;
  ctx.beginPath();
  ctx.moveTo(xy[0], xy[1]);
  for (let i = 2; i < xy.length; i += 2) ctx.lineTo(xy[i], xy[i + 1]);
  ctx.stroke();
}
