/* Runs before first paint so there is no flash of the wrong theme. External file because the CSP
   allows only script-src 'self' (no inline scripts). Reads two saved choices, nothing else. */
(function () {
  var root = document.documentElement;
  var theme = null;
  var lang = null;
  try {
    theme = window.localStorage.getItem("tejo-theme");
    lang = window.localStorage.getItem("tejo-lang");
  } catch (e) {
    /* storage blocked: fall back to the device setting */
  }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  root.setAttribute("data-theme", theme);
  root.setAttribute("lang", lang === "pt" ? "pt-PT" : "en");
})();
