const state = {
  data: null,
  group: "全部",
  range: "3y",
  zeroBase: false,
  linkHeavy: false,
  show: { price: true, public: true, national: true, passive: true },
};

const title = document.getElementById("title");
const subtitle = document.getElementById("subtitle");
const back = document.getElementById("back");
const filters = document.getElementById("filters");
const app = document.getElementById("app");
const progress = document.getElementById("progress");
const progressBar = document.getElementById("progress-bar");
const progressText = document.getElementById("progress-text");

function itemId() {
  const hash = location.hash.replace(/^#/, "");
  return hash.startsWith("item=") ? decodeURIComponent(hash.slice(5)) : "";
}

function fmt(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function signed(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "";
  if (!value) return "0.00";
  const arrow = value > 0 ? "▲" : "▼";
  return `${arrow}${fmt(Math.abs(value))}`;
}

function shortReport(date) {
  const label = { "03-31": "一季报", "06-30": "中报", "09-30": "三季报", "12-31": "年报" }[date.slice(5)];
  return label ? `${date.slice(2, 4)}${label}` : date.slice(2);
}

function clsChange(value) {
  if (value > 0) return "up";
  if (value < 0) return "down";
  return "flat";
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function findItem(id) {
  return (state.data?.items || []).find((item) => item.id === id);
}

async function loadDashboard() {
  const response = await fetch("/api/dashboard", { cache: "no-store" });
  if (response.status === 503) return null;
  if (!response.ok) throw new Error("数据接口不可用");
  return response.json();
}

let pollTimer = 0;

async function poll() {
  clearTimeout(pollTimer);
  try {
    const status = await fetch("/api/status", { cache: "no-store" }).then((r) => r.json());
    showProgress(status);
    if (status.ready) {
      state.data = await loadDashboard();
      render();
      if (!status.refreshing) {
        progress.hidden = true;
        return;
      }
    }
  } catch (error) {
    app.innerHTML = `<p class="empty">读取失败：${escapeHtml(error.message)}</p>`;
  }
  pollTimer = setTimeout(poll, 1200);
}

function showProgress(status) {
  if (!status || (!status.refreshing && state.data)) {
    progress.hidden = true;
    return;
  }
  progress.hidden = false;
  const value = Math.max(4, Math.min(100, status.progress || 4));
  progressBar.style.width = `${value}%`;
  progressText.textContent = status.error || status.message || "正在更新";
}

function render() {
  const current = itemId();
  if (!state.data) {
    app.innerHTML = `<p class="loading">正在整理持仓和行情，第一次大约需要一两分钟。</p>`;
    filters.hidden = false;
    return;
  }
  if (current) {
    const item = findItem(current);
    if (!item) {
      app.innerHTML = `<p class="empty">没有这个指数。</p>`;
      return;
    }
    renderDetail(item);
    return;
  }
  renderList();
}

function renderFilters(hidden) {
  filters.hidden = hidden;
  if (hidden) {
    filters.innerHTML = "";
    return;
  }
  const groups = ["全部", ...(state.data?.groups || [])];
  filters.innerHTML = groups
    .map((group) => `<button class="chip ${group === state.group ? "on" : ""}" data-group="${group}" type="button">${group}</button>`)
    .join("");
}

function renderList() {
  back.hidden = true;
  title.textContent = "持仓与走势";
  const updated = (state.data.updated || "").replace("T", " ");
  subtitle.textContent = updated ? `更新于 ${updated}` : "公募、国家队、被动 ETF 和指数点位";
  renderFilters(false);
  const items = state.data.items.filter((item) => state.group === "全部" || item.group === state.group);
  let lastGroup = "";
  const html = items
    .map((item) => {
      const label = state.group === "全部" && item.group !== lastGroup ? `<div class="group-label">${item.group}</div>` : "";
      lastGroup = item.group;
      return label + cardHtml(item);
    })
    .join("");
  app.innerHTML = `<p class="asof">报告期写在占比下面，箭头是较上一期可比数据，单位是百分点。</p><section class="list">${html || '<p class="empty">这一组还没有数据。</p>'}</section>`;
  app.querySelectorAll("[data-open]").forEach((node) => {
    node.addEventListener("click", () => {
      location.hash = `item=${node.dataset.open}`;
    });
  });
  drawSparks();
}

function metricBlock(kind, label, point, delta) {
  const value = point ? fmt(point[kind]) : "—";
  const when = point ? shortReport(point.date) : "";
  const move = delta === null || delta === undefined ? "" : signed(delta);
  return `<div class="metric ${kind}">
    <div class="k">${label}</div>
    <div class="v">${value}${value === "—" ? "" : "%"}</div>
    <div class="d">${when} ${move}</div>
  </div>`;
}

function cardHtml(item) {
  const snap = item.snapshot || {};
  const delta = item.delta || {};
  const change = item.change;
  return `<button class="card" type="button" data-open="${item.id}">
    <div class="card-head"><strong>${escapeHtml(item.name)}</strong><span class="code">${escapeHtml(item.indexName)} ${item.code}</span></div>
    <div class="price-row">
      <div>
        <div class="price">${fmt(item.price)}</div>
        <div class="chg ${clsChange(change)}">${change === null ? "" : signed(change) + "%"} <span class="code">${item.priceDate || ""}</span></div>
      </div>
      <svg class="spark" data-spark="${item.id}" viewBox="0 0 92 36" aria-hidden="true"></svg>
    </div>
    <div class="metrics">
      ${metricBlock("public", "公募", snap.public, delta.public)}
      ${metricBlock("national", "国家队", snap.national, delta.national)}
      ${metricBlock("passive", "被动ETF", snap.passive, delta.passive)}
    </div>
  </button>`;
}

function drawSparks() {
  document.querySelectorAll("[data-spark]").forEach((svg) => {
    const item = findItem(svg.dataset.spark);
    if (!item?.prices?.length) return;
    const bars = item.prices.slice(-80);
    const values = bars.map((bar) => bar.c);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const points = bars
      .map((bar, index) => {
        const x = (index / Math.max(1, bars.length - 1)) * 90 + 1;
        const y = 32 - ((bar.c - min) / span) * 28;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
    const up = bars[bars.length - 1].c >= bars[0].c;
    svg.innerHTML = `<polyline fill="none" stroke="${up ? "#ef5b4c" : "#1fa97a"}" stroke-width="1.6" points="${points}" />`;
  });
}

function renderDetail(item) {
  back.hidden = false;
  filters.hidden = true;
  title.textContent = item.name;
  subtitle.textContent = `${item.indexName} · ${item.code}`;
  const snap = item.snapshot || {};
  const delta = item.delta || {};
  app.innerHTML = `<article class="detail">
    <section class="panel">
      <div class="price-row">
        <div class="price">${fmt(item.price)}</div>
        <div class="chg ${clsChange(item.change)}">${item.change === null ? "—" : signed(item.change) + "%"}</div>
      </div>
      <div class="asof">${item.priceDate || ""} 收盘 · 成分 ${item.constituentCount} 只 · 流通市值约 ${fmt(item.floatCapYi, 0)} 亿</div>
      <div class="metrics" style="margin-top:10px">
        ${metricBlock("public", "公募占比", snap.public, delta.public)}
        ${metricBlock("national", "国家队占比", snap.national, delta.national)}
        ${metricBlock("passive", "被动ETF占比", snap.passive, delta.passive)}
      </div>
      ${(item.warnings || []).map((text) => `<p class="warn">${escapeHtml(text)}</p>`).join("")}
    </section>
    <section class="insight"><p>${insightText(item)}</p></section>
    <section class="panel chart-card">
      <div class="controls" id="ranges">
        ${["1y", "2y", "3y"].map((key) => `<button class="seg ${state.range === key ? "on" : ""}" data-range="${key}" type="button">${key === "1y" ? "近1年" : key === "2y" ? "近2年" : "近3年"}</button>`).join("")}
        <button class="seg ${state.zeroBase ? "on" : ""}" id="zero" type="button">占比从0起</button>
        <button class="seg ${state.linkHeavy ? "on" : ""}" id="heavy" type="button">季报重仓连线</button>
      </div>
      <div class="legend">
        <span><i style="background:var(--price)"></i>点位</span>
        <span><i style="background:var(--public)"></i>公募</span>
        <span><i style="background:var(--national)"></i>国家队</span>
        <span><i style="background:var(--passive)"></i>被动ETF</span>
      </div>
      <div class="chart-box" id="chart-box"></div>
      <p class="hint">空心点是季报重仓，默认不连进公募曲线。国家队明细明显偏少的报告期不画。</p>
    </section>
    ${driversHtml(item)}
    ${etfHtml(item)}
    ${tableHtml(item)}
    <section class="panel">
      <h2>怎么读</h2>
      <ul class="notes">
        ${(state.data.notes || []).map((note) => `<li>${escapeHtml(note)}</li>`).join("")}
      </ul>
    </section>
  </article>`;
  document.getElementById("ranges").addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.range) state.range = button.dataset.range;
    if (button.id === "zero") state.zeroBase = !state.zeroBase;
    if (button.id === "heavy") state.linkHeavy = !state.linkHeavy;
    renderDetail(item);
  });
  drawChart(item);
}

function direction(value) {
  if (value === null || value === undefined) return "缺少可比数据";
  if (value > 0.2) return "上升";
  if (value < -0.2) return "下降";
  return "基本持平";
}

function insightText(item) {
  const full = item.series.filter((point) => point.scope === "full" && point.public !== null);
  const parts = [];
  if (full.length >= 2) {
    const prev = full[full.length - 2];
    const last = full[full.length - 1];
    const priceDiff = prev.price && last.price ? (last.price / prev.price - 1) * 100 : null;
    const pub = last.public - prev.public;
    parts.push(
      `最近两期全持仓（${prev.date.slice(2)} → ${last.date.slice(2)}），公募占比 ${fmt(prev.public)}% → ${fmt(last.public)}%（${signed(pub)} 个百分点），同期指数 ${priceDiff === null ? "—" : signed(priceDiff) + "%"}。`
    );
    if (priceDiff !== null) {
      const priceWord = priceDiff > 1 ? "上涨" : priceDiff < -1 ? "下跌" : "变化不大";
      if ((pub > 0.2 && priceDiff < -1) || (pub < -0.2 && priceDiff > 1)) {
        parts.push(`公募占比${direction(pub)}，指数${priceWord}，披露仓位和价格不是同一方向。`);
      }
    }
    if (prev.national !== null && last.national !== null && !prev.ntPartial && !last.ntPartial) {
      const diff = last.national - prev.national;
      parts.push(`同一段里国家队 ${fmt(prev.national)}% → ${fmt(last.national)}%（${signed(diff)} 个百分点）。`);
    }
    if (prev.passive !== null && last.passive !== null) {
      const diff = last.passive - prev.passive;
      parts.push(`被动 ETF ${fmt(prev.passive)}% → ${fmt(last.passive)}%（${signed(diff)} 个百分点），最新计入规模 ${fmt(item.etfAum, 0)} 亿元。`);
    }
  } else {
    parts.push("完整的中报或年报还不够两期，先看图上的阶梯和下面的季度表。");
  }
  const latest = item.series[item.series.length - 1];
  if (latest && latest.scope === "heavy") {
    parts.push(`最新一期 ${latest.date} 是${latest.scopeLabel}，公募数字不宜和全持仓直接比大小。`);
  }
  return parts.join("");
}

function driversHtml(item) {
  const blocks = [
    ["公募", item.drivers?.public || [], item.snapshot?.public],
    ["国家队", item.drivers?.national || [], item.snapshot?.national],
  ];
  const body = blocks
    .map(([label, rows, point]) => {
      if (!rows.length) return "";
      const list = rows
        .map((row) => `<div class="driver"><b>${escapeHtml(row.name)}</b> ${row.code} · 个股占比 ${fmt(row.ratio)}% · 流通市值权重 ${fmt(row.weight)}% · 贡献 ${fmt(row.contrib)} 个百分点</div>`)
        .join("");
      return `<div><div class="k">${label} · ${point ? point.date + " " + point.scopeLabel : ""}</div>${list}</div>`;
    })
    .join("");
  if (!body) return "";
  return `<section class="panel"><h2>占比主要来自</h2><p class="hint">贡献 = 个股占流通股比例 × 它在指数里的流通市值权重。</p><div class="drivers">${body}</div></section>`;
}

function etfHtml(item) {
  if (!item.etfs?.length) return "";
  const rows = item.etfs
    .map((etf) => `<div class="etf"><b>${escapeHtml(etf.name)}</b><span>${etf.code} · ${fmt(etf.aum, 1)} 亿 · ${etf.date}</span></div>`)
    .join("");
  const extra = item.etfCount > item.etfs.length ? `<p class="hint">另外还有 ${item.etfCount - item.etfs.length} 只规模较小的 ETF，已计入占比。</p>` : "";
  return `<section class="panel"><h2>计入的被动 ETF</h2><p class="hint">合计 ${fmt(item.etfAum, 1)} 亿元，只含跟踪 ${escapeHtml(item.indexName)} 的场内股票 ETF。</p><div class="etf-list">${rows}</div>${extra}</section>`;
}

function tableHtml(item) {
  const rows = [...item.series].reverse().map((point) => {
    const mark = point.ntPartial ? " partial" : "";
    const national = point.ntPartial ? `${fmt(point.national)}*` : fmt(point.national);
    return `<tr class="${mark}"><td>${point.date.slice(2)}<br>${escapeHtml(point.scopeLabel)}</td><td>${fmt(point.price)}</td><td>${fmt(point.public)}</td><td>${national}</td><td>${fmt(point.passive)}</td><td>${fmt(point.passiveAum, 0)}</td></tr>`;
  });
  return `<section class="panel"><h2>季度数字</h2><p class="hint">带 * 的国家队数字来自明细偏少的报告期，没有画进曲线。规模单位是亿元。</p><div class="table-wrap"><table><thead><tr><th>报告期</th><th>点位</th><th>公募%</th><th>国家队%</th><th>被动%</th><th>规模</th></tr></thead><tbody>${rows.join("")}</tbody></table></div></section>`;
}

function rangeStart(end, range) {
  const date = new Date(`${end}T00:00:00`);
  const years = range === "1y" ? 1 : range === "2y" ? 2 : 3;
  date.setFullYear(date.getFullYear() - years);
  return date.toISOString().slice(0, 10);
}

function drawChart(item) {
  const box = document.getElementById("chart-box");
  if (!item.prices?.length) {
    box.innerHTML = `<p class="empty">没有行情。</p>`;
    return;
  }
  const end = item.prices[item.prices.length - 1].d;
  const start = rangeStart(end, state.range);
  const prices = item.prices.filter((bar) => bar.d >= start);
  if (prices.length < 2) {
    box.innerHTML = `<p class="empty">这个区间里行情太少。</p>`;
    return;
  }
  const width = 360;
  const height = 250;
  const left = 46;
  const right = 40;
  const top = 16;
  const bottom = 28;
  const x0 = left;
  const x1 = width - right;
  const y0 = top;
  const y1 = height - bottom;
  const t0 = Date.parse(prices[0].d);
  const t1 = Date.parse(prices[prices.length - 1].d);
  const xOf = (date) => x0 + ((Date.parse(date) - t0) / (t1 - t0 || 1)) * (x1 - x0);
  const pMin = Math.min(...prices.map((bar) => bar.c));
  const pMax = Math.max(...prices.map((bar) => bar.c));
  const pPad = (pMax - pMin || pMax * 0.02 || 1) * 0.08;
  const yPrice = (value) => y1 - ((value - (pMin - pPad)) / (pMax + pPad - (pMin - pPad))) * (y1 - y0);

  const publicPoints = stepPoints(item, start, end, "public");
  const nationalPoints = stepPoints(item, start, end, "national");
  const passivePoints = stepPoints(item, start, end, "passive");
  const ratioValues = [publicPoints, nationalPoints, passivePoints].flat().map((point) => point.value);
  let rMin = ratioValues.length ? Math.min(...ratioValues) : 0;
  let rMax = ratioValues.length ? Math.max(...ratioValues) : 1;
  if (state.zeroBase) rMin = 0;
  if (rMax === rMin) rMax = rMin + 1;
  const rPad = (rMax - rMin) * 0.12;
  let r0 = state.zeroBase ? 0 : rMin - rPad;
  if (rMin >= 0) r0 = Math.max(0, r0);
  const r1 = rMax + rPad;
  const yRatio = (value) => y1 - ((value - r0) / (r1 - r0)) * (y1 - y0);

  const parts = [];
  parts.push(`<rect x="0" y="0" width="${width}" height="${height}" fill="transparent"></rect>`);
  for (let i = 0; i < 4; i += 1) {
    const y = y0 + ((y1 - y0) * i) / 3;
    const price = pMin - pPad + (1 - i / 3) * (pMax + pPad - (pMin - pPad));
    const ratio = r0 + (1 - i / 3) * (r1 - r0);
    parts.push(`<line x1="${x0}" y1="${y}" x2="${x1}" y2="${y}" stroke="rgba(232,220,196,0.12)"></line>`);
    parts.push(`<text x="${x0 - 6}" y="${y + 3}" fill="#9aa59c" font-size="10" text-anchor="end">${Math.round(price)}</text>`);
    parts.push(`<text x="${x1 + 6}" y="${y + 3}" fill="#9aa59c" font-size="10">${ratio.toFixed(ratio >= 10 ? 0 : 1)}%</text>`);
  }
  const priceLine = prices.map((bar) => `${xOf(bar.d).toFixed(1)},${yPrice(bar.c).toFixed(1)}`).join(" ");
  const floor = prices.map((bar) => `${xOf(bar.d).toFixed(1)},${y1}`).reverse().join(" ");
  parts.push(`<polygon points="${priceLine} ${floor}" fill="rgba(244,247,245,0.05)"></polygon>`);
  parts.push(`<polyline points="${priceLine}" fill="none" stroke="#f4f7f5" stroke-width="1.6"></polyline>`);
  parts.push(stepLine(publicPoints, xOf, yRatio, x1, "#7eb6ff"));
  parts.push(stepLine(nationalPoints, xOf, yRatio, x1, "#e0b15a"));
  parts.push(stepLine(passivePoints, xOf, yRatio, x1, "#3ecf8e"));
  markerPoints(item, start, end).forEach((point) => {
    const cx = xOf(point.date);
    const cy = yRatio(point.value);
    if (point.kind === "heavy") {
      parts.push(`<circle cx="${cx}" cy="${cy}" r="3.2" fill="#0c1210" stroke="#7eb6ff" stroke-width="1.4"></circle>`);
    } else if (point.kind === "full") {
      parts.push(`<circle cx="${cx}" cy="${cy}" r="2.6" fill="#7eb6ff"></circle>`);
    }
  });
  const ticks = [prices[0].d, prices[Math.floor(prices.length / 2)].d, prices[prices.length - 1].d];
  ticks.forEach((date, index) => {
    const anchor = index === 0 ? "start" : index === 2 ? "end" : "middle";
    parts.push(`<text x="${xOf(date)}" y="${height - 8}" fill="#9aa59c" font-size="10" text-anchor="${anchor}">${date.slice(2)}</text>`);
  });
  box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(item.name)}走势和持仓占比">${parts.join("")}</svg><div class="tip" hidden></div>`;
  const svg = box.querySelector("svg");
  const tip = box.querySelector(".tip");
  const move = (event) => showTip(event, box, svg, tip, item, prices, start, t0, t1);
  svg.addEventListener("pointerdown", move);
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerleave", () => {
    tip.hidden = true;
  });
}

function stepPoints(item, start, end, key) {
  const eligible = item.series.filter((point) => {
    if (point[key] === null || point[key] === undefined) return false;
    if (key === "public" && point.scope === "heavy" && !state.linkHeavy) return false;
    if (key === "national" && point.ntPartial) return false;
    return true;
  });
  const prior = [...eligible].reverse().find((point) => point.date < start);
  const inside = eligible.filter((point) => point.date >= start && point.date <= end);
  const points = [];
  if (prior) points.push({ date: start, value: prior[key], real: false });
  inside.forEach((point) => points.push({ date: point.date, value: point[key], real: true }));
  return points;
}

function stepLine(points, xOf, yOf, xEnd, color) {
  if (!points.length) return "";
  let d = "";
  points.forEach((point, index) => {
    const x = xOf(point.date);
    const y = yOf(point.value);
    d += index === 0 ? `M ${x} ${y}` : ` H ${x} V ${y}`;
    if (index === points.length - 1) d += ` H ${xEnd}`;
  });
  return `<path d="${d}" fill="none" stroke="${color}" stroke-width="1.8"></path>`;
}

function markerPoints(item, start, end) {
  return item.series
    .filter((point) => point.date >= start && point.date <= end && point.public !== null)
    .map((point) => ({ date: point.date, value: point.public, kind: point.scope === "heavy" ? "heavy" : "full" }));
}

function showTip(event, box, svg, tip, item, prices, start, t0, t1) {
  const rect = svg.getBoundingClientRect();
  const left = 46;
  const right = 40;
  const width = 360;
  const ratio = (event.clientX - rect.left) / rect.width;
  const vx = ratio * width;
  if (vx < left || vx > width - right) {
    tip.hidden = true;
    return;
  }
  const time = t0 + ((vx - left) / (width - left - right)) * (t1 - t0);
  let nearest = prices[0];
  let best = Infinity;
  prices.forEach((bar) => {
    const dist = Math.abs(Date.parse(bar.d) - time);
    if (dist < best) {
      best = dist;
      nearest = bar;
    }
  });
  const active = (key) => {
    const points = stepPoints(item, start, nearest.d, key).filter((point) => point.date <= nearest.d);
    return points.length ? points[points.length - 1] : null;
  };
  const pub = active("public");
  const nat = active("national");
  const pas = active("passive");
  const heavy = [...item.series].reverse().find((point) => point.scope === "heavy" && point.date <= nearest.d && point.public !== null);
  const lines = [`<b>${nearest.d}</b>`, `点位 ${fmt(nearest.c)}`];
  if (pub) lines.push(`公募 ${fmt(pub.value)}%`);
  if (!state.linkHeavy && heavy && (!pub || heavy.date > pub.date)) {
    lines.push(`季报重仓 ${fmt(heavy.public)}%（未连线）`);
  }
  if (nat) lines.push(`国家队 ${fmt(nat.value)}%`);
  if (pas) lines.push(`被动ETF ${fmt(pas.value)}%`);
  tip.innerHTML = lines.join("<br>");
  tip.hidden = false;
  const boxRect = box.getBoundingClientRect();
  const localX = event.clientX - boxRect.left;
  tip.style.top = "12px";
  if (localX > boxRect.width * 0.55) {
    tip.style.left = "8px";
    tip.style.right = "auto";
  } else {
    tip.style.left = "auto";
    tip.style.right = "8px";
  }
}

document.getElementById("back").addEventListener("click", () => {
  location.hash = "";
});
document.getElementById("refresh").addEventListener("click", async () => {
  progress.hidden = false;
  progressText.textContent = "开始更新";
  await fetch("/api/refresh", { method: "POST" });
  poll();
});
filters.addEventListener("click", (event) => {
  const button = event.target.closest("[data-group]");
  if (!button) return;
  state.group = button.dataset.group;
  render();
});
window.addEventListener("hashchange", render);

poll();
