(() => {
    "use strict";

    const home = document.getElementById("devotionalContent");
    const picker = document.getElementById("datePicker");
    const displayDate = document.getElementById("currentDisplayDate");
    const status = document.getElementById("dateJumpStatus") || document.querySelector(".reader-status");
    let nearby = {};
    try {
        nearby = JSON.parse(document.getElementById("nearby-readings").textContent);
    } catch {
        // An older cached home page can still use the full archive.
    }
    const today = new Date();
    let year = today.getFullYear();
    let displayedYear = year;
    let requestedDay = home.dataset.entryMmdd;
    let selection = 0;
    let archive;

    function dayKey(date) {
        return String((date.getMonth() + 1) * 100 + date.getDate()).padStart(4, "0");
    }

    function pickerValue(day) {
        // The devotional always has February 29, even in a non-leap year.
        const pickerYear = day === "0229" && new Date(year, 1, 29).getMonth() !== 1 ? 2024 : year;
        return String(pickerYear).padStart(4, "0") + "-" + day.slice(0, 2) + "-" + day.slice(2);
    }

    async function fetchData(name) {
        const response = await fetch("data/" + name + ".json");
        if (!response.ok) throw new Error("Could not load " + name);
        return response.json();
    }

    function readingFor(entries, day) {
        const entry = entries.find(item => item.mmdd === day);
        const required = ["title", "display_date", "verse_ref", "bible_verse", "poem"];
        if (!entry || !required.every(field => typeof entry[field] === "string" && entry[field])) {
            throw new Error("Reading unavailable");
        }
        return entry;
    }

    // Reuse Explore's download for dates outside the embedded readings.
    async function loadReading(day) {
        archive ??= fetchData("search-index").then(records => records.map(record => ({
            ...record, bible_verse: record.kjv, poem: record.devotional,
        })));
        const pending = archive;
        try {
            return readingFor(await pending, day);
        } catch {
            // Keep KJV navigation available and retry the index on the next jump.
            if (archive === pending) archive = null;
            const [entries, routes] = await Promise.all([
                fetchData("entries"),
                fetchData("routes").catch(() => ({})),
            ]);
            return { ...readingFor(entries, day), href: routes[day] };
        }
    }

    function display(entry) {
        const { esv, href } = entry;
        document.getElementById("entryTitle").textContent = entry.title;
        document.getElementById("entryDisplayDate").textContent = entry.display_date;
        document.getElementById("entryVerseRef").textContent = entry.verse_ref;
        document.getElementById("entryDevotional").textContent = entry.bible_verse;
        document.getElementById("entryEsv").textContent = esv || "";
        document.getElementById("esvBlock").classList.toggle("hidden", !esv);
        const lines = entry.poem.split(/\r?\n/).map(text => {
            const line = document.createElement("div");
            line.className = text.trim() ? "poem-line" : "poem-line poem-line--blank";
            line.textContent = text;
            return line;
        });
        document.getElementById("entryPoem").replaceChildren(...lines);
        const link = document.getElementById("devotionLink");
        document.getElementById("devotionLinkArea").hidden = !href;
        if (href) {
            link.href = href;
            link.dataset.linkTitle = "The Believer's Daily Treasure — " + entry.display_date + ": " + entry.title;
        } else {
            link.removeAttribute("href");
        }
        home.dataset.entryMmdd = entry.mmdd;
    }

    async function selectDay(day) {
        const request = ++selection;
        requestedDay = day;
        status.textContent = "";
        if (day !== home.dataset.entryMmdd) {
            home.setAttribute("aria-busy", "true");
            if (!nearby[day]) displayDate.textContent = "Loading…";
            try {
                const entry = nearby[day] || await loadReading(day);
                if (request !== selection) return;
                display(entry);
            } catch {
                if (request !== selection) return;
                requestedDay = home.dataset.entryMmdd;
                year = displayedYear;
                status.textContent = "Couldn’t load that reading. Choose the date again to retry.";
            }
        }
        displayDate.textContent = document.getElementById("entryDisplayDate").textContent;
        displayedYear = year;
        home.removeAttribute("aria-busy");
        picker.value = pickerValue(requestedDay);
        home.dispatchEvent(new Event("readingchange"));
    }

    function move(direction) {
        // Use the leap-year calendar for all 366 readings and year-end wraparound.
        const month = Number(requestedDay.slice(0, 2));
        const day = Number(requestedDay.slice(2));
        const adjacent = new Date(2024, month - 1, day + direction);
        year += adjacent.getFullYear() - 2024;
        selectDay(dayKey(adjacent));
    }

    document.getElementById("prevDayBtn").addEventListener("click", () => move(-1));
    document.getElementById("nextDayBtn").addEventListener("click", () => move(1));
    picker.addEventListener("change", () => {
        if (!picker.value) return;
        const [selectedYear, month, day] = picker.value.split("-");
        year = Number(selectedYear);
        selectDay(month + day);
    });
    picker.addEventListener("click", event => event.stopPropagation());
    document.getElementById("datePickerWrap").addEventListener("click", () => {
        if (typeof picker.showPicker === "function") picker.showPicker();
        else picker.focus();
    });

    home.querySelector(".entry-controls").hidden = false;
    selectDay(dayKey(today));
})();
