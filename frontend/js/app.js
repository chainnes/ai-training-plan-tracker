const API_BASE = window.TRAINING_API_BASE || "";

const state = {
  view: "today",
  dashboard: null,
};

function $(selector, root = document) {
  return root.querySelector(selector);
}

function $all(selector, root = document) {
  return [...root.querySelectorAll(selector)];
}

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

function showBanner(message) {
  const banner = $("#banner");
  banner.textContent = message;
  banner.classList.toggle("hidden", !message);
}

function setView(view) {
  state.view = view;
  $all(".view").forEach((section) => section.classList.toggle("is-active", section.id === `view-${view}`));
  $all(".nav-btn").forEach((button) => button.classList.toggle("is-active", button.dataset.view === view));
}

function formatDate(iso) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function workoutMeta(workout) {
  if (workout.workout_type === "rest" || workout.intensity === "rest") return "Rest day";
  const bits = [`${workout.duration_min} min`, workout.intensity, workout.workout_type];
  if (workout.distance_km) bits.push(`${workout.distance_km} km`);
  if (workout.elevation_m) bits.push(`${workout.elevation_m} m`);
  return bits.join(" · ");
}

function workoutActions(workout) {
  if (!workout || workout.workout_type === "rest" || workout.intensity === "rest") return "";
  if (workout.status === "completed") {
    const log = workout.log;
    return `<p class="muted">Logged ${log?.actual_duration_min ?? workout.duration_min} min${
      log?.rpe ? ` · RPE ${log.rpe}` : ""
    }${log?.notes ? ` · ${escapeHtml(log.notes)}` : ""}</p>`;
  }
  return `
    <div class="row">
      <button class="btn" type="button" data-complete="${workout.id}">Log complete</button>
      <button class="btn secondary" type="button" data-miss="${workout.id}">Mark missed</button>
    </div>
  `;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderToday() {
  const data = state.dashboard;
  if (!data) return;
  const workout = data.today_workout;
  $("#today-date").textContent = formatDate(data.today);
  $("#today-heading").textContent = data.plan ? data.plan.name : "No active plan";
  $("#today-copy").textContent = data.plan ? data.plan.goal : "Activate a plan to begin.";
  $("#today-pills").innerHTML = [
    `${data.week_stats.completed} done`,
    `${data.week_stats.missed} missed`,
    `${data.week_stats.remaining} left`,
    data.coach_mode === "llm" ? "LLM coach" : "Offline coach",
  ]
    .map((label) => `<span class="pill">${label}</span>`)
    .join("");

  const checkin = data.latest_checkin;
  $("#readiness-score").textContent = checkin ? `${checkin.readiness_score}` : "—";
  $("#readiness-copy").textContent = checkin
    ? `Soreness ${checkin.soreness}/10 · fatigue ${checkin.fatigue}/10 · sleep ${checkin.sleep_hours} h`
    : "Log a check-in to adapt the plan.";

  const total = data.week_stats.completed + data.week_stats.missed + data.week_stats.remaining;
  const pct = total ? Math.round((data.week_stats.completed / total) * 100) : 0;
  $("#week-meter").style.width = `${pct}%`;
  $("#week-stats-copy").textContent = `${data.week_stats.completed_minutes} of ${data.week_stats.planned_minutes} planned minutes logged.`;

  if (!workout) {
    $("#today-workout").innerHTML = "<p class='muted'>No workout is scheduled today.</p>";
  } else {
    $("#today-workout").innerHTML = `
      <p><strong>${escapeHtml(workout.title)}</strong></p>
      <p class="muted">${workoutMeta(workout)}</p>
      <p>${escapeHtml(workout.description)}</p>
      ${workout.adapted ? `<p class="adapted-note">${escapeHtml(workout.adaptation_reason || "Adjusted by the coach.")}</p>` : ""}
      <p class="status ${workout.status}">${workout.status}</p>
      ${workoutActions(workout)}
    `;
  }

  const adaptations = data.recent_adaptations || [];
  $("#adaptation-list").innerHTML = adaptations.length
    ? adaptations.map((item) => `<li>${escapeHtml(item.summary)}</li>`).join("")
    : "<li class='muted'>No adjustments yet.</li>";
}

function renderWeek() {
  const data = state.dashboard;
  if (!data) return;
  $("#week-range").textContent = `${formatDate(data.week_start)} – ${formatDate(data.week_end)}`;
  $("#week-grid").innerHTML = data.week
    .map(
      (workout) => `
      <article class="card day-card">
        <header>
          <strong>${formatDate(workout.scheduled_date)}</strong>
          <span class="status ${workout.status}">${workout.status}</span>
        </header>
        <div>${escapeHtml(workout.title)}</div>
        <p class="muted">${workoutMeta(workout)}</p>
        ${workout.adapted ? `<p class="adapted-note">Adapted</p>` : ""}
        ${workoutActions(workout)}
      </article>
    `
    )
    .join("");
}

async function renderPlans() {
  const [{ plans }, { logs }] = await Promise.all([api("/api/plans"), api("/api/logs")]);
  $("#plans-list").innerHTML = plans
    .map(
      (plan) => `
      <article class="card">
        <p class="eyebrow">${escapeHtml(plan.sport)} · ${escapeHtml(plan.status)}</p>
        <h3>${escapeHtml(plan.name)}</h3>
        <p>${escapeHtml(plan.goal)}</p>
        <p class="muted">${plan.completed_count || 0} of ${plan.workout_count || 0} sessions complete · ${plan.weeks} weeks</p>
        ${
          plan.status === "active"
            ? "<p class='pill'>Active plan</p>"
            : `<button class="btn" type="button" data-activate="${plan.id}">Activate plan</button>`
        }
      </article>
    `
    )
    .join("");
  $("#logs-body").innerHTML = logs.length
    ? logs
        .map(
          (log) => `
        <tr>
          <td>${escapeHtml(log.scheduled_date)}</td>
          <td>${escapeHtml(log.title)}</td>
          <td>${log.actual_duration_min ?? "—"} min</td>
          <td>${log.rpe ?? "—"}</td>
          <td>${escapeHtml(log.notes || "")}</td>
        </tr>
      `
        )
        .join("")
    : "<tr><td colspan='5'>No logs yet.</td></tr>";
}

function fillCheckinForm(checkin) {
  if (!checkin) return;
  const form = $("#checkin-form");
  form.sleep_hours.value = checkin.sleep_hours;
  form.sleep_quality.value = checkin.sleep_quality;
  form.soreness.value = checkin.soreness;
  form.fatigue.value = checkin.fatigue;
  form.energy.value = checkin.energy;
  form.mood.value = checkin.mood;
  ["sleep_quality", "soreness", "fatigue", "energy", "mood"].forEach((name) => {
    const label = document.querySelector(`.range-value[data-for="${name}"]`);
    if (label) label.textContent = form[name].value;
  });
}

async function renderCheckins() {
  const { checkins } = await api("/api/checkins");
  fillCheckinForm(state.dashboard?.today_checkin || checkins[0]);
  $("#checkin-list").innerHTML = checkins
    .map(
      (item) => `
      <li>
        <strong>${escapeHtml(item.checkin_date)}</strong> · readiness ${item.readiness_score}/100
        <div class="muted">Soreness ${item.soreness} · fatigue ${item.fatigue} · energy ${item.energy} · sleep ${item.sleep_hours} h</div>
        <div>${escapeHtml(item.notes || "")}</div>
      </li>
    `
    )
    .join("");
}

async function renderCoach() {
  const { messages, mode } = await api("/api/coach/messages");
  $("#coach-mode-copy").textContent =
    mode === "llm"
      ? "Language model coach is configured. If the model is unreachable, the offline rules take over."
      : "Offline rule-based coach is active. Add a local LLM or API key in Settings if you want generated replies.";
  $("#chat-log").innerHTML = messages
    .map((item) => `<div class="bubble ${item.role}">${escapeHtml(item.content)}</div>`)
    .join("");
  $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
}

async function renderSettings() {
  const settings = await api("/api/settings");
  const form = $("#settings-form");
  form.llm_base_url.value = settings.llm_base_url || "";
  form.llm_model.value = settings.llm_model || "";
  $("#settings-status").textContent = settings.llm_api_key_set
    ? `API key saved (${settings.llm_api_key_masked}). Coach mode: ${settings.coach_mode}.`
    : `No API key saved. Coach mode: ${settings.coach_mode}.`;
}

async function refreshDashboard() {
  state.dashboard = await api("/api/dashboard");
  renderToday();
  renderWeek();
}

async function refreshAll() {
  await refreshDashboard();
  if (state.view === "plans") await renderPlans();
  if (state.view === "checkin") await renderCheckins();
  if (state.view === "coach") await renderCoach();
  if (state.view === "settings") await renderSettings();
}

function openLogDialog(workoutId) {
  const workout = (state.dashboard?.week || []).find((item) => item.id === Number(workoutId)) || state.dashboard?.today_workout;
  if (!workout) return;
  const dialog = $("#log-dialog");
  const form = $("#log-form");
  $("#log-title").textContent = workout.title;
  form.workout_id.value = workout.id;
  form.actual_duration_min.value = workout.duration_min || 30;
  form.actual_distance_km.value = workout.distance_km ?? "";
  form.actual_elevation_m.value = workout.elevation_m ?? "";
  form.notes.value = "";
  dialog.showModal();
}

function bindEvents() {
  $all(".nav-btn").forEach((button) => {
    button.addEventListener("click", async () => {
      setView(button.dataset.view);
      showBanner("");
      await refreshAll();
    });
  });
  $all("[data-view-jump]").forEach((button) => {
    button.addEventListener("click", async () => {
      setView(button.dataset.viewJump);
      showBanner("");
      await refreshAll();
    });
  });

  $("#theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("trail-desk-theme", next);
  });

  document.body.addEventListener("click", async (event) => {
    const complete = event.target.closest("[data-complete]");
    const miss = event.target.closest("[data-miss]");
    const activate = event.target.closest("[data-activate]");
    const prompt = event.target.closest("[data-prompt]");
    try {
      if (complete) openLogDialog(complete.dataset.complete);
      if (miss) {
        await api(`/api/workouts/${miss.dataset.miss}/miss`, { method: "POST" });
        showBanner("Session marked missed. Upcoming workouts were reviewed.");
        await refreshAll();
      }
      if (activate) {
        await api(`/api/plans/${activate.dataset.activate}/activate`, { method: "POST" });
        showBanner("Plan activated.");
        await refreshAll();
      }
      if (prompt) {
        $("#coach-input").value = prompt.dataset.prompt;
        $("#coach-form").requestSubmit();
      }
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#adapt-now").addEventListener("click", async () => {
    try {
      const result = await api("/api/adapt", { method: "POST" });
      showBanner(result.adaptations.length ? "Upcoming workouts were adapted." : "No new adaptations were needed.");
      await refreshAll();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#checkin-form").addEventListener("input", (event) => {
    if (event.target.matches("input[type=range]")) {
      const label = document.querySelector(`.range-value[data-for="${event.target.name}"]`);
      if (label) label.textContent = event.target.value;
    }
  });

  $("#checkin-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = {
      sleep_hours: Number(form.sleep_hours.value),
      sleep_quality: Number(form.sleep_quality.value),
      soreness: Number(form.soreness.value),
      fatigue: Number(form.fatigue.value),
      energy: Number(form.energy.value),
      mood: Number(form.mood.value),
      notes: form.notes.value,
    };
    try {
      const result = await api("/api/checkins", { method: "POST", body: JSON.stringify(payload) });
      showBanner(
        result.adaptations.length
          ? `Check-in saved. Readiness ${result.checkin.readiness_score}/100. Plan updated.`
          : `Check-in saved. Readiness ${result.checkin.readiness_score}/100.`
      );
      await refreshAll();
      await renderCheckins();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#coach-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#coach-input");
    const message = input.value.trim();
    if (!message) return;
    try {
      await api("/api/coach/chat", { method: "POST", body: JSON.stringify({ message }) });
      input.value = "";
      await renderCoach();
      await refreshDashboard();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = {
      llm_base_url: form.llm_base_url.value,
      llm_model: form.llm_model.value,
    };
    if (form.llm_api_key.value.trim()) payload.llm_api_key = form.llm_api_key.value.trim();
    try {
      await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
      form.llm_api_key.value = "";
      showBanner("Coach settings saved.");
      await renderSettings();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#clear-key").addEventListener("click", async () => {
    try {
      await api("/api/settings", { method: "PUT", body: JSON.stringify({ clear_api_key: true }) });
      showBanner("API key cleared. Offline coach is active.");
      await renderSettings();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#reset-data").addEventListener("click", async () => {
    try {
      await api("/api/reset", { method: "POST" });
      showBanner("Sample data restored.");
      await refreshAll();
    } catch (error) {
      showBanner(error.message);
    }
  });

  $("#log-form").addEventListener("submit", async (event) => {
    const submitter = event.submitter;
    if (submitter && submitter.value === "cancel") return;
    event.preventDefault();
    const form = event.currentTarget;
    const payload = {
      actual_duration_min: Number(form.actual_duration_min.value),
      actual_distance_km: form.actual_distance_km.value === "" ? null : Number(form.actual_distance_km.value),
      actual_elevation_m: form.actual_elevation_m.value === "" ? null : Number(form.actual_elevation_m.value),
      rpe: Number(form.rpe.value),
      notes: form.notes.value,
    };
    try {
      await api(`/api/workouts/${form.workout_id.value}/complete`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      $("#log-dialog").close();
      showBanner("Workout logged.");
      await refreshAll();
    } catch (error) {
      showBanner(error.message);
    }
  });
}

function initTheme() {
  const stored = localStorage.getItem("trail-desk-theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = stored || (prefersDark ? "dark" : "light");
}

async function init() {
  initTheme();
  bindEvents();
  try {
    await refreshAll();
    await renderCheckins();
    await renderCoach();
  } catch (error) {
    showBanner(`Could not reach the training API. ${error.message}`);
  }
}

init();
