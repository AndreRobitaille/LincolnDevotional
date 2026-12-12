(() => {
  "use strict";
  if (typeof readingLibrary === "undefined") return;
  const home = document.getElementById("devotionalContent");
  const bookmark = document.querySelector(".bookmark");
  const status = document.querySelector(".reader-status");
  const library = readingLibrary;
  let day;
  let collection = "";

  for (const panel of document.querySelectorAll(".version-picker, .entry-topic-chips")) {
    function dismiss(event) {
      if (panel.open && !panel.contains(event.target)) panel.open = false;
    }
    document.addEventListener("click", dismiss);
    document.addEventListener("focusin", dismiss);
    panel.addEventListener("keydown", event => {
      if (event.key === "Escape" && panel.open) {
        panel.open = false;
        panel.querySelector("summary").focus({ preventScroll: true });
      }
    });
  }

  function showBookmark() {
    const saved = library.list("bookmarks").some(item => item.day === day);
    bookmark.setAttribute("aria-pressed", String(saved));
    bookmark.querySelector("span").textContent = saved ? "Bookmarked" : "Bookmark";
  }

  function openReading(mmdd, key = "") {
    day = mmdd;
    collection = key;
    const todayLink = document.querySelector('.site-nav [href="/"]');
    const topicsLink = document.querySelector('.site-nav [href$="explore/"]');
    const today = new Date();
    const isToday = Number(mmdd) === (today.getMonth() + 1) * 100 + today.getDate();
    todayLink.removeAttribute("aria-current");
    topicsLink.removeAttribute("aria-current");
    if (key) topicsLink.setAttribute("aria-current", "location");
    else if (isToday) todayLink.setAttribute("aria-current", "page");
    status.textContent = "";
    const related = document.querySelector(".entry-topic-chips");
    if (related) related.hidden = Boolean(key) || !related.querySelector("a");
    showBookmark();
    bookmark.hidden = false;
    library.remember(day, collection);
  }

  function link(href, text) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = text;
    return a;
  }

  // Context belongs to this visit. Shared links and canonical URLs stay date-only.
  function openDatedPage() {
    const mmdd = document.querySelector(".date-picker-wrap").dataset.entryMmdd;
    const steps = JSON.parse(document.getElementById("collection-data").textContent);
    const key = location.hash.slice(1);
    const step = Object.hasOwn(steps, key) ? steps[key] : null;
    const nav = document.querySelector(".collection-nav");
    const ending = document.querySelector(".collection-steps");
    document.querySelector(".entry-nav").hidden = !!step;
    nav.hidden = ending.hidden = !step;
    document.querySelector(".entry-card").classList.toggle("in-collection", !!step);
    if (step) {
      const all = "/explore/?" + key;
      const position = document.createElement("span");
      position.textContent = step.number + " of " + step.total;
      nav.replaceChildren(link(all, "← Back to " + step.name), position);
      ending.replaceChildren();
      if (step.previous) ending.append(link(step.previous + "#" + key, "← Previous"));
      if (step.next) {
        const next = link(step.next + "#" + key, "Next in " + step.name + " →");
        const title = document.createElement("small");
        title.textContent = step.next_title;
        next.append(title);
        ending.append(next);
      } else {
        ending.append(link(all, "All readings in " + step.name + " →"));
      }
    }
    openReading(mmdd, step ? key : "");
  }

  async function loadRelated() {
    const related = document.querySelector(".entry-topic-chips");
    const links = related.querySelector("div");
    try {
      const [vocabulary, assignments] = await Promise.all(
        ["topic_taxonomy", "entry_topics"].map(async file => {
          const response = await fetch("data/" + file + ".json");
          if (!response.ok) throw new Error("Could not load topics");
          return response.json();
        }),
      );
      function render() {
        const assignment = assignments[home.dataset.entryMmdd];
        links.replaceChildren();
        related.hidden = true;
        if (!assignment) return;
        for (const [field, facet] of [["topics", "topic"], ["reader_needs", "need"]]) {
          for (const slug of assignment[field]) {
            const group = vocabulary[field].find(item => item.slug === slug);
            if (group) links.append(link("/explore/?" + facet + "=" + slug, group.name));
          }
        }
        related.hidden = !links.children.length;
      }
      render();
      home.addEventListener("readingchange", render);
    } catch {
      // An optional related list must never displace the stamped reading.
    }
  }

  bookmark.addEventListener("click", () => {
    if (!library.toggleBookmark(day, collection)) {
      status.textContent = library.unavailable;
      return;
    }
    showBookmark();
    status.textContent = bookmark.getAttribute("aria-pressed") === "true"
      ? "Saved to your library." : "Removed from your library.";
  });
  if (home) {
    home.addEventListener("readingchange", () => openReading(home.dataset.entryMmdd));
    loadRelated();
  } else {
    openDatedPage();
    window.addEventListener("hashchange", openDatedPage);
  }
  window.addEventListener("storage", showBookmark);
  window.addEventListener("pageshow", event => {
    if (event.persisted) showBookmark();
  });
})();
