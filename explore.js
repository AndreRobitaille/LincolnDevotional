(function () {
  "use strict";

  const dataNode = document.getElementById("explore-data");
  const resultsNode = document.querySelector("[data-explore-results]");
  const countNode = document.querySelector("[data-result-count]");
  const clearButton = document.querySelector(".explore-clear");
  const searchInput = document.getElementById("devotion-search");
  const searchStatus = document.getElementById("search-status");
  const retiredFilter = document.querySelector("[data-retired-filter]");
  const filterDescription = document.querySelector("[data-filter-description]");
  if (!dataNode || !resultsNode || typeof readingLibrary === "undefined") {
    return;
  }

  let data;
  try {
    data = JSON.parse(dataNode.textContent || "{}");
  } catch (err) {
    // Leave the static archive available when enhancement fails.
    return;
  }

  const entries = Array.isArray(data.entries) ? data.entries : [];
  const monthsByNumber = new Map((data.months || []).map((m) => [m.number, m.name]));
  let searchIndex = null;
  let searchPromise = null;

  function normalizeSearch(text) {
    return text.normalize("NFKC")
      .toLowerCase()
      .replace(/[‘’]/g, "'")
      .replace(/[–—]/g, "-")
      .replace(/\s+/g, " ")
      .trim();
  }

  function loadSearchIndex() {
    if (searchIndex || searchPromise) return searchPromise;
    searchStatus.textContent = "Loading search…";
    searchPromise = (async function () {
      try {
        const response = await fetch("../data/search-index.json");
        if (!response.ok) throw new Error("Search index HTTP " + response.status);
        const records = await response.json();
        if (!Array.isArray(records)) throw new Error("Invalid search index");
        const index = new Map(records.map((record) => [record.mmdd, record]));
        const fields = ["title", "verse_ref", "devotional", "kjv", "esv"];
        if (!entries.every((entry) => {
          const record = index.get(entry.mmdd);
          return record && fields.every((field) => typeof record[field] === "string");
        })) {
          throw new Error("Incomplete search index");
        }
        searchIndex = index;
        searchStatus.textContent = "";
        renderResults();
      } catch (err) {
        console.error("Unable to load search index:", err);
        searchStatus.textContent = "Search is unavailable. You can still browse devotions; type again to retry.";
        searchPromise = null;
        renderResults();
      }
    })();
    return searchPromise;
  }

  function searchFields(record) {
    return [
      { label: "Title", text: record.title },
      { label: "Reference", text: record.verse_ref },
      { label: "Devotional", text: record.devotional },
      { label: "KJV", text: record.kjv },
      { label: "ESV", text: record.esv },
    ];
  }

  function matchesSearch(entry, query) {
    if (!query) return true;
    return searchFields(searchIndex.get(entry.mmdd)).some((field) =>
      normalizeSearch(field.text).includes(query),
    );
  }

  function searchSnippet(entry, query) {
    const record = searchIndex.get(entry.mmdd);
    const fields = searchFields(record);
    // Prefer matching passage text; title/reference-only hits get a poem excerpt.
    const field = fields.slice(2).find((item) =>
      normalizeSearch(item.text).includes(query),
    ) || fields[2];
    const text = normalizeSearch(field.text);
    const position = Math.max(0, text.indexOf(query));
    const start = Math.max(0, text.lastIndexOf(" ", Math.max(0, position - 45)) + 1);
    const displayText = field.text.normalize("NFKC").replace(/\s+/g, " ").trim();
    let end = Math.min(displayText.length, start + Math.max(150, query.length));
    if (end < displayText.length) {
      const wordEnd = displayText.lastIndexOf(" ", end);
      if (wordEnd > position + query.length) end = wordEnd;
    }
    const excerpt = (start ? "…" : "") + displayText.slice(start, end)
      + (end < displayText.length ? "…" : "");
    return field.label + ": " + excerpt;
  }

  const heading = document.querySelector(".explore-header h1");
  const originalHeading = heading.textContent;
  const picker = document.querySelector(".collection-picker");
  const monthSelect = document.querySelector(".month-picker");
  const archive = Array.from(resultsNode.children);
  const resume = document.querySelector(".resume-reading");
  const libraryPanel = document.querySelector(".library");
  const libraryStatus = document.getElementById("libraryStatus");
  const keepHistory = document.getElementById("keepHistory");
  const clearHistory = document.getElementById("clearHistory");
  const groups = new Map();
  for (const [facet, records] of [["need", data.needs], ["topic", data.topics]]) {
    for (const group of records) {
      const key = facet + "=" + group.slug;
      const members = entries.filter(entry => entry[facet + "s"].includes(group.slug));
      groups.set(key, { ...group, key, members });
    }
  }
  const byDay = new Map(entries.map(entry => [entry.mmdd, entry]));
  let collection;
  let libraryTab;
  let choosing = false;

  function readLocation() {
    const params = new URLSearchParams(location.search);
    const facet = params.get("topic") ? "topic" : "need";
    const slug = (params.get(facet) || "").split(",")[0].trim();
    libraryTab = location.hash === "#library" ? "bookmarks" :
      location.hash === "#history" ? "recent" : null;
    collection = !libraryTab && slug ? groups.get(facet + "=" + slug) || { retired: slug } : null;
    choosing = !!history.state?.choosing;
    libraryStatus.textContent = "";
    searchInput.value = history.state?.search || "";
    if (searchInput.value) loadSearchIndex();
    renderResults();
  }

  function chooseCollection(key) {
    const params = new URLSearchParams(location.search);
    params.delete("topic");
    params.delete("need");
    if (key) params.set(...key.split("="));
    const url = location.pathname + (params.size ? "?" + params : "");
    history.pushState({ search: searchInput.value, choosing: !key }, "", url);
    readLocation();
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function el(tag, props, children) {
    const node = document.createElement(tag);
    if (props) {
      for (const key in props) {
        if (!Object.prototype.hasOwnProperty.call(props, key)) continue;
        if (key === "class") {
          node.className = props[key];
        } else if (key === "text") {
          node.textContent = props[key];
        } else {
          node.setAttribute(key, props[key]);
        }
      }
    }
    if (children) {
      for (const child of children) {
        if (child) node.appendChild(child);
      }
    }
    return node;
  }

  function renderMessage(text) {
    resultsNode.textContent = "";
    resultsNode.appendChild(el("p", { class: "explore-empty", text: text }));
  }

  function renderRetired() {
    const suggestions = data.legacy[collection.retired];
    const choices = Array.isArray(suggestions) ? suggestions : [];
    retiredFilter.replaceChildren(el("p", {
      text: choices.length
        ? "This collection has changed. Try one of these instead."
        : "This collection isn’t available. Choose another to keep reading.",
    }));
    const links = el("div", { class: "facet-chips" });
    for (const choice of choices) {
      links.append(el("a", {
        class: "facet-chip",
        href: "?" + choice.facet + "=" + choice.slug,
        text: choice.name,
      }));
    }
    retiredFilter.append(links);
    retiredFilter.hidden = false;
    countNode.textContent = "";
    resultsNode.replaceChildren();
  }

  function resultLink(entry, key = "") {
    return el("a", {
      class: "explore-entry",
      href: entry.href + (key ? "#" + key : ""),
    });
  }

  function setCount(count) {
    countNode.textContent = count + (count === 1 ? " devotion" : " devotions");
  }

  function readingRow(entry, key, query = "") {
    const link = resultLink(entry, key);
    const group = groups.get(key);
    const position = group ? group.members.indexOf(entry) + 1 : 0;
    if (group && !libraryTab) {
      link.append(el("span", { class: "reading-number", text: position }));
    }
    const metadata = [entry.verse_ref, entry.display_date];
    if (group && libraryTab) metadata.push(group.name + " · " + position + " of " + group.count);
    const copy = el("span", { class: "reading-copy" }, [
      el("span", { class: "explore-entry-title", text: entry.title }),
      el("span", { class: "reading-reference", text: metadata.join(" · ") }),
      el("span", { class: "explore-entry-snippet", text: query ? searchSnippet(entry, query) : entry.first_line }),
    ]);
    link.append(copy, el("span", { class: "reading-arrow", text: "→", "aria-hidden": "true" }));
    return el("li", {}, [link]);
  }

  function storedReadings(tab) {
    return readingLibrary.list(tab).flatMap(item => {
      const entry = byDay.get(item.day);
      if (!entry) return [];
      const group = groups.get(item.collection);
      return [{ entry, key: group?.members.includes(entry) ? group.key : "" }];
    });
  }

  function showResume() {
    const last = storedReadings("recent").find(item =>
      item.key && (!collection || item.key === collection.key),
    );
    if (!last) return;
    const group = groups.get(last.key);
    const next = group.members[group.members.indexOf(last.entry) + 1];
    if (!next) return;
    resume.textContent = "Continue " + group.name + " → " + next.title;
    resume.href = next.href + "#" + group.key;
    resume.hidden = false;
  }

  function renderLibrary() {
    const recent = libraryTab === "recent";
    const records = storedReadings(libraryTab);
    heading.textContent = "Your library";
    for (const button of libraryPanel.querySelectorAll("[data-library]")) {
      button.setAttribute("aria-pressed", String(button.dataset.library === libraryTab));
    }
    libraryPanel.querySelector(".history-controls").hidden = !recent;
    keepHistory.checked = !readingLibrary.get("paused", false);
    clearHistory.disabled = !records.length;
    setCount(records.length);
    if (!records.length) {
      renderMessage(recent ? "No recent readings." : "Choose Bookmark below a devotion to keep it here.");
      return;
    }
    const list = el("ul", { class: "reading-list" });
    for (const { entry, key } of records) {
      const row = readingRow(entry, key);
      if (!recent) {
        const remove = el("button", {
          class: "remove-bookmark", type: "button", text: "Remove",
          "aria-label": "Remove bookmark for " + entry.display_date,
        });
        remove.addEventListener("click", () => {
          if (!readingLibrary.toggleBookmark(entry.mmdd, key)) {
            libraryStatus.textContent = readingLibrary.unavailable;
            return;
          }
          libraryStatus.textContent = "Removed " + entry.display_date + " from bookmarks.";
          renderLibrary();
          (resultsNode.querySelector("button") || libraryPanel.querySelector("[data-library]")).focus();
        });
        row.append(remove);
      }
      list.append(row);
    }
    resultsNode.replaceChildren(list);
  }

  function renderResults() {
    const query = normalizeSearch(searchInput.value);
    const selected = collection?.key;
    const inLibrary = !!libraryTab;
    const nav = document.querySelector(".site-nav");
    nav.querySelector("[aria-current]")?.removeAttribute("aria-current");
    nav.querySelector(inLibrary ? '[href$="#library"]' : '[href$="explore/"]').setAttribute("aria-current", "page");
    libraryPanel.hidden = !inLibrary;
    document.querySelector(".explore-filters").hidden = inLibrary;
    monthSelect.hidden = inLibrary || !!collection || !!query;
    resume.hidden = true;
    filterDescription.hidden = !selected;
    clearButton.hidden = inLibrary || (!collection && (!query || choosing));
    if (inLibrary) {
      renderLibrary();
      return;
    }

    heading.textContent = collection?.name || originalHeading;
    filterDescription.textContent = collection?.description || "";
    clearButton.textContent = collection ? "Change collection" : "Filter by collection";
    picker.hidden = !!collection || (!!query && !choosing);
    retiredFilter.hidden = true;
    for (const chip of picker.querySelectorAll(".facet-chip")) {
      const key = chip.name + "=" + chip.value;
      chip.setAttribute("aria-pressed", String(key === selected));
    }
    if (collection?.retired) {
      renderRetired();
      return;
    }
    if (!query && !readingLibrary.get("paused", false)) showResume();
    if (query && !searchIndex && searchPromise) {
      countNode.textContent = "";
      resultsNode.replaceChildren();
      return;
    }
    const search = searchIndex ? query : "";
    const members = collection ? collection.members : entries;
    const filtered = members.filter(entry => matchesSearch(entry, search));
    setCount(filtered.length);
    if (!filtered.length) {
      renderMessage("No devotions found. Try another word or change the collection.");
    } else if (!selected && !search) {
      if (resultsNode.firstElementChild !== archive[0]) resultsNode.replaceChildren(...archive);
    } else {
      resultsNode.replaceChildren(el("ol", { class: "reading-list" },
        filtered.map(entry => readingRow(entry, selected, search))));
    }
  }

  // Before this script is ready, the form opens the same collection URL.
  picker.addEventListener("submit", event => {
    event.preventDefault();
    const chip = event.submitter;
    if (chip) chooseCollection(chip.name + "=" + chip.value);
  });
  clearButton.addEventListener("click", () => chooseCollection(null));
  for (const [number, name] of monthsByNumber) {
    monthSelect.add(new Option(name, number));
  }
  monthSelect.addEventListener("change", () => {
    const title = document.querySelector("#month-" + monthSelect.value + " .explore-month-title");
    if (title) {
      title.focus({ preventScroll: true });
      title.scrollIntoView();
    }
    monthSelect.value = "";
  });

  searchInput.closest(".explore-search").hidden = false;
  searchInput.addEventListener("focus", loadSearchIndex);
  searchInput.addEventListener("input", () => {
    choosing = false;
    history.replaceState({ search: searchInput.value }, "");
    loadSearchIndex();
    renderResults();
  });
  libraryPanel.querySelectorAll("[data-library]").forEach(button => {
    button.addEventListener("click", () => {
      libraryStatus.textContent = "";
      location.hash = button.dataset.library === "recent" ? "history" : "library";
    });
  });
  keepHistory.addEventListener("change", () => {
    if (!readingLibrary.set("paused", !keepHistory.checked)) {
      keepHistory.checked = !keepHistory.checked;
      libraryStatus.textContent = readingLibrary.unavailable;
    } else {
      libraryStatus.textContent = keepHistory.checked ? "History on." : "History paused.";
    }
  });
  clearHistory.addEventListener("click", () => {
    if (!window.confirm("Clear your reading history and collection progress on this device?")) return;
    libraryStatus.textContent = readingLibrary.set("recent", []) ? "History cleared." : readingLibrary.unavailable;
    renderLibrary();
  });

  window.addEventListener("popstate", readLocation);
  window.addEventListener("pageshow", event => {
    if (event.persisted) readLocation();
  });
  window.addEventListener("storage", event => {
    if (!event.key || ["treasure.bookmarks", "treasure.recent", "treasure.paused"].includes(event.key)) renderResults();
  });
  heading.tabIndex = -1;
  // Keep an early search in this tab, out of the form and URL.
  if (searchInput.value) history.replaceState({ ...history.state, search: searchInput.value }, "");
  if (document.activeElement === searchInput) loadSearchIndex();
  readLocation();
})();
