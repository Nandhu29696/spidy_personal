// Runs before the first paint: the chosen theme's background, so the other one never flashes.
// The two colours are `bg` of Day and Night in src/ui/theme.tsx (a test keeps them the same).
(function () {
  var night = false;
  try { night = localStorage.getItem("spidy.theme") === "night"; } catch (e) {}
  if (!night) return; // Day is already in the page
  var root = document.documentElement;
  root.style.backgroundColor = "#0B1311";
  root.style.colorScheme = "dark";
  document.querySelector('meta[name="theme-color"]').setAttribute("content", "#0B1311");
  document.querySelector('meta[name="color-scheme"]').setAttribute("content", "dark");
})();
