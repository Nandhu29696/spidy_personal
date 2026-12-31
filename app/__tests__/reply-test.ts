import { isArabic, plainReply, replyBlocks } from "../src/lib/reply";

const words = (b: { pieces: { text: string }[] }) => b.pieces.map((p) => p.text).join("");

describe("A reply's layout", () => {
  it("splits the introduction, the numbered items and the closing question", () => {
    const blocks = replyBlocks("Similar roles:\n\n1. **Full Stack Engineer** (React)\n2. Backend Engineer (Python)\n\nShall I look?");
    expect(blocks.map((b) => [b.kind, b.mark])).toEqual([["text", undefined], ["item", "1."], ["item", "2."], ["text", undefined]]);
    expect(blocks[1].pieces).toEqual([{ text: "Full Stack Engineer", bold: true }, { text: " (React)" }]);
    expect(blocks[2].pieces).toEqual([{ text: "Backend Engineer", bold: true }, { text: " (Python)" }]);
    expect(blocks.map(words).join("")).not.toContain("*");
  });
  it("keeps times, dates and prices in ordinary sentences as they are", () => {
    for (const same of ["School starts at 10:30.", "26 December is a holiday.", "2 * 3 = 6", "- 5"]) expect(plainReply(same.replace("- 5", "5"))).toBe(same.replace("- 5", "5"));
    expect(replyBlocks("26 December is a holiday.")[0].kind).toBe("text");
    expect(replyBlocks("• Bus at 10:30 from Al Quoz")[0].pieces).toEqual([{ text: "Bus at 10:30 from Al Quoz" }]);
  });
  it("lays out headings and Arabic items, and keeps a second line with its item", () => {
    const blocks = replyBlocks("## الوثائق\n• جواز السفر: ينتهي قريبا\nابدأ الآن");
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "item"]);
    expect(blocks[1].pieces[0]).toEqual({ text: "جواز السفر", bold: true });
    expect(words(blocks[1])).toContain("\nابدأ الآن");
  });
  it("knows an Arabic reply by its own words, and reads Arabic numbering", () => {
    expect(isArabic("ابدأ بجواز سفر Adam، ثم Emirates ID")).toBe(true);
    expect(isArabic("Adam's name is written آدم")).toBe(false);
    expect(isArabic("1. 85 AED")).toBe(false);
    expect(replyBlocks("١. جواز السفر\n٢. الهوية").map((b) => b.mark)).toEqual(["١.", "٢."]);
  });
  it("copies and reads aloud without marks", () => {
    expect(plainReply("## Top\n* **One** two\n- three")).toBe("Top\n• One two\n• three");
  });
  it("shows a trip check's own lines as rows, and never guesses a status from other words", () => {
    const trip = "Not ready yet for London, 19 Jan to 29 Jan:\n• Adam's passport (blocked): expired on 27 Dec 2026.\n• Omar's Emirates ID (caution): expires on 26 Jan.\nCheck GOV.UK.";
    expect(replyBlocks(trip).map((b) => [b.kind, b.status, b.word, b.mark])).toEqual([
      ["heading", undefined, undefined, undefined], ["check", "blocked", "Blocked", "Adam's passport"],
      ["check", "caution", "Caution", "Omar's Emirates ID"], ["text", undefined, undefined, undefined]]);
    const ar = "المستندات غير جاهزة بعد لرحلة لندن، من 19 يناير إلى 29 يناير:\n• جواز السفر، آدم (يمنع السفر): انتهى.";
    expect(replyBlocks(ar)[1]).toMatchObject({ kind: "check", status: "blocked", word: "يمنع السفر" });
    for (const other of ["• Adam's passport (blocked): expired.", "Some notes for London:\n• The road (blocked): use another."])
      expect(replyBlocks(other).some((b) => b.kind === "check")).toBe(false);
    for (const said of ["Adam's passport", "blocked", "expired on 27 Dec 2026"]) expect(plainReply(trip).toLowerCase()).toContain(said.toLowerCase());
  });
});
