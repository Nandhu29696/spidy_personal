import { avatarColor } from "../src/ui/visual";

describe("Avatar colours", () => {
  const people = ["Omar Haddad", "Lina Haddad", "Adam Haddad"];
  it("gives each person in the household a colour of their own", () => {
    expect(new Set(people.map((p) => avatarColor(p, people))).size).toBe(3);
  });
  it("still gives one steady colour to a name that is not in the list", () => {
    expect(avatarColor("Sara", people)).toBe(avatarColor("Sara", []));
  });
});
