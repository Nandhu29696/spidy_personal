import en from "../src/i18n/en.json";
import ar from "../src/i18n/ar.json";
import { makeI18n } from "../src/i18n";
import { stepTitle, toolName } from "../src/ui/trace";

const { t: tr, tn } = makeI18n("en", () => {});
const step = (over: object): any => ({ agent: "doer", kind: "tool_result", title: "", detail: {}, ...over });

describe("Agent steps", () => {
  it("names a tool in plain words, never by its id", () => {
    expect(toolName("compliance_overview", tr)).toBe("Family documents check");
    expect(stepTitle(step({ title: "compliance_overview: ok" }), tn, tr)).toBe("Family documents check: done");
    expect(stepTitle(step({ title: "compliance_overview: not_found" }), tn, tr)).toBe("Family documents check: not found");
    expect(stepTitle(step({ agent: "guardian", kind: "approved", title: "Owner approved prepare_renewal_pack on a signed device" }), tn, tr))
      .toBe("You approved: Renewal pack");
    expect(stepTitle(step({ agent: "guardian", kind: "declined", title: "Owner declined account_delete" }), tn, tr)).toMatch(/^You declined: /);
    expect(toolName("some_new_tool", tr)).toBe("some new tool");
  });

  it("has every tool name in both languages", () => {
    expect(Object.keys(ar.toolName).sort()).toEqual(Object.keys(en.toolName).sort());
  });
});
