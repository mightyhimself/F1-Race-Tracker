document.addEventListener("DOMContentLoaded", function () {
  const form = document.getElementById("session-selector-form");
  const yearPills = document.querySelectorAll(".year-pill");
  const yearBadge = document.getElementById("selected-year-badge");
  const gpSelect = document.getElementById("gp-select");
  const weekendMeta = document.getElementById("weekend-meta");
  const sessionChips = document.getElementById("session-chips");
  const errorBox = document.getElementById("selector-error");
  const raceMapBtn = document.getElementById("console-btn-race-map");
  const h2hBtn = document.getElementById("console-btn-h2h");

  const raceSessions = ["R", "S"];

  const activePill = document.querySelector(".year-pill.active") || yearPills[0];
  let selectedYear = activePill ? activePill.dataset.year : "";
  let selectedGp = "";
  let selectedSession = "";
  let eventsData = [];

  let preselectedGp = form.dataset.preselectedGp || "";
  let preselectedSession = form.dataset.preselectedSession || "";

  function showError(message) {
    errorBox.textContent = message;
    errorBox.classList.remove("d-none");
  }

  function clearError() {
    errorBox.textContent = "";
    errorBox.classList.add("d-none");
  }

  function updateLinks() {
    const ready = selectedYear !== "" && selectedGp !== "" && selectedSession !== "";
    const isRace = ready && raceSessions.includes(selectedSession.toUpperCase());
    const query = ready
      ? `?year=${encodeURIComponent(selectedYear)}&gp=${encodeURIComponent(selectedGp)}&session=${encodeURIComponent(selectedSession)}`
      : "";

    const links = document.querySelectorAll(".console-link, .nav-analysis-link");
    links.forEach(link => {
      const baseUrl = link.dataset.baseUrl;
      if (!baseUrl) return;

      const raceOnly = link.dataset.raceOnly === "true";
      const enabled = raceOnly ? isRace : ready;

      if (enabled) {
        link.href = baseUrl + query;
        link.classList.remove("disabled");
        if (raceOnly) {
          link.removeAttribute("title");
        }
      } else {
        link.href = "#";
        link.classList.add("disabled");
        if (raceOnly && ready) {
          link.setAttribute("title", "Available for Race & Sprint sessions");
        } else {
          link.removeAttribute("title");
        }
      }
    });

    if (ready && !isRace) {
      raceMapBtn.classList.add("d-none");
      h2hBtn.classList.remove("btn-console", "fw-semibold");
      h2hBtn.classList.add("btn-f1", "fw-bold");
      h2hBtn.innerHTML = "Head-to-Head Comparisons &rarr;";
    } else {
      raceMapBtn.classList.remove("d-none");
      h2hBtn.classList.remove("btn-f1", "fw-bold");
      h2hBtn.classList.add("btn-console", "fw-semibold");
      h2hBtn.textContent = "Head-to-Head Comparisons";
    }
  }

  function updateWeekendMeta() {
    const ev = eventsData.find(item => item.name === selectedGp);
    if (!ev) {
      weekendMeta.innerHTML = '<span class="text-muted">No weekend details available.</span>';
      return;
    }

    const roundText = "R" + String(ev.round).padStart(2, "0");
    let place = ev.country || ev.location || "";
    if (ev.location && ev.country) {
      place = ev.location + ", " + ev.country;
    }

    weekendMeta.innerHTML = "";

    const roundBadge = document.createElement("span");
    roundBadge.className = "badge bg-danger-subtle text-danger-emphasis border border-danger border-opacity-50";
    roundBadge.textContent = roundText;
    weekendMeta.appendChild(roundBadge);

    const placeSpan = document.createElement("span");
    placeSpan.className = "text-light";
    placeSpan.textContent = place;
    weekendMeta.appendChild(placeSpan);

    if (ev.date) {
      const dot = document.createElement("span");
      dot.className = "text-muted";
      dot.textContent = "·";
      weekendMeta.appendChild(dot);

      const dateSpan = document.createElement("span");
      dateSpan.textContent = ev.date;
      weekendMeta.appendChild(dateSpan);
    }
  }

  function renderSessionChips(sessions) {
    sessionChips.innerHTML = "";
    selectedSession = "";

    if (!sessions || sessions.length === 0) {
      sessionChips.innerHTML = '<span class="text-muted small">No completed sessions found.</span>';
      updateLinks();
      return;
    }

    let defaultCode = sessions[sessions.length - 1].code;
    if (preselectedSession && sessions.some(s => s.code === preselectedSession)) {
      defaultCode = preselectedSession;
    } else if (sessions.some(s => s.code === "R")) {
      defaultCode = "R";
    }
    preselectedSession = "";

    sessions.forEach(s => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "session-chip";

      const codeSpan = document.createElement("span");
      codeSpan.className = "chip-code";
      codeSpan.textContent = s.code;

      const nameSpan = document.createElement("span");
      nameSpan.textContent = s.name;

      btn.appendChild(codeSpan);
      btn.appendChild(nameSpan);

      if (s.code === defaultCode) {
        btn.classList.add("active");
        selectedSession = s.code;
      }

      btn.addEventListener("click", function () {
        sessionChips.querySelectorAll(".session-chip").forEach(c => c.classList.remove("active"));
        btn.classList.add("active");
        selectedSession = s.code;
        updateLinks();
      });

      sessionChips.appendChild(btn);
    });

    updateLinks();
  }

  async function loadSessions(year, gpName) {
    clearError();
    selectedSession = "";
    sessionChips.innerHTML = '<span class="text-muted small">Loading sessions...</span>';
    updateLinks();

    if (!gpName) {
      sessionChips.innerHTML = '<span class="text-muted small">Choose a Grand Prix to view sessions...</span>';
      return;
    }

    try {
      const url = `/api/sessions?year=${encodeURIComponent(year)}&gp=${encodeURIComponent(gpName)}`;
      const response = await fetch(url);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Unable to load sessions for this event.");
      }

      renderSessionChips(data.sessions || []);
    } catch (err) {
      sessionChips.innerHTML = '<span class="text-danger small">Failed to load sessions.</span>';
      showError(err.message);
      updateLinks();
    }
  }

  async function loadEvents(year) {
    clearError();
    selectedYear = String(year);
    yearBadge.textContent = selectedYear + " Season";

    selectedGp = "";
    selectedSession = "";
    eventsData = [];

    gpSelect.innerHTML = '<option value="">Loading Grands Prix...</option>';
    gpSelect.disabled = true;
    weekendMeta.innerHTML = '<span class="text-muted">Loading schedule...</span>';
    sessionChips.innerHTML = '<span class="text-muted small">Choose a Grand Prix to view sessions...</span>';
    updateLinks();

    try {
      const response = await fetch(`/api/events?year=${encodeURIComponent(year)}`);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Unable to load events for this season.");
      }

      eventsData = data.events || [];
      gpSelect.innerHTML = "";

      if (eventsData.length === 0) {
        gpSelect.innerHTML = '<option value="">No completed events found</option>';
        weekendMeta.innerHTML = `<span class="text-muted">No completed events yet for ${selectedYear}.</span>`;
        return;
      }

      eventsData.forEach(ev => {
        const option = document.createElement("option");
        option.value = ev.name;
        option.textContent = `R${String(ev.round).padStart(2, "0")} — ${ev.name} (${ev.country})`;
        gpSelect.appendChild(option);
      });

      gpSelect.disabled = false;

      if (preselectedGp && eventsData.some(ev => ev.name === preselectedGp)) {
        gpSelect.value = preselectedGp;
      } else {
        gpSelect.value = eventsData[eventsData.length - 1].name;
      }
      preselectedGp = "";

      selectedGp = gpSelect.value;
      updateWeekendMeta();
      await loadSessions(selectedYear, selectedGp);
    } catch (err) {
      gpSelect.innerHTML = '<option value="">Failed to load events</option>';
      weekendMeta.innerHTML = '<span class="text-danger">Schedule unavailable.</span>';
      showError(err.message);
      updateLinks();
    }
  }

  yearPills.forEach(pill => {
    pill.addEventListener("click", function () {
      if (pill.classList.contains("active")) return;
      yearPills.forEach(p => p.classList.remove("active"));
      pill.classList.add("active");
      loadEvents(pill.dataset.year);
    });
  });

  gpSelect.addEventListener("change", function () {
    selectedGp = gpSelect.value;
    updateWeekendMeta();
    loadSessions(selectedYear, selectedGp);
  });

  document.querySelectorAll(".console-link, .nav-analysis-link").forEach(link => {
    link.addEventListener("click", function (event) {
      if (link.classList.contains("disabled") || link.getAttribute("href") === "#") {
        event.preventDefault();
      }
    });
  });

  if (selectedYear) {
    loadEvents(selectedYear);
  }
});
