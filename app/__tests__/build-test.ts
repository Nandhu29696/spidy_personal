import { commitOf, skyOf } from "../src/lib";

describe("The commit at the foot of More", () => {
  it("comes from the build, then the package's stamp, and never shows the raw placeholder", () => {
    expect(commitOf("abc1234", "$Format" + ":%h$")).toBe("abc1234");
    expect(commitOf(undefined, "7ebea66")).toBe("7ebea66");
    expect(commitOf(undefined, "$Format" + ":%h$")).toBe("development");
  });
});

describe("The sky on Home", () => {
  it("is rain likely from a 50% chance, whatever dry code the forecast gives", () => {
    expect([0, 1, 2, 3].map((c) => skyOf(c, 50))).toEqual(Array(4).fill("rain_likely"));
    expect([skyOf(0, 49), skyOf(0, null), skyOf(0), skyOf(63, 90), skyOf(95, 90)]).toEqual(["clear", "clear", "clear", "rain", "thunder"]);
  });
  it("has the words in both languages", () => {
    expect(require("../src/i18n/en.json").weather.sky.rain_likely).toBe("rain likely");
    expect(require("../src/i18n/ar.json").weather.sky.rain_likely).toBe("مطر محتمل");
  });
});
