(() => {
  "use strict";
  const root = document.documentElement;
  const settings = document.getElementById("preferences");
  const open = document.querySelector(".open-settings");
  const feedback = settings.querySelector('[role="status"]');
  const toggle = document.getElementById("themeToggle");
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const size = settings.querySelector("select");
  const buttons = document.querySelectorAll("[data-version]");
  const picker = document.querySelector(".version-picker");
  const columns = document.querySelector(".verse-columns");
  const [kjv, esv] = document.querySelectorAll(".verse-block");
  const labels = { kjv: "KJV", esv: "ESV", both: "KJV & ESV" };
  let preference;
  let version;

  function renderTheme() {
    const theme = preference || (system.matches ? "dark" : "light");
    root.dataset.theme = theme;
    toggle.textContent = theme === "dark" ? "Light mode" : "Dark mode";
  }

  function showTranslation() {
    // A missing ESV passage only affects this reading. Keep the saved choice.
    const available = !columns || (esv && !esv.classList.contains("hidden"));
    const active = available ? version : "kjv";
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.version === active));
      button.disabled = !available && button.dataset.version !== "kjv";
    }
    if (!columns) return;
    kjv.hidden = active === "esv";
    if (esv) esv.hidden = active === "kjv";
    columns.dataset.translation = active;
    picker.hidden = !available;
    picker.querySelector(".selected-version").textContent = labels[active];
  }

  function refresh() {
    try {
      preference = localStorage.getItem("theme");
    } catch {
      // A blocked store still allows preferences for this page.
    }
    renderTheme();
    size.value = readingLibrary.get("size", "normal");
    if (!size.value) size.value = "normal";
    root.dataset.size = size.value;
    const saved = readingLibrary.get("translation", "kjv");
    version = Object.hasOwn(labels, saved) ? saved : "kjv";
    showTranslation();
  }

  refresh();
  open.hidden = false;
  open.addEventListener("click", () => {
    feedback.textContent = "";
    settings.showModal();
  });
  toggle.addEventListener("click", () => {
    preference = root.dataset.theme === "dark" ? "light" : "dark";
    renderTheme();
    try {
      localStorage.setItem("theme", preference);
    } catch {
      feedback.textContent = readingLibrary.unavailable;
    }
  });
  system.addEventListener("change", renderTheme);
  size.addEventListener("change", () => {
    root.dataset.size = size.value;
    feedback.textContent = readingLibrary.set("size", size.value) ? "" : readingLibrary.unavailable;
  });
  for (const button of buttons) {
    button.addEventListener("click", () => {
      version = button.dataset.version;
      showTranslation();
      const status = settings.open ? feedback : document.querySelector(".reader-status");
      status.textContent = readingLibrary.set("translation", version) ? "" : readingLibrary.unavailable;
      if (picker?.open) {
        picker.open = false;
        picker.querySelector("summary").focus({ preventScroll: true });
      }
    });
  }
  document.getElementById("devotionalContent")?.addEventListener("readingchange", showTranslation);
  window.addEventListener("storage", event => {
    if (!event.key || ["theme", "treasure.translation", "treasure.size"].includes(event.key)) refresh();
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) refresh();
  });
})();
