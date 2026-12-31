// overwatch-ui theme: Light / Dark / System from the nav's theme menu, kept in localStorage. Loaded in <head>
// without defer so the first paint already has the chosen theme (the CSP forbids inline scripts). Light is the
// default for a first visit; System follows prefers-color-scheme live, and other open tabs follow a change.
// The menu is a details.menu: app.js closes it on an outside click and on Escape; here it closes on a choice,
// opens with the focus on the current choice, and the arrow keys move between the three rows.
(function () {
  "use strict";
  var KEY = "ow-theme";
  var WORD = { light: "Light", dark: "Dark", system: "System" };
  var root = document.documentElement;
  var mem = "light";  // used when localStorage is not available
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function choice() {
    try {
      var v = localStorage.getItem(KEY);
      return v === "dark" || v === "system" ? v : "light";
    } catch (e) {
      return mem;
    }
  }

  function apply() {
    var c = choice();
    var dark = c === "dark" || (c === "system" && !!media && media.matches);
    root.setAttribute("data-theme", dark ? "dark" : "light");
    root.setAttribute("data-theme-choice", c);
    var items = document.querySelectorAll("[data-theme-set]");
    for (var i = 0; i < items.length; i++) {
      items[i].setAttribute("aria-checked", items[i].getAttribute("data-theme-set") === c ? "true" : "false");
    }
    var summary = document.querySelector("[data-theme-summary]");
    if (summary) summary.setAttribute("aria-label", "Theme: " + WORD[c]);
  }

  function rows(menu) { return Array.prototype.slice.call(menu.querySelectorAll("[data-theme-set]")); }

  apply();
  // the compact timeline's Show all (app.js toggles it): set before the first paint, so a refresh keeps it open
  try { if (localStorage.getItem("ow-tl-all") === "1") root.setAttribute("data-tl-all", ""); } catch (e) { /* storage off */ }
  if (media) {
    if (media.addEventListener) media.addEventListener("change", apply);
    else if (media.addListener) media.addListener(apply);
  }
  document.addEventListener("DOMContentLoaded", apply);
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-theme-set]");
    if (!b) return;
    mem = b.getAttribute("data-theme-set");
    try { localStorage.setItem(KEY, mem); } catch (e) { /* no storage: this page only */ }
    apply();
    var menu = b.closest("details");
    if (menu) {
      menu.open = false;
      var s = menu.querySelector("summary");
      if (s) s.focus();
    }
  });
  document.addEventListener("toggle", function (ev) {
    var menu = ev.target;
    if (!menu.matches || !menu.matches("details.theme-menu") || !menu.open) return;
    if (menu.querySelector(".theme-panel").contains(document.activeElement)) return;  // the keys got there first
    var on = menu.querySelector('[data-theme-set][aria-checked="true"]');
    if (on) on.focus({ preventScroll: true });
  }, true);
  document.addEventListener("keydown", function (ev) {
    var menu = ev.target.closest && ev.target.closest("details.theme-menu[open]");
    if (!menu || (ev.key !== "ArrowDown" && ev.key !== "ArrowUp" && ev.key !== "Home" && ev.key !== "End")) return;
    var list = rows(menu);
    var i = list.indexOf(document.activeElement);
    if (i < 0) i = list.indexOf(menu.querySelector('[data-theme-set][aria-checked="true"]'));  // still on the button
    var next = ev.key === "Home" ? 0 : ev.key === "End" ? list.length - 1
      : (i + (ev.key === "ArrowDown" ? 1 : -1) + list.length) % list.length;
    list[next].focus();
    ev.preventDefault();
  });
  window.addEventListener("storage", function (ev) { if (ev.key === KEY) apply(); });
})();
