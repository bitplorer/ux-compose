/* The whole page follows the theme switch. Clicks belong to ux-channel.js. */
(function () {
  function syncTheme() {
    var theme = document.getElementById("desk_theme");
    if (!theme) return;
    var night = theme.getAttribute("data-theme") !== "light";
    document.querySelectorAll("html, body, [data-theme]").forEach(function (el) {
      el.classList.toggle("dark", night);
    });
  }

  document.addEventListener("channel:applied", syncTheme);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", syncTheme);
  } else {
    syncTheme();
  }
})();
