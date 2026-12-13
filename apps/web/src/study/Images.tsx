import { hasInk } from "./drafts";
import { useState, useEffect } from "react";
import { useTutorCamera } from "../lesson/useTutorCamera";
import { TutorCameraButton, TutorCameraPreview } from "../lesson/TutorCamera";
import { HandwritingPad } from "../lesson/HandwritingPad";
import { useI18n } from "../i18n/i18n";
import { useCopy } from "./ui";

function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const src = URL.createObjectURL(file);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  return url ? <img className="answer-photo" src={url} alt={file.name} /> : null;
}
export default function Images({
  files,
  label,
  onChange,
  onInk,
  draftKey,
}: {
  draftKey?: string;
  onInk: (dirty: boolean) => void;
  files: File[];
  label?: string;
  onChange: (files: File[]) => void;
}) {
  const { t } = useI18n();
  const c = useCopy();
  const camera = useTutorCamera();
  const [error, setError] = useState("");
  const [ink, setInk] = useState<boolean | undefined>(() =>
    draftKey && hasInk(draftKey) ? true : undefined,
  );
  const [dirty, setDirty] = useState(!!ink);
  function attach(...pages: File[]) {
    onChange([...files, ...pages]);
    setError("");
  }
  function capture() {
    try {
      const frame = camera.capture();
      if (!frame) return;
      const bytes = Uint8Array.from(atob(frame), (ch) => ch.charCodeAt(0));
      attach(new File([bytes], "photo.jpg", { type: "image/jpeg" }));
      camera.stop();
    } catch {
      setError(t("camera.frameUnavailable"));
    }
  }
  return (
    <>
      <div className="row">
        <button disabled={dirty} aria-pressed={!!ink} onClick={() => setInk(!ink)}>
          {t("recall.writeHere")}
        </button>
        <TutorCameraButton camera={camera} disabled={false} />
        <label className="attach-photo">
          {label ?? c("Photo", "Foto")}{" "}
          <input
            className="visually-hidden"
            type="file"
            multiple
            accept="image/png,image/jpeg"
            onChange={(e) => {
              const pages = Array.from(e.target.files ?? []);
              if (pages.some((page) => !["image/png", "image/jpeg"].includes(page.type)))
                setError(c("Choose a PNG or JPEG.", "Wähle PNG oder JPEG."));
              else if (pages.length) attach(...pages);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      <TutorCameraPreview {...camera} />
      {camera.status === "active" && (
        <button onClick={capture}>{c("Take photo", "Foto aufnehmen")}</button>
      )}
      {ink !== undefined && (
        <div hidden={!ink}>
          <HandwritingPad
            attach={attach}
            onInk={(value) => {
              setDirty(value);
              onInk(value);
            }}
            draftKey={draftKey}
          />
        </div>
      )}
      {(error || camera.error) && <p role="alert">{error || camera.error}</p>}
      {files.map((file, i) => (
        <div className="row" key={i}>
          <Preview file={file} />
          <button onClick={() => onChange(files.filter((_, idx) => idx !== i))}>
            {c("Remove", "Entfernen")} · {file.name}
          </button>
        </div>
      ))}
    </>
  );
}
