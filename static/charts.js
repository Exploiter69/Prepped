/* Prepped Atelier — Accessible Inline SVG Charts & Data Tables
   Single-axis trend charts with keyboard-focusable points, live readout,
   <figure>/<figcaption>, and collapsible data-table fallback. Zero HTML sinks. */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs = {}, children = []) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    for (const child of children) node.append(child);
    return node;
  }

  function buildSingleAxisTrendCard(seriesDef, points) {
    const { label, key, unit, colorVar, fallbackColor } = seriesDef;
    const rows = points
      .map((p, idx) => ({
        index: idx + 1,
        date: p.date || "Session " + (idx + 1),
        value: typeof p[key] === "number" && Number.isFinite(p[key]) ? p[key] : null,
      }))
      .filter((r) => r.value !== null);

    const figure = el("figure", "trend-card atelier-chart-card");
    const header = el("div", "chart-card-header");
    const titleSpan = el("figcaption", "section-help chart-card-title", label);
    const latestText = rows.length ? rows[rows.length - 1].value + unit : "—";
    const latestStrong = el("strong", "chart-card-metric", latestText);
    header.append(titleSpan, latestStrong);
    figure.append(header);

    const readout = el("p", "chart-point-readout", "");
    readout.setAttribute("role", "status");
    readout.setAttribute("aria-live", "polite");

    if (rows.length < 2) {
      figure.append(
        el(
          "p",
          "section-help chart-insufficient",
          rows.length === 1
            ? "1 session logged (" + latestText + "). Complete 2+ spoken sessions to view your personal baseline trend."
            : "Complete 2+ spoken sessions to view your personal baseline trend."
        )
      );
      return figure;
    }

    const w = 220;
    const h = 64;
    const padX = 10;
    const padY = 10;
    const vals = rows.map((r) => r.value);
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const span = max - min || 1;
    const baseline = vals.reduce((a, b) => a + b, 0) / vals.length;
    const baselineY = h - padY - ((baseline - min) / span) * (h - padY * 2);

    const coords = rows.map((r, i) => {
      const x = padX + (i / (rows.length - 1)) * (w - padX * 2);
      const y = h - padY - ((r.value - min) / span) * (h - padY * 2);
      return { ...r, x, y };
    });

    const strokeColor = "var(" + colorVar + ", " + fallbackColor + ")";
    const svg = svgEl("svg", {
      viewBox: "0 0 " + w + " " + h,
      class: "atelier-trend-svg",
      role: "img",
      "aria-label": label + " across " + rows.length + " sessions; latest " + latestText,
    });

    // Subtle personal baseline dashed reference line
    svg.append(
      svgEl("line", {
        x1: padX,
        y1: baselineY.toFixed(1),
        x2: w - padX,
        y2: baselineY.toFixed(1),
        stroke: "var(--border-default)",
        "stroke-width": "1",
        "stroke-dasharray": "3 3",
      })
    );

    // Soft translucent area wash under the curve
    const firstC = coords[0];
    const lastC = coords[coords.length - 1];
    const areaPts =
      coords.map((c) => c.x.toFixed(1) + "," + c.y.toFixed(1)).join(" ") +
      " " + lastC.x.toFixed(1) + "," + (h - padY + 4) +
      " " + firstC.x.toFixed(1) + "," + (h - padY + 4);
    svg.append(
      svgEl("polygon", {
        fill: strokeColor,
        "fill-opacity": "0.14",
        points: areaPts,
      })
    );

    // Trend polyline
    svg.append(
      svgEl("polyline", {
        fill: "none",
        stroke: strokeColor,
        "stroke-width": "2.2",
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        points: coords.map((c) => c.x.toFixed(1) + "," + c.y.toFixed(1)).join(" "),
      })
    );

    // Keyboard-focusable & hoverable data nodes
    for (const c of coords) {
      const dot = svgEl("circle", {
        cx: c.x.toFixed(1),
        cy: c.y.toFixed(1),
        r: "4",
        fill: "var(--bg-surface)",
        stroke: strokeColor,
        "stroke-width": "2",
        class: "chart-data-node",
        tabindex: "0",
        role: "button",
        "aria-label": c.date + ": " + c.value + unit,
      });
      const announce = () => {
        readout.textContent = c.date + " · " + c.value + unit + " (avg " + baseline.toFixed(1) + unit + ")";
      };
      dot.addEventListener("mouseenter", announce);
      dot.addEventListener("focus", announce);
      dot.addEventListener("click", announce);
      svg.append(dot);
    }

    readout.textContent = "Avg " + baseline.toFixed(1) + unit + " · Range " + min + "–" + max + unit;
    figure.append(svg, readout);

    // Collapsible accessible data table fallback (Screen J requirement)
    const details = el("details", "chart-table-disclosure");
    details.append(el("summary", "", "View data table"));
    const table = el("table", "chart-data-table");
    const thead = el("thead");
    const hRow = el("tr");
    hRow.append(el("th", "", "Date"), el("th", "", label));
    thead.append(hRow);
    const tbody = el("tbody");
    for (const r of rows) {
      const tr = el("tr");
      tr.append(el("td", "", r.date), el("td", "", r.value + unit));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    details.append(table);
    figure.append(details);
    return figure;
  }

  function renderDeliveryTrends(gridEl, trends) {
    if (!gridEl) return;
    gridEl.replaceChildren();
    const pts = Array.isArray(trends?.points) ? trends.points : [];
    if (!pts.length) {
      gridEl.append(
        el(
          "p",
          "section-help",
          "No completed speaking sessions yet. Complete 2+ spoken sessions to view your personal delivery baseline trends."
        )
      );
      return;
    }

    const seriesDefs = [
      { label: "Speaking pace (WPM)", key: "wpm", unit: " WPM", colorVar: "--chart-1", fallbackColor: "#0D6A62" },
      { label: "Detected fillers", key: "fillers", unit: "", colorVar: "--chart-2", fallbackColor: "#B45309" },
      { label: "Lexical variety (MATTR)", key: "mattr", unit: "", colorVar: "--chart-3", fallbackColor: "#2563EB" },
      { label: "Pauses / min", key: "pauses_per_minute", unit: "/m", colorVar: "--chart-4", fallbackColor: "#7E3AF2" },
    ];
    for (const def of seriesDefs) {
      gridEl.append(buildSingleAxisTrendCard(def, pts));
    }
  }

  window.PreppedCharts = { renderDeliveryTrends };
})();
