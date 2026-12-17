/* Runs before first paint (blocking, from the head): the saved choice, else the system's, goes on <html>. */
(function () {
  var t = null;
  try { t = localStorage.getItem("aq-theme"); } catch (e) { /* storage blocked: follow the system */ }
  if (t !== "light" && t !== "dark") t = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);
  var m = document.querySelector('meta[name="theme-color"]');
  if (m) m.setAttribute("content", t === "light" ? "#F6F1E7" : "#000000");
})();
