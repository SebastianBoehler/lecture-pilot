import { useId, useState } from "react";

import { useI18n } from "../i18n/i18n";
import { materialFilesFromDrop } from "./materialDrop";

/** Drag & drop target plus file and folder pickers; folders keep their relative paths. */
export function MaterialDropZone({
  disabled,
  onFiles,
}: {
  disabled: boolean;
  onFiles: (files: File[]) => void;
}) {
  const { t } = useI18n();
  const fileInputId = useId();
  const folderInputId = useId();
  const [dragOver, setDragOver] = useState(false);

  function choose(input: HTMLInputElement) {
    const files = Array.from(input.files ?? []);
    input.value = "";
    if (files.length) onFiles(files);
  }

  return (
    <div
      className={`material-drop-zone${dragOver ? " is-drag-over" : ""}${disabled ? " is-disabled" : ""}`}
      data-testid="material-drop-zone"
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDragOver(false);
        if (!disabled) void materialFilesFromDrop(event.dataTransfer).then(onFiles);
      }}
    >
      <span className="material-drop-title">{t("materials.dropTitle")}</span>
      <div className="material-drop-actions">
        <label className="material-drop-button" htmlFor={fileInputId}>
          {t("materials.chooseFiles")}
        </label>
        <label className="material-drop-button" htmlFor={folderInputId}>
          {t("materials.chooseFolder")}
        </label>
      </div>
      <input
        className="material-drop-input"
        disabled={disabled}
        id={fileInputId}
        multiple
        type="file"
        onChange={(event) => choose(event.currentTarget)}
      />
      <input
        className="material-drop-input"
        data-testid="material-folder-input"
        disabled={disabled}
        id={folderInputId}
        multiple
        type="file"
        onChange={(event) => choose(event.currentTarget)}
        {...{ directory: "", webkitdirectory: "" }}
      />
    </div>
  );
}
