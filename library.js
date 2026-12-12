// Only date keys and collection identifiers are stored. Titles and links always
// come from the current edition, even after an editorial change.
const readingLibrary = (() => {
  const prefix = "treasure.";
  const unavailable = "This browser couldn’t save your changes. Allow site storage to keep them.";

  function get(key, fallback) {
    try {
      return JSON.parse(localStorage.getItem(prefix + key)) ?? fallback;
    } catch {
      return fallback;
    }
  }

  function set(key, value) {
    try {
      localStorage.setItem(prefix + key, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  }

  function list(key) {
    const items = get(key, []);
    return Array.isArray(items) ? items.filter(item => /^\d{4}$/.test(item?.day)) : [];
  }

  function remember(day, collection) {
    if (get("paused", false)) return;
    const history = list("recent").filter(item => item.day !== day || item.collection !== collection);
    set("recent", [{ day, collection }, ...history.slice(0, 29)]);
  }

  function toggleBookmark(day, collection) {
    const items = list("bookmarks");
    const others = items.filter(item => item.day !== day);
    return set("bookmarks", others.length === items.length ? [{ day, collection }, ...items] : others);
  }

  return { get, set, list, remember, toggleBookmark, unavailable };
})();
