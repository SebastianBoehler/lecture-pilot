import { afterEach, describe, expect, it } from "vitest";

import { formatLectureDate, localDay } from "./lectureDate";

const originalTimeZone = process.env.TZ;

afterEach(() => {
  process.env.TZ = originalTimeZone;
});

describe("formatLectureDate", () => {
  it.each(["Pacific/Kiritimati", "Europe/Berlin", "America/Los_Angeles", "Pacific/Pago_Pago"])(
    "keeps a date-only lecture on its calendar day in %s",
    (timeZone) => {
      process.env.TZ = timeZone;

      expect(formatLectureDate("2026-08-26", "en")).toBe("Wed, 26 Aug 2026");
      expect(formatLectureDate("2026-08-26", "de")).toBe("Mi., 26. Aug. 2026");
    },
  );

  it("returns values that are not calendar dates unchanged", () => {
    expect(formatLectureDate("Draft", "en")).toBe("Draft");
    expect(formatLectureDate("2026-02-30", "en")).toBe("2026-02-30");
    expect(formatLectureDate("2026-08-26T10:00:00Z", "en")).toBe("2026-08-26T10:00:00Z");
  });
});

describe("localDay", () => {
  it("names the calendar day of a UTC timestamp in the plan's time zone", () => {
    expect(localDay("2026-12-14T21:34:58Z", "Australia/Sydney")).toBe("2026-12-15");
    expect(localDay("2026-12-14T21:34:58+00:00", "Europe/Berlin")).toBe("2026-12-14");
  });
  it("keeps a bare date and anything unparsable as it is", () => {
    expect(localDay("2026-12-13", "Australia/Sydney")).toBe("2026-12-13");
    expect(localDay("soon", "Australia/Sydney")).toBe("soon");
  });
});
