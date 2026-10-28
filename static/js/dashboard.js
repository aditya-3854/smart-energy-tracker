let trendChart;
let applianceChart;
const money = value => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 2
}).format(value);

const csrfToken = () => document.querySelector('meta[name="csrf-token"]').content;

async function apiJson(url, options = {}) {
  const headers = { "Accept": "application/json", ...(options.headers || {}) };
  if (options.method === "POST") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = csrfToken();
  }
  const response = await fetch(url, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (response.redirected || response.status === 401) {
    window.location.href = "/login";
    throw new Error("Please log in again.");
  }
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}

async function loadDashboard() {
  const errorBanner = document.getElementById("error-banner");
  try {
    const data = await apiJson("/api/dashboard");
    document.getElementById("monthly-kwh").textContent =
      data.summary.monthly_kwh.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    document.getElementById("bill").textContent =
      data.summary.estimated_bill.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    document.getElementById("appliance-count").textContent = data.summary.appliance_count;
    document.getElementById("daily-average").textContent =
      data.summary.daily_average.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    document.getElementById("monthly-mode").textContent = data.summary.has_readings_this_month
      ? "Based on saved readings this month" : "Based on appliance estimates";
    document.getElementById("tariff-input").value = data.summary.tariff;
    renderBudget(data.summary);
    document.getElementById("trend-mode").textContent = data.trend.mode;
    renderAppliances(data.appliances);
    renderReadings(data.readings);
    await loadDevices();
    populateApplianceSelect(data.appliances);
    renderCharts(data);
    document.getElementById("data-note").textContent = data.data_note;
    errorBanner.classList.add("hidden");
  } catch (error) {
    errorBanner.textContent = error.message || "Something went wrong.";
    errorBanner.classList.remove("hidden");
  }
}

function renderBudget(summary) {
  const bill = Number(summary.estimated_bill || 0);
  const budget = Number(summary.monthly_budget || 2000);
  const percent = Number(summary.budget_used_percent || 0);
  const status = summary.budget_status || "ok";
  document.getElementById("budget-current").textContent = money(bill);
  document.getElementById("budget-target").textContent = money(budget);
  document.getElementById("budget-percent").textContent = `${percent.toFixed(1)}%`;
  document.getElementById("budget-input").value = budget;
  const fill = document.getElementById("budget-progress-fill");
  fill.style.width = `${Math.min(percent, 100)}%`;
  fill.classList.toggle("is-near", status === "near");
  fill.classList.toggle("is-over", status === "over");
  const track = document.getElementById("budget-progress");
  track.setAttribute("aria-valuenow", String(Math.min(Math.round(percent), 100)));
  const badge = document.getElementById("budget-status");
  badge.className = `budget-status ${status}`;
  const alert = document.getElementById("budget-alert");
  if (status === "over") {
    badge.textContent = "Over budget";
    alert.textContent = `Your estimated bill is ${money(bill - budget)} above the monthly budget. Consider reducing usage or reviewing high-consumption appliances.`;
    alert.className = "budget-alert over";
  } else if (status === "near") {
    badge.textContent = "Near limit";
    alert.textContent = `You have used ${percent.toFixed(1)}% of your monthly budget. Only ${money(Math.max(budget - bill, 0))} remains before the target is reached.`;
    alert.className = "budget-alert near";
  } else {
    badge.textContent = "On track";
    alert.textContent = `You are within budget, with approximately ${money(Math.max(budget - bill, 0))} remaining.`;
    alert.className = "budget-alert ok";
  }
}

function renderAppliances(appliances) {
  const tbody = document.getElementById("appliance-rows");
  tbody.replaceChildren();
  if (!appliances.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4; cell.textContent = "No appliances yet.";
    row.appendChild(cell); tbody.appendChild(row); return;
  }
  appliances.slice().sort((a, b) => b.monthly_kwh - a.monthly_kwh).forEach(item => {
    const row = document.createElement("tr");
    [`${item.name}`, `${item.watts} W`, `${item.hours_per_day} h`, `${item.monthly_kwh} kWh`]
      .forEach(value => { const cell = document.createElement("td"); cell.textContent = value; row.appendChild(cell); });
    tbody.appendChild(row);
  });
}

function populateApplianceSelect(appliances) {
  const select = document.getElementById("reading-appliance");
  const current = select.value;
  select.replaceChildren();
  const general = document.createElement("option");
  general.value = ""; general.textContent = "General meter reading"; select.appendChild(general);
  appliances.forEach(item => {
    const option = document.createElement("option");
    option.value = item.id; option.textContent = item.name; select.appendChild(option);
  });
  if ([...select.options].some(option => option.value === current)) select.value = current;
}

function renderReadings(readings) {
  const tbody = document.getElementById("reading-rows");
  tbody.replaceChildren();
  if (!readings.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td"); cell.colSpan = 4;
    cell.textContent = "No usage records yet. Add your first reading using the form.";
    row.appendChild(cell); tbody.appendChild(row); return;
  }
  readings.forEach(item => {
    const row = document.createElement("tr");
    const values = [
      item.recorded_at.slice(0, 10),
      item.source === "manual" ? "Manual" : item.source,
      item.appliance_name,
      `${Number(item.energy_kwh).toFixed(2)} kWh`
    ];
    values.forEach(value => { const cell = document.createElement("td"); cell.textContent = value; row.appendChild(cell); });
    tbody.appendChild(row);
  });
}

function renderCharts(data) {
  if (typeof Chart === "undefined") {
    document.getElementById("data-note").textContent += " Chart library did not load; check your internet connection.";
    return;
  }
  if (trendChart) trendChart.destroy();
  trendChart = new Chart(document.getElementById("trend-chart"), {
    type: "line",
    data: { labels: data.trend.labels, datasets: [{
      label: "Energy (kWh)", data: data.trend.values, borderColor: "#168052",
      backgroundColor: "rgba(22,128,82,.12)", fill: true, tension: .35, pointRadius: 3
    }]},
    options: { responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true, title: { display: true, text: "kWh" }, grid: { color: "#edf1ee" } },
                x: { grid: { display: false } } }
    }
  });

  if (applianceChart) applianceChart.destroy();
  const sorted = data.appliances.slice().sort((a, b) => b.monthly_kwh - a.monthly_kwh);
  applianceChart = new Chart(document.getElementById("appliance-chart"), {
    type: "doughnut",
    data: { labels: sorted.map(item => item.name), datasets: [{
      data: sorted.map(item => item.monthly_kwh),
      backgroundColor: ["#16784b", "#47a879", "#91c9a8", "#d2e8d9", "#e9f4ed", "#aab8af"],
      borderWidth: 2, borderColor: "#ffffff"
    }]},
    options: { responsive: true, maintainAspectRatio: false,
      plugins: { legend: { position: "bottom", labels: { boxWidth: 10, usePointStyle: true } } }
    }
  });
}

async function loadDevices() {
  const container = document.getElementById("device-list");
  try {
    const result = await apiJson("/api/devices");
    container.replaceChildren();
    if (!result.devices.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No hardware registered yet. Register a placeholder now; connect a real meter later.";
      container.appendChild(p);
      return;
    }
    result.devices.forEach(device => {
      const card = document.createElement("div");
      card.className = "device-card";
      const info = document.createElement("div");
      const title = document.createElement("strong"); title.textContent = device.name;
      const meta = document.createElement("p"); meta.className = "muted small";
      meta.textContent = `${device.id} · ${device.phase_type} · ${device.device_type}`;
      const status = document.createElement("span"); status.className = "device-state";
      status.textContent = device.last_seen ? `Last data: ${device.last_seen} UTC` : "Waiting for first reading";
      info.append(title, meta, status); card.appendChild(info); container.appendChild(card);
    });
  } catch (error) { container.textContent = error.message; }
}

document.getElementById("device-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("device-message");
  try {
    const result = await apiJson("/api/devices", { method: "POST", body: JSON.stringify({
      name: form.elements.name.value,
      device_type: form.elements.device_type.value,
      phase_type: form.elements.phase_type.value
    })});
    document.getElementById("device-token-value").textContent = result.device_token;
    document.getElementById("device-token-box").classList.remove("hidden");
    message.textContent = `Registered ${result.device.name} (${result.device.id}).`;
    form.reset();
    await loadDevices();
  } catch (error) { message.textContent = error.message; }
});

document.getElementById("copy-device-token").addEventListener("click", async () => {
  const token = document.getElementById("device-token-value").textContent;
  try {
    await navigator.clipboard.writeText(token);
    document.getElementById("device-message").textContent = "Token copied. Store it securely on the device.";
  } catch (_error) {
    document.getElementById("device-message").textContent = "Copy the token manually from the box.";
  }
});

document.getElementById("appliance-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("appliance-message");
  const formData = new FormData(form);
  try {
    await apiJson("/api/appliances", { method: "POST", body: JSON.stringify({
      name: formData.get("name"), watts: formData.get("watts"),
      hours_per_day: formData.get("hours_per_day"), days_per_month: formData.get("days_per_month")
    })});
    form.reset(); form.elements.days_per_month.value = 30;
    message.textContent = "Appliance added.";
    await loadDashboard();
  } catch (error) { message.textContent = error.message; }
});

document.getElementById("tariff-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("tariff-message");
  try {
    const result = await apiJson("/api/settings/tariff", { method: "POST", body: JSON.stringify({
      tariff_per_kwh: form.elements.tariff_per_kwh.value
    })});
    message.textContent = `Tariff saved: ${money(result.tariff_per_kwh)} per kWh.`;
    await loadDashboard();
  } catch (error) { message.textContent = error.message; }
});

document.getElementById("budget-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("budget-message");
  try {
    const result = await apiJson("/api/settings/budget", { method: "POST", body: JSON.stringify({
      monthly_budget: form.elements.monthly_budget.value
    })});
    message.textContent = `Monthly budget saved: ${money(result.monthly_budget)}.`;
    await loadDashboard();
  } catch (error) { message.textContent = error.message; }
});

document.getElementById("reading-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const message = document.getElementById("reading-message");
  const formData = new FormData(form);
  try {
    const result = await apiJson("/api/readings", { method: "POST", body: JSON.stringify({
      appliance_id: formData.get("appliance_id"),
      energy_kwh: formData.get("energy_kwh"),
      recorded_date: formData.get("recorded_date")
    })});
    message.textContent = result.message;
    form.elements.energy_kwh.value = "";
    await loadDashboard();
  } catch (error) { message.textContent = error.message; }
});

document.getElementById("reading-date").value = new Date().toLocaleDateString("en-CA");
loadDashboard();


// Historical date-range report and CSV export.
function reportQuery() {
  const start = document.getElementById("report-start").value;
  const end = document.getElementById("report-end").value;
  if (!start || !end) throw new Error("Please select both dates.");
  if (end < start) throw new Error("End date must be on or after the start date.");
  return new URLSearchParams({ start, end }).toString();
}

async function generateReport() {
  const message = document.getElementById("report-message");
  const tbody = document.getElementById("report-rows");
  try {
    const query = reportQuery();
    message.textContent = "Loading report…";
    const report = await apiJson(`/api/reports/daily?${query}`);
    document.getElementById("report-total").textContent = `${report.total_kwh.toFixed(3)} kWh`;
    document.getElementById("report-cost").textContent = money(report.estimated_cost);
    document.getElementById("report-tariff").textContent = `${money(report.tariff)}/kWh`;
    document.getElementById("report-summary").classList.remove("hidden");
    tbody.replaceChildren();
    report.days.forEach(day => {
      const tr = document.createElement("tr");
      [
        day.date,
        `${Number(day.energy_kwh).toFixed(3)} kWh`,
        String(day.reading_count),
        money(day.energy_kwh * report.tariff)
      ].forEach(value => {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    message.textContent = report.note;
  } catch (error) {
    message.textContent = error.message || "Could not load report.";
  }
}

document.getElementById("report-form").addEventListener("submit", event => {
  event.preventDefault();
  generateReport();
});

document.getElementById("export-csv").addEventListener("click", () => {
  try {
    const query = reportQuery();
    window.location.href = `/reports/daily.csv?${query}`;
  } catch (error) {
    document.getElementById("report-message").textContent = error.message;
  }
});

const todayISO = new Date().toLocaleDateString("en-CA");
const weekAgo = new Date();
weekAgo.setDate(weekAgo.getDate() - 6);
document.getElementById("report-end").value = todayISO;
document.getElementById("report-start").value = weekAgo.toLocaleDateString("en-CA");
