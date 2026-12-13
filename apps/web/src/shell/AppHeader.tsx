import { useLayoutEffect, useRef } from "react";
import { Home, Languages, Moon, ShieldCheck, Sun, UserRound } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import type { Theme } from "../shared/types";
import type { View } from "./appRoute";

export function AppHeader({
  activeView,
  theme,
  onOpenCourses,
  onOpenPrivacy,
  onOpenProfile,
  onToggleTheme,
}: {
  activeView: View;
  theme: Theme;
  onOpenCourses: () => void;
  onOpenPrivacy: () => void;
  onOpenProfile: () => void;
  onToggleTheme: () => void;
}) {
  const { locale, setLocale, t } = useI18n();
  const header = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const node = header.current!;
    const style = document.documentElement.style;
    const measure = () => style.setProperty("--app-header-height", node.offsetHeight + "px");
    measure();
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    observer?.observe(node);
    return () => {
      observer?.disconnect();
      style.removeProperty("--app-header-height");
    };
  }, []);
  const nextTheme = theme === "light" ? "dark" : "light";
  const nextThemeLabel = nextTheme === "light" ? t("app.theme.light") : t("app.theme.dark");
  const nextLocale = locale === "en" ? "de" : "en";
  const onCourses = activeView === "courses";
  return (
    <header ref={header} className="top-bar">
      <div className="top-brand-zone">
        <button className="brand" type="button" onClick={onOpenCourses}>
          <span>LecturePilot</span>
        </button>
      </div>
      <nav className="top-primary-nav" aria-label={t("nav.primary")}>
        <button
          aria-current={onCourses ? "page" : undefined}
          className={`top-nav-button ${onCourses ? "is-active" : ""}`}
          type="button"
          onClick={onOpenCourses}
        >
          <Home size={16} />
          <span>{t("nav.courses")}</span>
        </button>
      </nav>
      <div className="top-utility-actions">
        <button
          aria-current={activeView === "privacy" ? "page" : undefined}
          aria-label={t("nav.privacy")}
          className="top-icon-button"
          type="button"
          onClick={onOpenPrivacy}
        >
          <ShieldCheck size={17} />
        </button>
        <button
          aria-current={activeView === "profile" ? "page" : undefined}
          aria-label={t("nav.openProfile")}
          className="top-icon-button"
          type="button"
          onClick={onOpenProfile}
        >
          <UserRound size={17} />
        </button>
        <button
          className="top-icon-button language-toggle"
          type="button"
          aria-label={locale === "en" ? t("app.switchToGerman") : t("app.switchToEnglish")}
          onClick={() => setLocale(nextLocale)}
        >
          <Languages size={14} />
          <span aria-hidden="true">{nextLocale.toUpperCase()}</span>
        </button>
        <button
          className="top-icon-button"
          type="button"
          aria-label={t("app.theme.switch", { theme: nextThemeLabel })}
          onClick={onToggleTheme}
        >
          {theme === "light" ? <Moon size={17} /> : <Sun size={17} />}
        </button>
      </div>
    </header>
  );
}
