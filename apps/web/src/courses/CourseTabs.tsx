import type { KeyboardEvent } from "react";

import { useI18n } from "../i18n/i18n";
import type { CourseTab } from "../shell/appRoute";

const TABS: CourseTab[] = ["today", "map", "lessons", "exam", "progress"];

export function CourseTabs({
  activeTab,
  onChange,
}: {
  activeTab: CourseTab;
  onChange: (tab: CourseTab) => void;
}) {
  const { t } = useI18n();

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % TABS.length;
    if (event.key === "ArrowLeft") nextIndex = (index - 1 + TABS.length) % TABS.length;
    if (event.key === "Home") nextIndex = 0;
    if (event.key === "End") nextIndex = TABS.length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    onChange(TABS[nextIndex]);
    document.getElementById(courseTabId(TABS[nextIndex]))?.focus();
  }

  return (
    <div aria-label={t("course.tabs")} className="workspace-tabs" role="tablist">
      {TABS.map((tab, index) => (
        <button
          aria-controls={coursePanelId(tab)}
          aria-selected={activeTab === tab}
          className={activeTab === tab ? "is-active" : undefined}
          id={courseTabId(tab)}
          key={tab}
          role="tab"
          tabIndex={activeTab === tab ? 0 : -1}
          type="button"
          onClick={() => onChange(tab)}
          onKeyDown={(event) => handleKeyDown(event, index)}
        >
          {t(`course.tab.${tab}`)}
        </button>
      ))}
    </div>
  );
}

export function coursePanelId(tab: CourseTab) {
  return `course-${tab}-panel`;
}

export function courseTabId(tab: CourseTab) {
  return `course-${tab}-tab`;
}
