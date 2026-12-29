// Every time SPIDY shows is UAE time, whatever clock the device keeps (29 Dec 2026: a 5pm reminder showed as 21:00).
import { parseTime, uaeClock } from "../src/lib/types";

describe("The UAE clock", () => {
  it("shows one moment the same way however it was written", () => {
    for (const at of ["2027-01-02T17:00:00+04:00", "2027-01-02T13:00:00Z", "2027-01-02T13:00:00", "2027-01-02T18:30:00+05:30"]) {
      expect(uaeClock(parseTime(at))).toBe("2027-01-02T17:00");
    }
  });

  it("moves to the next day at midnight in Dubai, not in London", () => {
    expect(uaeClock(parseTime("2026-12-31T19:59:00Z"))).toBe("2026-12-31T23:59");
    expect(uaeClock(parseTime("2026-12-31T20:00:00Z"))).toBe("2027-01-01T00:00");
  });
});
