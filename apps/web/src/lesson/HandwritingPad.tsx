import { useEffect, useRef, useState, type PointerEvent } from "react";
import { getStroke } from "perfect-freehand";
import { useI18n } from "../i18n/i18n";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import { useCopy } from "../study/ui";
type Stroke = { points: number[][]; pen: boolean };
function paint(ctx: CanvasRenderingContext2D, s: Stroke) {
  const outline = getStroke(s.points, { size: 5, simulatePressure: !s.pen, last: true });
  ctx.fillStyle = "#151513";
  ctx.beginPath();
  for (const [x, y] of outline) ctx.lineTo(x, y);
  ctx.fill();
}
export function HandwritingPad({
  attach,
  onInk,
  draftKey,
}: {
  draftKey?: string;
  onInk: (dirty: boolean) => void;
  attach: (file: File) => void;
}) {
  const { t } = useI18n();
  const c = useCopy();
  const canvas = useRef<HTMLCanvasElement>(null);
  const background = useRef<HTMLCanvasElement | null>(null);
  const pointer = useRef<number | null>(null);
  const strokes = useRef<Stroke[]>([]);
  const [ink, setInk] = useState(false);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  useVersionUpdateActivity(ink);
  const key = draftKey && draftKey + ":ink";
  useEffect(() => {
    if (!key) return;
    try {
      const saved = localStorage.getItem(key);
      if (saved) {
        strokes.current = JSON.parse(saved);
        redraw();
      }
    } catch {
      setError(true);
    }
  }, [key]);
  function persist() {
    onInk(!!strokes.current.length);
    if (!key) return;
    try {
      if (strokes.current.length) localStorage.setItem(key, JSON.stringify(strokes.current));
      else localStorage.removeItem(key);
    } catch {
      setError(true);
    }
  }
  function redraw(active = false) {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) {
      setError(true);
      return;
    }
    if (active && background.current) {
      ctx.drawImage(background.current, 0, 0);
      paint(ctx, strokes.current.at(-1)!);
      setInk(true);
      return;
    }
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, 1200, 900);
    for (const stroke of strokes.current) paint(ctx, stroke);
    const cache = background.current ?? document.createElement("canvas");
    cache.width = 1200;
    cache.height = 900;
    cache.getContext("2d")?.drawImage(ctx.canvas, 0, 0);
    background.current = cache;
    setInk(!!strokes.current.length);
  }
  function draw(e: PointerEvent<HTMLCanvasElement>, first: boolean) {
    if (busy || e.currentTarget.closest("fieldset:disabled")) return;
    if (first) {
      if (pointer.current !== null || e.button !== 0) return;
      if (!background.current) redraw();
      pointer.current = e.pointerId;
      onInk(true);
      e.currentTarget.setPointerCapture(e.pointerId);
      strokes.current.push({ points: [], pen: e.pointerType === "pen" });
    } else if (pointer.current !== e.pointerId) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const stroke = strokes.current.at(-1)!;
    stroke.points.push([
      ((e.clientX - rect.left) * 1200) / rect.width,
      ((e.clientY - rect.top) * 900) / rect.height,
      e.pressure,
    ]);
    redraw(true);
  }
  function end(e: PointerEvent<HTMLCanvasElement>) {
    if (pointer.current !== e.pointerId) return;
    pointer.current = null;
    persist();
    if (canvas.current) background.current?.getContext("2d")?.drawImage(canvas.current, 0, 0);
  }
  function send() {
    if (!canvas.current || pointer.current !== null) return;
    setBusy(true);
    canvas.current.toBlob((blob) => {
      setBusy(false);
      if (!blob) {
        setError(true);
        return;
      }
      attach(new File([blob], "ink.png", { type: "image/png" }));
      strokes.current = [];
      persist();
      redraw();
    });
  }
  return (
    <>
      <canvas
        ref={canvas}
        width="1200"
        height="900"
        aria-label={t("recall.pad")}
        className="study-ink"
        onPointerDown={(e) => draw(e, true)}
        onPointerMove={(e) => draw(e, false)}
        onPointerUp={end}
        onPointerCancel={end}
        onLostPointerCapture={end}
      />
      <div className="row">
        <button
          disabled={!ink || busy}
          onClick={() => {
            strokes.current.pop();
            persist();
            redraw();
          }}
        >
          {c("Undo", "Rückgängig")}
        </button>
        <button
          disabled={!ink || busy}
          onClick={() => {
            strokes.current = [];
            persist();
            redraw();
          }}
        >
          {t("recall.clear")}
        </button>
        <button disabled={!ink || busy} onClick={send}>
          {c("Attach page", "Seite anhängen")}
        </button>
      </div>
      {error && <p role="alert">{t("recall.inkExportFailed")}</p>}
    </>
  );
}
