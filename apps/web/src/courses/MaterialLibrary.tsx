import { useState } from "react";
import { LockKeyhole } from "lucide-react";
import { useI18n } from "../i18n/i18n";
import { roles, type Material } from "../study/types";
import { useCopy } from "../study/ui";
import type { CourseMaterialFile } from "../shared/courseApi";
import { formatBytes } from "./materialUpload";
import { materialName } from "./materialName";

export type Edit = {
  path: string;
  change: Partial<Pick<Material, "role" | "sealed" | "pairs_with">>;
};
type Props = {
  files: Material[];
  stored: CourseMaterialFile[];
  disabled: boolean;
  edit: (input: Edit) => void;
  remove: (path: string) => void;
};
export function MaterialLibrary({ files, stored, disabled, edit, remove }: Props) {
  const { t } = useI18n();
  const c = useCopy();
  const [query, filter] = useState("");
  const [group, choose] = useState("");
  const [page, setPage] = useState(0);
  const [expanded, expand] = useState<string>();
  const labels: Record<(typeof roles)[number], string> = {
    slides: c("Slides", "Folien"),
    notes: c("Notes", "Notizen"),
    script: c("Script", "Skript"),
    exercise_sheet: c("Exercise sheet", "Übungsblatt"),
    solution: c("Solution", "Lösung"),
    past_exam: c("Past exam", "Altklausur"),
    past_exam_solution: c("Past exam solution", "Klausurlösung"),
    formula_sheet: c("Formula sheet", "Formelsammlung"),
    other: c("Other", "Sonstiges"),
  };
  const byPath = new Map(files.map((f) => [f.path, f]));
  const uploads = new Map(stored.map((f) => [f.path, f]));
  const paths = [...uploads.keys()].sort();
  const counts = new Map<string, number>();
  const ordinals = new Map<string, number>();
  const names = new Map<string, string>();
  const attention = (path: string) =>
    byPath.get(path)?.status === "failed" ||
    byPath.get(path)?.seal_decision_pending ||
    uploads.get(path)?.status === "failed";
  for (const path of paths) {
    const role = byPath.get(path)?.role;
    if (role) counts.set(role, (counts.get(role) ?? 0) + 1);
    const kind = role ? labels[role] : c("File", "Datei");
    const ordinal = ordinals.get(kind) ?? 0;
    const name = materialName(path, ordinal, kind);
    if (name !== path) ordinals.set(kind, ordinal + 1);
    names.set(path, name);
  }
  const rows = paths.filter(
    (path) =>
      (!group || (group === "issues" ? attention(path) : byPath.get(path)?.role === group)) &&
      (path + " " + names.get(path)).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()),
  );
  const start = Math.min(page, Math.max(0, Math.ceil(rows.length / 10) - 1)) * 10;
  const states = {
    pending: c("Waiting", "Wartet"),
    extracting: c("Reading", "Wird gelesen"),
    ready: c("Ready", "Bereit"),
    failed: c("Failed", "Fehlgeschlagen"),
  };
  return (
    <section className="study file-library" aria-label={t("materials.files")}>
      {paths.length > 0 && (
        <h2>
          {t("materials.files")} ({paths.length})
        </h2>
      )}
      {!paths.length ? (
        <small role="status">{t("materials.noFiles")}</small>
      ) : (
        <>
          <div className="row">
            <input
              type="search"
              value={query}
              placeholder={c("Search files", "Dateien suchen")}
              aria-label={c("Search files", "Dateien suchen")}
              onChange={(e) => {
                filter(e.target.value);
                setPage(0);
              }}
            />
            <select
              value={group}
              aria-label={c("Filter files", "Dateien filtern")}
              onChange={(e) => {
                choose(e.target.value);
                setPage(0);
              }}
            >
              <option value="">{c("All files", "Alle Dateien")}</option>
              <option value="issues">
                {c("Needs attention", "Zu prüfen")} ({paths.filter(attention).length})
              </option>
              {roles
                .filter((r) => counts.has(r) || r === group)
                .map((role) => (
                  <option key={role} value={role}>
                    {labels[role]} ({counts.get(role) ?? 0})
                  </option>
                ))}
            </select>
          </div>
          {!rows.length && <p role="status">{c("No matching files", "Keine passenden Dateien")}</p>}
          <ul className="file-rows">
            {rows.slice(start, start + 10).map((path) => {
              const f = byPath.get(path),
                upload = uploads.get(path),
                name = names.get(path)!;
              const change = (patch: Edit["change"]) => edit({ path, change: patch });
              const pairRole =
                f?.role === "solution"
                  ? "exercise_sheet"
                  : f?.role === "past_exam_solution"
                    ? "past_exam"
                    : null;
              const role = f?.role ? labels[f.role] : null;
              const status =
                upload?.status === "failed"
                  ? states.failed
                  : f
                    ? states[f.status]
                    : upload && t(`materials.status.${upload.status}`);
              const isOpen = expanded === path;
              return (
                <li key={path}>
                  <button
                    className="file-row"
                    aria-expanded={isOpen}
                    onClick={() => expand(isOpen ? undefined : path)}
                  >
                    <span>{name}</span>
                    <span>{role}</span>
                    <span>
                      {f?.sealed ? (
                        <>
                          <LockKeyhole size={15} aria-hidden /> {c("Reserved", "Reserviert")}
                          {attention(path) && " · " + status}
                        </>
                      ) : (
                        status
                      )}
                    </span>
                  </button>
                  {isOpen && (
                    <fieldset disabled={disabled} className="file-edit">
                      <p>
                        {name !== path && path + " · "}
                        {upload && formatBytes(upload.size_bytes)}
                        {f &&
                          f.page_count > 0 &&
                          " · " +
                            f.pages_extracted +
                            " / " +
                            f.page_count +
                            " " +
                            c("pages", "Seiten")}
                      </p>
                      {(f?.error || upload?.error) && (
                        <p role="alert">{(f?.error || upload?.error)?.replace(path + ": ", "")}</p>
                      )}
                      {f && (
                        <div className="row">
                          <label>
                            {c("Role", "Rolle")}{" "}
                            <select
                              aria-label={c("Role", "Rolle") + " · " + name}
                              value={f.role ?? ""}
                              disabled={
                                f.status !== "ready" ||
                                !f.role ||
                                f.sealed ||
                                f.seal_decision_pending
                              }
                              onChange={(e) => change({ role: e.target.value as Material["role"] })}
                            >
                              {!f.role && (
                                <option value="">
                                  {c("Unclassified", "Noch nicht zugeordnet")}
                                </option>
                              )}
                              {roles.map((r) => (
                                <option value={r} key={r}>
                                  {labels[r]}
                                </option>
                              ))}
                            </select>
                          </label>
                          {(pairRole || f.pairs_with) && (
                            <label>
                              {c("Pair with", "Verknüpfen mit")}{" "}
                              <select
                                disabled={f.sealed || f.status !== "ready"}
                                value={f.pairs_with ?? ""}
                                onChange={(e) => change({ pairs_with: e.target.value || null })}
                              >
                                <option value="">{c("Unpaired", "Ohne Zuordnung")}</option>
                                {files
                                  .filter(
                                    (g) =>
                                      g.path !== path &&
                                      (g.role === pairRole || g.path === f.pairs_with),
                                  )
                                  .map((g) => (
                                    <option key={g.path} value={g.path}>
                                      {names.get(g.path)}
                                    </option>
                                  ))}
                              </select>
                            </label>
                          )}
                          {!f.seal_decision_pending &&
                            (f.role === "past_exam" ||
                              (f.sealed && f.role !== "past_exam_solution")) && (
                              <label className="option">
                                <input
                                  type="checkbox"
                                  checked={f.sealed}
                                  onChange={(e) => {
                                    if (e.target.checked || confirmRelease(c))
                                      change({ sealed: e.target.checked });
                                  }}
                                />
                                {c("Reserved", "Reserviert")}
                              </label>
                            )}
                        </div>
                      )}
                      {upload && (
                        <button
                          aria-label={t("materials.delete", { path: name })}
                          onClick={() => {
                            if (window.confirm(t("materials.deleteConfirm", { path: name })))
                              remove(path);
                          }}
                        >
                          {c("Delete file", "Datei löschen")}
                        </button>
                      )}
                    </fieldset>
                  )}
                </li>
              );
            })}
          </ul>
          {rows.length > 10 && (
            <div className="row">
              <button disabled={!start} onClick={() => setPage(start / 10 - 1)}>
                {c("Previous", "Zurück")}
              </button>
              <span>
                {start + 1}–{Math.min(rows.length, start + 10)} / {rows.length}
              </span>
              <button disabled={start + 10 >= rows.length} onClick={() => setPage(start / 10 + 1)}>
                {c("Next", "Weiter")}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

export function confirmRelease(c: ReturnType<typeof useCopy>) {
  return window.confirm(
    c(
      "Use this exam for practice? Its questions and solutions may appear in lessons and model requests. You cannot undo this.",
      "Diese Klausur zum Üben freigeben? Aufgaben und Lösungen können in Lektionen und Modellanfragen erscheinen. Das ist unumkehrbar.",
    ),
  );
}
