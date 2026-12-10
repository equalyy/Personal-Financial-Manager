const data = JSON.parse(document.getElementById("chart-data").textContent);
const money = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB" });
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const font = { family: "'IBM Plex Mono', monospace", size: 10 };
const flow = document.getElementById("cashflow");
const spending = document.getElementById("spending");
const shades = ["#eeeeee", "#a9a9a9", "#727272", "#474747", "#c5c5c5", "#888888"];
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

if (flow && window.Chart) {
  new Chart(flow, {
    type: "line",
    data: {
      labels: data.days,
      datasets: [
        { label: "Доходы", data: data.income, borderColor: "#eee" },
        { label: "Расходы", data: data.expense, borderColor: "#999", borderDash: [4, 4] }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: !reduceMotion,
      elements: { line: { borderWidth: 2, stepped: "before" }, point: { radius: 0, hoverRadius: 4 } },
      interaction: { intersect: false, mode: "index" },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: "#999", font, maxTicksLimit: 8, maxRotation: 0 }
        },
        y: {
          beginAtZero: true,
          grid: { color: "#262626" },
          border: { display: false },
          ticks: {
            color: "#999",
            font,
            maxTicksLimit: 5,
            callback: value => value >= 100000 ? number.format(value / 100000) + " тыс. ₽" : number.format(value / 100) + " ₽"
          }
        }
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: {
          title: items => "День " + items[0].label,
          label: item => item.dataset.label + ": " + money.format(item.raw / 100)
        } }
      }
    }
  });
}

if (spending && window.Chart) {
  const values = data.spending.map(([, amount]) => amount);
  const names = data.spending.map(([name]) => name);
  new Chart(spending, {
    type: "doughnut",
    data: {
      labels: names,
      datasets: [{ data: values, backgroundColor: shades, borderColor: "#0d0d0d", borderWidth: 2 }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "73%",
      animation: !reduceMotion,
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: item => item.label + ": " + money.format(item.raw / 100) } }
      }
    }
  });

  const key = document.getElementById("spending-key");
  data.spending.forEach(([name, amount], index) => {
    const row = document.createElement("li");
    const swatch = document.createElement("i");
    swatch.style.setProperty("--swatch", shades[index % shades.length]);
    swatch.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = name;
    const value = document.createElement("small");
    value.textContent = money.format(amount / 100);
    row.append(swatch, label, value);
    key.append(row);
  });
}
