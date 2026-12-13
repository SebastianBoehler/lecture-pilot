import { useLayoutEffect, useRef } from "react";
import { ChevronDown, Languages, Moon, ShieldCheck, Sun, UserRound } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import type { Theme } from "../shared/types";
import type { AppRoute, Go } from "./appRoute";
import { CourseTabs } from "../courses/CourseTabs";

export function AppHeader({
  route,
  courseName,
  go,
  theme,
  onToggleTheme,
}: {
  route: AppRoute;
  courseName?: string;
  go: Go;
  theme: Theme;
  onToggleTheme: () => void;
}) {
  const activeView = route.view;
  const focused =
    activeView === "attempt" ||
    activeView === "mock" ||
    activeView === "worksheet" ||
    activeView === "lesson";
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
  return (
    <header ref={header} className="top-bar">
      <button className="brand" type="button" onClick={() => go({ view: "courses" })}>
        <svg width="28" height="30" viewBox="0 0 29 30" aria-hidden="true" fill="currentColor">
          <path d="M1 6.5c5.3-.1 9.7 1.5 12 4.2v15C10.8 23.8 6.6 22 1 22Z M16 10.7C18.7 8 22.4 6.5 28 6.5V22c-5.3 0-9.4 1.7-12 3.7Z M16 3 23 .7V4c-2.7.5-5 1.6-7 3.2Z" />
        </svg>
        <span>LecturePilot</span>
      </button>
      {focused && "courseId" in route ? (
        <button
          className="top-context"
          onClick={() => go({ view: "course", courseId: route.courseId, tab: "today" })}
        >
          {t("course.tab.today")}
        </button>
      ) : (
        <button className="top-context" onClick={() => go({ view: "courses" })}>
          {courseName ?? t("nav.courses")}
          {courseName && <ChevronDown size={16} aria-hidden="true" />}
        </button>
      )}
      {route.view === "course" && courseName && (
        <CourseTabs
          activeTab={route.tab === "lessons" ? "map" : route.tab}
          onChange={(tab) => go({ ...route, tab }, true)}
        />
      )}
      <div className="top-utility-actions">
        {!focused && (
          <>
            <button
              aria-current={activeView === "privacy" ? "page" : undefined}
              aria-label={t("nav.privacy")}
              className="top-icon-button"
              type="button"
              onClick={() => go({ view: "privacy" })}
            >
              <ShieldCheck size={17} />
            </button>
            <button
              aria-current={activeView === "profile" ? "page" : undefined}
              aria-label={t("nav.openProfile")}
              className="top-icon-button"
              type="button"
              onClick={() => go({ view: "profile" })}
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
              <span aria-hidden="true">{nextLocale === "de" ? "Deutsch" : "English"}</span>
            </button>
          </>
        )}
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
