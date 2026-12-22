// The renewal chain behind "SPIDY caught this" (home/chain.ts): built only from
// the planner's steps, so the same documents must always give the same order.
import { familyChains } from "../src/home/chain";
import { sortMembers } from "../src/home/Family";
import type { MemberOverview, PlanStep } from "../src/lib";

const step = (order: number, doc_type: string, after: string[] = []): PlanStep => ({
  order, doc_type, action: `Renew ${doc_type}`, start_by: "2027-01-01", reason: "", blocked_by: null, verify_at: [], after,
});
const doc = (doc_type: string, days_left: number, status: string) => ({
  doc_type, label: doc_type, expiry_date: "2027-01-01", days_left, status,
});

// The synthetic demo family's shape: Omar sponsors Adam.
const omar: MemberOverview = {
  id: "omar", name: "Omar Haddad", relationship: "self", severity: "due",
  documents: [doc("health_insurance", 12, "urgent"), doc("residence_visa", 26, "due"), doc("emirates_id", 26, "due")],
  steps: [step(1, "health_insurance"), step(2, "residence_visa", ["health_insurance"]), step(3, "emirates_id", ["residence_visa"])],
};
const adam: MemberOverview = {
  id: "adam", name: "Adam Haddad", relationship: "child", sponsor_id: "omar", severity: "expired",
  documents: [doc("passport", -3, "expired"), doc("residence_visa", 40, "due")],
  steps: [step(1, "passport"), step(2, "residence_visa", ["passport", "sponsor:Omar"])],
};
const lina: MemberOverview = { id: "lina", name: "Lina Haddad", relationship: "spouse", severity: "ok", documents: [], steps: [] };

describe("familyChains", () => {
  it("puts the whole family's renewals in dependency order", () => {
    const { main } = familyChains([adam, lina, omar]);
    expect(main).not.toBeNull();
    const stages = main!.stages.map((s) => s.map((n) => n.key));
    expect(stages[0]).toEqual(["omar:health_insurance", "adam:passport"]);
    expect(stages[1]).toEqual(["omar:residence_visa"]);
    expect(stages[2]).toEqual(["omar:emirates_id", "adam:residence_visa"]);
    expect(main!.people).toBe(2);
  });

  it("says who sponsors whom, and only the gates worth saying", () => {
    const { sponsors, gates } = familyChains([omar, adam]);
    expect(sponsors).toHaveLength(1);
    expect(sponsors[0].sponsor.id).toBe("omar");
    expect(sponsors[0].dependants.map((d) => d.id)).toEqual(["adam"]);
    // The Emirates ID following the visa is routine and left out; the rest are sorted by urgency.
    expect(gates.map((g) => `${g.member.id}:${g.gate}>${g.gated}`)).toEqual([
      "adam:passport>residence_visa",
      "omar:health_insurance>residence_visa",
    ]);
  });

  it("gives the same chain whatever order the members arrive in", () => {
    const a = familyChains([omar, adam]).main!.nodes.map((n) => n.key);
    const b = familyChains([adam, omar]).main!.nodes.map((n) => n.key);
    expect(a).toEqual(b);
  });

  it("reads the older blocked_by field, and ignores a sponsor it cannot find", () => {
    const solo: MemberOverview = {
      id: "sara", name: "Sara", relationship: "self", severity: "due", documents: [doc("passport", 5, "urgent")],
      steps: [
        { ...step(1, "passport"), after: undefined },
        { ...step(2, "residence_visa"), after: undefined, blocked_by: "passport" },
        { ...step(3, "emirates_id"), after: undefined, blocked_by: "sponsor:Nobody" },
      ],
    };
    const { main, byKey } = familyChains([solo]);
    expect(byKey["sara:residence_visa"].waits).toEqual(["sara:passport"]);
    expect(byKey["sara:emirates_id"].waits).toEqual([]);
    expect(main!.nodes.map((n) => n.key)).toEqual(["sara:passport", "sara:residence_visa"]);
  });

  it("has no chain when nothing waits on anything", () => {
    const free: MemberOverview = { ...omar, steps: [step(1, "health_insurance")] };
    expect(familyChains([free]).main).toBeNull();
    expect(familyChains([]).main).toBeNull();
  });
});

describe("sortMembers", () => {
  it("lists the account holder, then spouse, children, parents and others", () => {
    const others: MemberOverview = { id: "x", name: "X", severity: "ok", documents: [] };
    expect(sortMembers([others, adam, lina, omar]).map((m) => m.id)).toEqual(["omar", "lina", "adam", "x"]);
  });
});
