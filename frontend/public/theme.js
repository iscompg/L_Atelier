// Sets the colour theme before the first paint, so the page never flashes the wrong theme.
// Only the theme preference is stored ("light", "dark" or "system"); nothing about the user or the restaurant.
(function () {
  var pref = "system";
  try { pref = window.localStorage.getItem("latelier-theme") || "system"; } catch (e) { /* storage blocked: follow the system */ }
  if (pref !== "light" && pref !== "dark") pref = "system";
  var dark = pref === "dark" || (pref === "system" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  document.documentElement.setAttribute("data-theme-pref", pref);
})();
