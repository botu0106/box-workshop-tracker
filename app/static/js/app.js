// QutiFlow: small helpers used on every page. The site works without them;
// they only make it quicker to use.
(function () {
  "use strict";
  const script = document.currentScript;
  const DAYS = script.dataset.days;
  const HOURS = script.dataset.hours;
  const MINUTES = script.dataset.minutes;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;

  // Notifications close by the × button or by themselves after 8 seconds
  function closeToast(toast) {
    toast.classList.add("hide");
    setTimeout(function () { toast.remove(); }, 300);
  }
  document.querySelectorAll(".toast").forEach(function (toast) {
    toast.querySelector(".toast-close").addEventListener("click", function () { closeToast(toast); });
    setTimeout(function () { closeToast(toast); }, 8000);
  });

  // Save a setting without reloading the page
  window.saveSetting = function (name, value) {
    const body = new URLSearchParams();
    body.append(name, value);
    return fetch("/settings", {
      method: "POST",
      headers: { "X-CSRF-Token": csrf, "X-Requested-With": "fetch" },
      body: body,
    });
  };

  // Collapse or open the side menu; the choice is remembered for the user
  const toggle = document.getElementById("menu-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      const collapsed = document.documentElement.classList.toggle("menu-collapsed");
      window.saveSetting("menu_collapsed", collapsed ? "on" : "off");
    });
  }

  // Forms that need a confirmation: <form data-confirm="...">
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  // Close an open "⋯" menu when clicking elsewhere
  document.addEventListener("click", function (event) {
    document.querySelectorAll("details.menu[open]").forEach(function (menu) {
      if (!menu.contains(event.target)) menu.removeAttribute("open");
    });
  });

  // Running timers: <span data-since="2026-12-07T09:30:00"> shows the time passed
  function formatMinutes(total) {
    const d = Math.floor(total / 1440);
    const h = Math.floor((total % 1440) / 60);
    const m = total % 60;
    if (d) return d + " " + DAYS + " " + h + " " + HOURS;
    return h ? h + " " + HOURS + " " + String(m).padStart(2, "0") + " " + MINUTES : m + " " + MINUTES;
  }
  function tick() {
    document.querySelectorAll("[data-since]").forEach(function (el) {
      const since = new Date(el.dataset.since);
      const minutes = Math.max(0, Math.floor((Date.now() - since.getTime()) / 60000));
      el.textContent = formatMinutes(minutes);
    });
  }
  if (document.querySelector("[data-since]")) {
    tick();
    setInterval(tick, 30000);
  }

  // Charts wider than a phone screen start at their newest (right-hand) end
  document.querySelectorAll(".scroll-x").forEach(function (box) {
    if (box.scrollWidth > box.clientWidth) box.scrollLeft = box.scrollWidth;
  });

  // Quick-fill buttons: <button data-fill="#quantity" data-value="1000">
  document.querySelectorAll("[data-fill]").forEach(function (button) {
    button.addEventListener("click", function () {
      const input = document.querySelector(button.dataset.fill);
      input.value = button.dataset.value;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  });

  // Number steppers: <button data-step="-1" data-target="#boxes_defective">
  document.querySelectorAll("[data-step]").forEach(function (button) {
    button.addEventListener("click", function () {
      const input = document.querySelector(button.dataset.target);
      const current = parseInt(input.value, 10) || 0;
      input.value = Math.max(0, current + Number(button.dataset.step));
    });
  });
})();
