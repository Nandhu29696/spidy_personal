import { pageStyle } from "../src/screens/kit";

/** The content's width and its margins on a screen, beside a side menu of 96 px. */
function place(screen: number) {
  const s = pageStyle(true, screen);
  const outer = Math.min(screen - 96, s.maxWidth);
  const content = outer - 2 * s.paddingHorizontal;
  return { content, margin: (screen - 96 - content) / 2 };
}

test("the content grows with the screen up to 2080, in the middle, at least 64 from each edge", () => {
  expect(place(1920)).toEqual({ content: 1696, margin: 64 });
  expect(place(2560)).toEqual({ content: 2080, margin: 192 });
  expect(place(3840).content).toBe(2080);
  expect(pageStyle(true, 2560).alignSelf).toBe("center");
});

test("nothing changes at 1440 and below", () => {
  expect(place(1440)).toEqual({ content: 1248, margin: 48 });
  expect(pageStyle(true, 1366).paddingHorizontal).toBe(46);
  expect(pageStyle(false, 390).paddingHorizontal).toBe(16);
});
