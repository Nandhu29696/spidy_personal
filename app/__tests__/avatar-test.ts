import { personalTheme } from "../src/ui/theme";
import { avatarColor } from "../src/ui/visual";

describe("Avatar colours", () => {
  const colors = personalTheme.avatars;
  const people = ["Omar Haddad", "Lina Haddad", "Adam Haddad"];
  it("gives each person in the household a colour of their own", () => {
    expect(new Set(people.map((p) => avatarColor(p, people, colors))).size).toBe(3);
  });
  it("still gives one steady colour to a name that is not in the list", () => {
    expect(avatarColor("Sara", people, colors)).toBe(avatarColor("Sara", [], colors));
  });
});
