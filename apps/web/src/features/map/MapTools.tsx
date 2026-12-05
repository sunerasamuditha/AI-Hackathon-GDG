import { useEffect, useRef, useState } from "react";
import { Layers } from "lucide-react";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";

/** Top-right map controls: 2D / 3D, and a layers menu (base map, drainage paths, rain). */
export function MapTools({ can3d }: { can3d: boolean }) {
  const t = useT();
  const { mapType, setMapType, showFlows, toggleFlows, showRain, toggleRain, view3d, setView3d } = useUi();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  return (
    <div className="float map-tools" data-tour="maptools">
      {can3d && (
        <div className="segmented" role="group" aria-label={t("map.view")}>
          <button type="button" aria-pressed={!view3d} onClick={() => setView3d(false)}>
            {t("map.view.2d")}
          </button>
          <button type="button" aria-pressed={view3d} onClick={() => setView3d(true)}>
            {t("map.view.3d")}
          </button>
        </div>
      )}
      <div className="layers" ref={box}>
        <button type="button" className="btn btn-sm btn-icon" aria-expanded={open} aria-label={t("map.layers")} title={t("map.layers")} onClick={() => setOpen(!open)}>
          <Layers size={16} aria-hidden="true" />
        </button>
        {open && (
          <div className="layers-pop" role="dialog" aria-label={t("map.layers")}>
            {!view3d && (
              <>
                {(["hybrid", "terrain", "roadmap"] as const).map((mt) => (
                  <label key={mt}>
                    <input type="radio" name="maptype" checked={mapType === mt} onChange={() => setMapType(mt)} />
                    {t(`map.type.${mt}` as MessageKey)}
                  </label>
                ))}
                <hr />
              </>
            )}
            <label>
              <input type="checkbox" checked={showFlows} onChange={toggleFlows} />
              {t("map.flows")}
            </label>
            <label>
              <input type="checkbox" checked={showRain} onChange={toggleRain} />
              {t("map.rain")}
            </label>
            <span className="xs muted">{t("map.flows.measured")}</span>
          </div>
        )}
      </div>
    </div>
  );
}
