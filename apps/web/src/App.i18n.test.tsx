import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import App from "./App";
import { mockLocalApi } from "./shared/testFixtures";

describe("LecturePilot app shell i18n", () => {
  it("switches the app shell between English and German", async () => {
    vi.stubGlobal("fetch", mockLocalApi());
    const user = userEvent.setup();
    window.localStorage.setItem("lecturepilot.locale", "en");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Your courses" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /switch interface to german/i }));

    expect(screen.getByRole("heading", { name: "Deine Kurse" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Neuer Kurs" })).toBeInTheDocument();
    expect(window.localStorage.getItem("lecturepilot.locale")).toBe("de");
    await waitFor(() => expect(document.documentElement.lang).toBe("de"));

    await user.click(screen.getByRole("button", { name: /oberfläche auf englisch umstellen/i }));

    expect(screen.getByRole("heading", { name: "Your courses" })).toBeInTheDocument();
    expect(window.localStorage.getItem("lecturepilot.locale")).toBe("en");
    await waitFor(() => expect(document.documentElement.lang).toBe("en"));
    vi.unstubAllGlobals();
  });
});
it("remembers an explicit theme and keeps the language name readable", async () => {
  vi.stubGlobal("fetch", mockLocalApi());
  localStorage.setItem("lecturepilot.locale", "en");
  localStorage.setItem("lecturepilot.theme", "dark");
  render(<App />);
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(screen.getByText("Deutsch")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /light/i }));
  expect(localStorage.getItem("lecturepilot.theme")).toBe("light");
});
