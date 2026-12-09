(function () {
  "use strict";

  function initNavigation() {
    var sidebar = document.getElementById("sidebar");
    var toggle = document.getElementById("menu-toggle");
    if (!sidebar || !toggle) return;

    function setOpen(open) {
      sidebar.classList.toggle("open", open);
      document.body.classList.toggle("nav-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }

    toggle.addEventListener("click", function () {
      setOpen(!sidebar.classList.contains("open"));
    });
    sidebar.addEventListener("click", function (event) {
      if (event.target.closest("a")) setOpen(false);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setOpen(false);
    });
    document.addEventListener("click", function (event) {
      if (sidebar.classList.contains("open") && !sidebar.contains(event.target) && !toggle.contains(event.target)) {
        setOpen(false);
      }
    });
  }

  function initPasswordToggles() {
    document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
      var input = document.getElementById(button.getAttribute("data-password-toggle"));
      if (!input) return;
      button.addEventListener("click", function () {
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        button.textContent = show ? "Hide" : "Show";
        button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });
  }

  function initLoadingForms() {
    document.querySelectorAll("form[data-loading]").forEach(function (form) {
      form.addEventListener("submit", function () {
        var button = form.querySelector("button[type='submit'], input[type='submit']");
        if (!button) return;
        if (button.tagName === "INPUT") {
          button.value = button.getAttribute("data-loading-text") || "Working…";
        } else {
          button.textContent = button.getAttribute("data-loading-text") || "Searching…";
        }
        button.disabled = true;
        button.classList.add("is-loading");
        form.setAttribute("aria-busy", "true");
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initNavigation();
    initPasswordToggles();
    initLoadingForms();
  });
})();
