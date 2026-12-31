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

  it("words every result in the screen's language: no English code in an Arabic step", () => {
    const arabic = makeI18n("ar", () => {});
    const said = (title: string) => stepTitle(step({ title }), arabic.tn, arabic.t);
    expect(said("weather_forecast: no_forecast_yet")).toBe("توقعات الطقس: لا توجد توقعات لهذه التواريخ بعد");
    expect(said("prepare_renewal_pack: already_prepared")).toMatch(/: تمت الموافقة من قبل$/);
    for (const code of ["unfinished", "lookup_unfinished", "missing_title", "some_new_code"]) {
      expect(said(`web_research: ${code}`)).not.toMatch(/[a-z]{2,}/i);
    }
    expect(stepTitle(step({ title: "web_research: unfinished" }), tn, tr)).toMatch(/may be incomplete$/);
    expect(Object.keys(ar.trace.result).sort()).toEqual(Object.keys(en.trace.result).sort());
    const blocked = step({ agent: "guardian", kind: "refused", detail: { category: "send_document_data" } });
    expect(stepTitle(blocked, tn, tr)).toBe("Blocked: sending document details to someone else");
    expect(stepTitle(blocked, arabic.tn, arabic.t)).toBe("رُفض: إرسال بيانات وثيقة إلى شخص آخر");
  });

  it("says where a fact was checked", () => {
    const checked = (detail: object) => stepTitle(step({ agent: "guardian", kind: "grounding", detail: { claims: 1, ungrounded: [], ...detail } }), tn, tr);
    expect(checked({ where: "web" })).toBe("Checked 1 fact in the answer: found in the web sources");
    expect(checked({ where: "records" })).toBe("Checked 1 fact in the answer: found in SPIDY's records");
    expect(checked({})).toBe("Checked 1 fact in the answer: found in SPIDY's records"); // steps from before
    expect(checked({ claims: 4, ungrounded: [{}], corrected: true })).toMatch(/corrected the renewals to match the pack$/);
  });

  it("has every tool name in both languages", () => {
    expect(Object.keys(ar.toolName).sort()).toEqual(Object.keys(en.toolName).sort());
  });
});
