import { X, Undo2 } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { apiUrl } from "../../shared/api";
import { materialName } from "../../courses/materialName";
import { id, knowledge } from "../api";
import { useCopy } from "../ui";
import type { CanvasControl, Viewer } from "./useCanvasCommands";
const FunctionPlot = lazy(() => import("../FunctionPlot"));

function PageView({ cid, viewer }: { cid: string; viewer: Viewer }) {
  const c = useCopy();
  const { payload } = viewer.command as Extract<Viewer["command"], { type: "open_page" }>;
  const path = knowledge(cid) + "/pages/" + id(payload.material_digest) + "/" + payload.page;
  const [zoom, setZoom] = useState(1);
  const [text, setText] = useState<string | null>(null);
  const frame = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live = true;
    fetch(apiUrl(path))
      .then((r) => (r.ok ? r.json() : Promise.reject(Error("page"))))
      .then((page: { text: string }) => {
        if (!live) return;
        setText(page.text);
        if (!payload.has_image && frame.current) viewer.ready(frame.current);
      })
      .catch(() => live && viewer.failed());
    return () => {
      live = false;
    };
  }, [path, payload.has_image, viewer]);
  const source = materialName(payload.path, 0, c("Source", "Quelle"));
  return (
    <div ref={frame}>
      <h3 tabIndex={-1}>
        {source}, {c("page", "Seite")} {payload.page}
      </h3>
      {payload.has_image && (
        <>
          <div className="row">
            <button onClick={() => setZoom((z) => Math.min(3, z + 0.25))}>
              {c("Zoom in", "Vergrößern")}
            </button>
            <button onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>
              {c("Zoom out", "Verkleinern")}
            </button>
            <button onClick={() => setZoom(1)}>{c("Fit page", "Ganze Seite")}</button>
          </div>
          <div className="canvas-page">
            <img
              src={apiUrl(path + "/image")}
              alt={text ? text.slice(0, 600) : source}
              style={{ width: `${zoom * 100}%` }}
              onLoad={(event) => {
                const image = event.currentTarget;
                void image
                  .decode?.()
                  .catch(() => undefined)
                  .then(() => viewer.ready(image));
              }}
              onError={() => viewer.failed()}
            />
          </div>
        </>
      )}
      {text && (
        <details open={!payload.has_image}>
          <summary>{c("Page text", "Seitentext")}</summary>
          <p className="canvas-page-text">{text}</p>
        </details>
      )}
    </div>
  );
}

export function CanvasViewer({ cid, canvas }: { cid: string; canvas: CanvasControl }) {
  const c = useCopy();
  const viewer = canvas.viewer;
  if (!viewer) return null;
  const { command } = viewer;
  return (
    <section className="study canvas-viewer" aria-label={c("Tutor view", "Tutor-Ansicht")}>
      <div className="row canvas-viewer-actions">
        <button onClick={canvas.close} title={c("Close view", "Ansicht schließen")}>
          <X size={18} aria-hidden="true" />
          <span>{c("Close view", "Ansicht schließen")}</span>
        </button>
        <button onClick={canvas.undo} title={c("Undo view", "Ansicht zurücknehmen")}>
          <Undo2 size={18} aria-hidden="true" />
          <span>{c("Undo view", "Ansicht zurücknehmen")}</span>
        </button>
        <button onClick={canvas.returnToWork}>
          {c("Return to my work", "Zurück zu meiner Aufgabe")}
        </button>
      </div>
      {command.type === "open_page" ? (
        <PageView key={command.id} cid={cid} viewer={viewer} />
      ) : (
        <Suspense>
          <FunctionPlot
            key={command.id}
            spec={command.payload}
            title={command.payload.title}
            onReady={viewer.ready}
            onError={viewer.failed}
          />
        </Suspense>
      )}
    </section>
  );
}
