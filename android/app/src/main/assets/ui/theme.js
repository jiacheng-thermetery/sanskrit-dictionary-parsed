/* Sets the theme before the first paint. Choices: "system", "light", "dark". */
(function () {
  "use strict";
  var KEY = "skt.theme";
  var query = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var choice = "system";
  try { choice = window.localStorage.getItem(KEY) || "system"; } catch (e) { /* no storage */ }

  /* The app knows what the system has; an Android WebView does not always tell the query. */
  function systemDark() {
    try {
      if (window.SktBridge && window.SktBridge.systemTheme) return window.SktBridge.systemTheme() === "dark";
    } catch (e) { /* ask the browser */ }
    return !!query && query.matches;
  }

  function apply() {
    var dark = choice === "dark" || (choice !== "light" && systemDark());
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#121615" : "#f6f7f6");
    try {
      if (window.SktBridge && window.SktBridge.setTheme) {
        window.SktBridge.setTheme(dark ? "dark" : "light");
      }
    } catch (e) { /* the app has no use for it */ }
  }

  if (query) {
    if (query.addEventListener) query.addEventListener("change", apply);
    else if (query.addListener) query.addListener(apply);
  }
  window.sktOnSystemTheme = apply;
  window.sktTheme = {
    get: function () { return choice; },
    set: function (value) {
      choice = value;
      try { window.localStorage.setItem(KEY, value); } catch (e) { /* lasts until closed */ }
      apply();
    }
  };
  apply();
})();
