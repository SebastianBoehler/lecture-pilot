import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";

import { AppHeader } from "./shell/AppHeader";
import { SessionProvider } from "./study/Session";
import { AppRoutes } from "./AppRoutes";
import { routePath, type AppRoute } from "./shell/appRoute";
import { useCourses } from "./courses/useCourses";
import { I18nProvider, type Locale } from "./i18n/i18n";
import { readLocalePreference, writeLocalePreference } from "./i18n/localePreference";
import { useLearnerProfile } from "./profile/useLearnerProfile";
import { useAppRoute } from "./shell/useAppRoute";
import { useViewTransitionReset } from "./shell/useViewTransitionReset";
import type { Theme } from "./shared/types";

function App() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false, gcTime: 0 } },
      }),
  );
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem("lecturepilot.theme");
    if (saved === "light" || saved === "dark") return saved;
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const [locale, setLocale] = useState<Locale>(() => readLocalePreference());
  const { navigate, route } = useAppRoute();
  const courses = useCourses();
  const learnerProfile = useLearnerProfile(true);
  useViewTransitionReset(route.view);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = locale;
    writeLocalePreference(locale);
  }, [locale]);

  const go = useCallback(
    (next: AppRoute, replace = false) => {
      navigate(routePath(next), { replace });
    },
    [navigate],
  );

  return (
    <QueryClientProvider client={client}>
      <I18nProvider locale={locale} setLocale={setLocale}>
        <div className="app-shell">
          <button
            className="skip-link"
            onClick={() => {
              const main = document.querySelector("main");
              if (main) {
                main.tabIndex = -1;
                main.focus();
              }
            }}
          >
            {locale === "de" ? "Zum Inhalt" : "Skip to content"}
          </button>
          <AppHeader
            route={route}
            courseName={
              "courseId" in route
                ? courses.courses?.find((x) => x.id === route.courseId)?.title
                : undefined
            }
            go={go}
            theme={theme}
            onToggleTheme={() => {
              const next = theme === "light" ? "dark" : "light";
              setTheme(next);
              localStorage.setItem("lecturepilot.theme", next);
            }}
          />
          <SessionProvider>
            <AppRoutes courses={courses} learnerProfile={learnerProfile} route={route} go={go} />
          </SessionProvider>
        </div>
      </I18nProvider>
    </QueryClientProvider>
  );
}

export default App;
