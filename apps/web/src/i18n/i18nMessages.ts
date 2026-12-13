import { tutorMessages } from "./tutorMessages";
import { courseMessages } from "./courseMessages";
import { deMessages } from "./i18nMessages.de";
import { enMessages } from "./i18nMessages.en";
import { interactiveComponentMessages } from "./interactiveComponentMessages";

export const messages = {
  en: {
    ...tutorMessages.en,
    ...enMessages,
    ...courseMessages.en,
    ...interactiveComponentMessages.en,
  },
  de: {
    ...tutorMessages.de,
    ...deMessages,
    ...courseMessages.de,
    ...interactiveComponentMessages.de,
  },
} as const;

export type MessageKey = keyof typeof messages.en;
