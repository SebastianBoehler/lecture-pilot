import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProfileView } from "./ProfileView";
import { renderWithI18n } from "../test/renderWithI18n";

describe("ProfileView", () => {
  it("frames the page around local learning personalization without an account", () => {
    renderWithI18n(
      <ProfileView
        courses={[]}
        learnerProfileState={{
          profile: null,
          loading: false,
          error: null,
          saveCalibration: async () => {},
          removePreference: async () => {},
          clearMemory: async () => {},
          refresh: async () => {},
        }}
      />,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Profile" })).toBeInTheDocument();
    expect(screen.getByText("Decide how your tutor supports your learning.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Log out" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Account" })).not.toBeInTheDocument();
  });
});
