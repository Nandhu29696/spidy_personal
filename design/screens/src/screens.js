// Visual fingerprint: turns a SHA-256 hex string into 8 colour blocks, so two
// people can compare a payload hash at a glance. Each 8-hex chunk picks a hue.
// Decorative only: the hex string is always shown next to it.
document.querySelectorAll(".vhash[data-h]").forEach(function (el) {
  var h = el.getAttribute("data-h");
  for (var i = 0; i < 8; i++) {
    var n = parseInt(h.slice(i * 8, i * 8 + 8), 16);
    var b = document.createElement("i");
    b.style.background = "hsl(" + (n % 360) + ", 72%, " + (52 + (n >> 9) % 14) + "%)";
    el.appendChild(b);
  }
});
