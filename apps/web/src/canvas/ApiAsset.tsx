import type { ReactNode } from "react";

import { apiUrl } from "../shared/api";

/** Course and workspace assets are served by the local API without credentials. */
export function ApiImage({ alt, src }: { alt: string; src: string }) {
  return <img alt={alt} src={apiUrl(src)} />;
}

export function ApiVideo({ src, title }: { src: string; title: string }) {
  return <video controls src={apiUrl(src)} title={title} />;
}

export function ApiAssetLink({ children, src }: { children: ReactNode; src: string }) {
  return (
    <a href={apiUrl(src)} rel="noreferrer" target="_blank">
      {children}
    </a>
  );
}
