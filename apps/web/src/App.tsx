import { useCallback, useEffect, useState } from "react";

import { AppHeader } from "./shell/AppHeader";
import { AppRoutes } from "./AppRoutes";
import { routePath, type AppRoute } from "./shell/appRoute";
import { useCourses } from "./courses/useCourses";
import { I18nProvider, type Locale } from "./i18n/i18n";
import { readLocalePreference, writeLocalePreference } from "./i18n/localePreference";
import { useLearnerProfile } from "./profile/useLearnerProfile";
import { useAppRoute } from "./shell/useAppRoute";
import { useLessonSession } from "./lesson/useLessonSession";
import { useViewTransitionReset } from "./shell/useViewTransitionReset";
import { useVersionUpdateActivity } from "./shell/VersionUpdateBoundary";
import type { Theme } from "./shared/types";

function App() {
  const [theme, setTheme] = useState<Theme>("light");
  const [locale, setLocale] = useState<Locale>(() => readLocalePreference());
  const { navigate, route } = useAppRoute();
  const courses = useCourses();
  const learnerProfile = useLearnerProfile(route.view !== "lesson");
  const lesson = useLessonSession({
    route,
    enabled: route.view === "lesson",
    locale,
    navigate,
  });
  const { setPanelMode } = lesson;
  useVersionUpdateActivity(lesson.messages.some((message) => Boolean(message.isPending)));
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
      setPanelMode(null);
    },
    [navigate, setPanelMode],
  );

  return (
    <I18nProvider locale={locale} setLocale={setLocale}>
      <div className="app-shell">
        <AppHeader
          activeView={route.view}
          theme={theme}
          onOpenCourses={() => go({ view: "courses" })}
          onOpenPrivacy={() => go({ view: "privacy" })}
          onOpenProfile={() => go({ view: "profile" })}
          onToggleTheme={() => setTheme(theme === "light" ? "dark" : "light")}
        />
        <AppRoutes
          courses={courses}
          learnerProfile={learnerProfile}
          lesson={lesson}
          route={route}
          go={go}
        />
      </div>
    </I18nProvider>
  );
}

export default App;
