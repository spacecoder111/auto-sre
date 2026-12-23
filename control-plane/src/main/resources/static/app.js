"use strict";
const $ = (q) => document.querySelector(q),
  esc = (x) =>
    String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const modal = $("dialog"),
  local = document.documentElement.hasAttribute("data-control-plane");
let key = "",
  data = cases,
  selected = 0,
  displayed = [],
  direction = 0,
  serial = 0,
  session = 0,
  loading = false;
const outcome = (r) => r.status === "PR_OPENED" && (!key || r.local_fix)
  ? "LOCAL_FIX" : r.status;
const statusName = {
  LOCAL_FIX: "Local fix",
  PR_OPENED: "PR opened",
  PENDING: "Pending",
  RUNNING: "Running",
  FAILED: "Failed",
  ESCALATED_HUMAN: "Escalated",
};
const success = (r) => r.status === "PR_OPENED",
  time = (ms) => (ms == null ? "—" : (ms / 1000).toFixed(2) + " s");
const icons = [
  "M3 12h4l3-8 4 16 3-8h4",
  "M4 12l5 5L20 6",
  "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2",
  "M6 8v8m12 0v-5a5 5 0 0 0-5-5h-2m3-3-3 3 3 3M8 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0M8 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0M20 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
];
function render() {
  const page = ["incidents", "benchmark"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "overview";
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("on", a.hash === "#" + page));
  $("h1").textContent = {
    overview: "Incident overview",
    incidents: "Incident history",
    benchmark: "Repair benchmark",
  }[page];
  $("#plots").hidden = page === "incidents";
  $("#notes").hidden = page !== "benchmark";
  $("#refresh").hidden = !key;
  $("#mode span").textContent = key ? "Connected" : "Recorded demo";
  $("#caption").textContent = key
    ? "Control plane · Latest 100 incidents · Refreshes every 15s"
    : "Order & Inventory Service  /  20 Dec 2026, 18:12 UTC";
  $("#foot").textContent = key
    ? "Read-only connection"
    : "Fixture run · Local Git bundles";
  const ok = data.filter(success),
    timed = ok.filter((r) => r.ms != null),
    rate = (n) =>
      data.length
        ? Math.round(
            (100 * ok.filter((r) => r.attempts > 0 && r.attempts <= n).length) /
              data.length,
          ) + "%"
        : "—";
  const metrics = [
    ["Total incidents", data.length, "#2764d9", "#ecf2ff"],
    ["Fixed on first attempt", rate(1), "#068367", "#e0f8ef"],
    [
      "Mean resolution time",
      timed.length
        ? time(timed.reduce((a, b) => a + b.ms, 0) / timed.length)
        : "—",
      "#8355ce",
      "#f2ecff",
    ],
    ["Verified repairs", ok.length, "#be6b18", "#fff1de"],
  ];
  $("#stats").innerHTML = metrics
    .map(
      ([name, val, color, bg], i) =>
        "<article><span>" +
        name +
        "</span><strong>" +
        val +
        '</strong><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.9" style="--ink:' +
        color +
        ";--tint:" +
        bg +
        '"><path d="' +
        icons[i] +
        '"/></svg></article>',
    )
    .join("");
  $("#notes").innerHTML =
    "<h2>Verification results</h2><p>Pass@1 · " +
    rate(1) +
    " &nbsp; / &nbsp; Pass@3 · " +
    rate(3) +
    " &nbsp; / &nbsp; Tokens · " +
    data.reduce((n, r) => n + r.tokens, 0) +
    "</p><p>Pass rates count verified local fixes and GitHub PRs within the attempt limit. Average time includes successful repairs only.</p>" +
    (key
      ? ""
      : "<p>Six known crashes were replayed with deterministic proposals and local pytest. The tests ran outside Docker. Each fix produced a local Git bundle. These results measure the workflow, not model accuracy.</p>");
  table();
  chart();
  stream();
}
function table() {
  const focused = document.activeElement?.dataset.id;
  const q = $("#query").value.trim().toLowerCase(),
    f = $("#filter").value;
  displayed = data.filter(
    (r) =>
      (!f || outcome(r) === f) &&
      [r.id, r.path, r.file, r.error, r.branch].join(" ").toLowerCase().includes(q),
  );
  if (direction)
    displayed.sort(
      (a, b) => a.ms == null || b.ms == null
        ? Number(a.ms == null) - Number(b.ms == null)
        : direction * (a.ms - b.ms),
    );
  $("#export").disabled = !displayed.length;
  $("#count").textContent = displayed.length;
  $("tbody").innerHTML =
    displayed
      .map(
        (r) =>
          "<tr><td><button>" +
          esc(r.id.slice(0, 8)) +
          "</button></td><td>" +
          esc(r.error) +
          "</td><td>" +
          esc(r.file || "—") +
          '</td><td><span class="pill ' +
          (success(r) ? "ok" : /FAILED|ESCALATED/.test(r.status) ? "bad" : "") +
          '">' +
          esc(statusName[outcome(r)]) +
          "</span></td><td>" +
          r.attempts +
          "</td><td>" +
          time(r.ms) +
          "</td><td>→</td></tr>",
      )
      .join("") || '<tr><td colspan="7">No matching incidents.</td></tr>';
  document.querySelectorAll("tbody tr").forEach((tr, i) => {
    if (!displayed[i]) return;
    tr.onclick = () => inspect(displayed[i]);
    tr.querySelector("button").dataset.id = displayed[i].id;
    if (displayed[i].id === focused)
      tr.querySelector("button").focus({preventScroll: true});
  });
}
function chart() {
  const m = $("#metric").value,
    rows = data.filter((r) => r[m] != null).slice(0, 10);
  $(".chart h2").textContent = {
    ms: "Resolution time",
    attempts: "Repair attempts",
    tokens: "Token usage",
  }[m];
  if (!rows.length) {
    $("#graph").textContent = "No measurements yet.";
    return;
  }
  const v = rows.map((r) => (m === "ms" ? r.ms / 1000 : r[m])),
    w = Math.max(210, $("#graph").clientWidth),
    h = $("#graph svg")?.clientHeight || (matchMedia("(max-width: 720px)").matches ? 170 : 202);
  const min =
    m === "ms" ? Math.max(0, Math.floor(Math.min(...v) * 2) / 2 - 0.5) : 0;
  const step = Math.max(
    m === "ms" ? 0.25 : 1,
    Math.ceil((Math.max(...v) - min) / (m === "ms" ? 1 : 4)) *
      (m === "ms" ? 0.25 : 1),
  );
  const pts = v.map((y, i) => [
    40 + (w - 70) * (rows.length === 1 ? 0.5 : i / (rows.length - 1)),
    h - 32 - ((h - 52) * (y - min)) / (step * 4),
  ]);
  let d = "M" + pts[0];
  for (let i = 1; i < pts.length; i++) {
    let [x, y] = pts[i - 1],
      [a, b] = pts[i],
      mid = (x + a) / 2;
    d += " C" + mid + "," + y + " " + mid + "," + b + " " + a + "," + b;
  }
  let svg =
    '<svg role="group" aria-label="Per incident measurements"><defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#0bb38d" stop-opacity=".27"/><stop offset="100%" stop-color="#0bb38d" stop-opacity=".015"/></linearGradient></defs>';
  for (let i = 0; i < 5; i++) {
    const y = h - 32 - (i * (h - 52)) / 4;
    svg +=
      '<path d="M38 ' +
      y +
      "H" +
      (w - 22) +
      '" stroke="#dce6e8" stroke-dasharray="4 4"/><text x="0" y="' +
      (y + 4) +
      '">' +
      (min + i * step) +
      "</text>";
  }
  svg +=
    '<path d="' +
    d +
    " L" +
    pts.at(-1)[0] +
    "," +
    (h - 32) +
    " L" +
    pts[0][0] +
    "," +
    (h - 32) +
    ' Z" fill="url(#fade)"/><path d="' +
    d +
    '" fill="none" stroke="#079979" stroke-width="3"/>';
  pts.forEach(([x, y], i) => {
    const title = esc((rows[i].path || rows[i].id.slice(0, 6)) + " · " + v[i]);
    svg +=
      '<circle tabindex="0" role="button" aria-label="' +
      title +
      '" cx="' +
      x +
      '" cy="' +
      y +
      '" r="5" fill="white" stroke="#009477" stroke-width="2.5"><title>' +
      title +
      '</title></circle><text x="' +
      x +
      '" text-anchor="middle" y="' +
      (h - 7) +
      '">' +
      esc(
        w / rows.length < 72 ? i + 1 : rows[i].path || rows[i].id.slice(0, 6),
      ) +
      "</text>";
  });
  $("#graph").innerHTML = svg + "</svg>";
  document.querySelectorAll("circle[tabindex]").forEach((el, i) => {
    el.onclick = () => {
      selected = data.indexOf(rows[i]);
      stream();
    };
    el.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        el.onclick();
      }
    };
  });
}
function stream() {
  if (!data[selected]) selected = 0;
  const r = data[selected];
  $("#patch").disabled = $("#next").disabled = !r;
  $(".terminal h2").innerHTML =
    "<span>❯_</span> " + (key ? "Incident snapshot" : "Repair replay");
  $("#stream").innerHTML = r
    ? "<strong>" +
      esc(r.id.slice(0, 8)) +
      " · " +
      esc(r.error) +
      "</strong>" +
      [
        r.path ? "POST " + r.path + " → 500" : "Branch: " + r.branch,
        r.file || "Awaiting context",
        r.attempts + " patch attempt(s)",
        success(r) ? "Tests passed · " + time(r.ms) : statusName[outcome(r)],
      ]
        .map(
          (x, i) =>
            "<div><em>" +
            ["›", "↳", "◇", success(r) ? "✓" : "·"][i] +
            "</em>" +
            esc(x) +
            "</div>",
        )
        .join("")
    : "Waiting for incidents";
}
function show(title, body) {
  $("#dt").textContent = title;
  $("#content").innerHTML = body;
  if (!modal.open) modal.showModal();
}
async function api(path, k) {
  const res = await fetch("/api/v1/console" + path, {
    headers: { "X-Key": k },
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(8000),
  });
  if (!res.ok)
    throw Error(
      res.status === 401
        ? "Check your read-only key."
        : "API unavailable (" + res.status + ")",
    );
  return res.json();
}
async function inspect(r) {
  const id = ++serial;
  show(r.error, "<p>Loading repair…</p>");
  try {
    const detail = key ? await api("/" + encodeURIComponent(r.id), key) : r;
    if (id !== serial || !modal.open) return;
    if (key) r = {...r, ...detail,
      local_fix: /^(file|local):/.test(detail.pr_url) || r.local_fix};
    const changes = detail.diff?.trim() || "No patch available yet.";
    const link = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/pull\/\d+$/.test(
      detail.pr_url,
    )
      ? '<a target="_blank" rel="noopener" href="' +
        esc(detail.pr_url) +
        '">Open GitHub PR ↗</a>'
      : "";
    show(
      r.error,
      "<p>" +
        esc(r.id) +
        " · " +
        time(r.ms) +
        " · " +
        esc(statusName[outcome(r)]) +
        "</p>" +
        (key
          ? "<p>Branch " + esc(r.branch) + " · Duplicate reports " + esc(r.duplicates) +
            (r.created ? " · " + esc(new Date(r.created).toLocaleString()) : "") + "</p>" +
            (r.local_fix ? "<p>Local dry run. No GitHub PR was created.</p>" : "") +
            detail.steps
              .map(
                (s) =>
                  "<p>" +
                  "Attempt " + esc(s.attempt_number) + " · " + esc(s.step_name) +
                  " · " +
                  (s.passed ? "Passed" : "Failed") +
                  " · " +
                  s.duration_ms +
                  " ms</p>",
              )
              .join("")
          : "<p>Recorded fixture · POST " +
            esc(r.path) +
            " · Expected " +
            esc(JSON.stringify(r.expected)) +
            "</p><code>" +
            esc(JSON.stringify(r.payload)) +
            "</code><p>Local pytest verified this repair. No GitHub PR was created.</p>") +
        link +
        "<pre>" +
        changes
          .split("\n")
          .map(
            (l) =>
              '<span class="' +
              (l.startsWith("+") ? "plus" : l.startsWith("-") ? "minus" : "") +
              '">' +
              esc(l) +
              "</span>",
          )
          .join("\n") +
        "</pre>" +
        (detail.diff?.trim() ? '<button id="save">Download diff</button>' : ""),
    );
    if ($("#save"))
      $("#save").onclick = () => download(r.id + ".diff", detail.diff);
  } catch (e) {
    if (id === serial && modal.open) show("Unable to load repair", esc(e.message));
  }
}
function download(name, content) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([content], { type: "text/plain" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$("#export").onclick = () => {
  const fields = ["id", "error", "file", "status", "attempts", "ms", "tokens"];
  download(
    "incidents.csv",
    [
      fields.join(","),
      ...displayed.map((r) =>
        fields
          .map(
            (k) =>
              '"' +
              String(k === "status" ? outcome(r) : r[k] ?? "")
                .replace(/^(?=\s*[=+@-]|[\t\r\n])/, "'")
                .replaceAll('"', '""') +
              '"',
          )
          .join(","),
      ),
    ].join("\r\n"),
  );
};
function changeSource(k, rows) {
  session++;
  key = k;
  data = rows;
  selected = 0;
  loading = false;
  $("#refresh").disabled = false;
  $("#query").value = $("#filter").value = $("#notice").textContent = "";
  modal.close();
  render();
}
$("#mode").onclick = () => {
  show(
    "Data source",
    "<p>The recorded demo shows six fixture repairs from the local benchmark. It uses local Git commits and a trusted pytest runner.</p>" +
      (local
        ? key
          ? '<button id="disconnect">Return to demo</button>'
          : '<form><input required type="password" autocomplete="off" placeholder="Read-only console key" aria-label="Read-only console key"><button class="primary">Connect to control plane</button><p role="alert"></p></form>'
        : '<p>For live data, open the dashboard served by your Spring Boot control plane on port 8080 and connect using its read-only console key.</p><a href="#benchmark" id="learn">See benchmark details →</a>'),
  );
  if ($("#learn")) $("#learn").onclick = () => modal.close();
  if ($("#disconnect"))
    $("#disconnect").onclick = () => changeSource("", cases);
  if ($("form"))
    $("form").onsubmit = async (e) => {
      e.preventDefault();
      const k = $("form input").value.trim();
      const form = e.target;
      if (form.querySelector("button").disabled) return;
      form.querySelector("button").disabled = true;
      try {
        const rows = await api("", k);
        if (!form.isConnected || !modal.open) return;
        if (!Array.isArray(rows)) throw Error("Unexpected console response.");
        changeSource(k, rows);
      } catch (err) {
        form.querySelector("button").disabled = false;
        form.querySelector("p").textContent = err.message;
      }
    };
};
modal.onclose = () => {
  if (modal.open) return;
  serial++;
  $("#content").replaceChildren();
};
$("#close").onclick = () => modal.close();
$("#patch").onclick = () => inspect(data[selected]);
$("#next").onclick = () => {
  selected = (selected + 1) % data.length;
  stream();
};
$("#query").oninput = $("#filter").onchange = table;
$("#sort").onclick = () => {
  direction = direction === 1 ? -1 : 1;
  $("#sort").textContent = "Duration " + (direction === 1 ? "↑" : "↓");
  table();
};
$("#metric").onchange = chart;
window.onhashchange = render;
window.onresize = chart;
async function refresh() {
  if (!key || loading || document.hidden) return;
  const current = session;
  loading = $("#refresh").disabled = true;
  try {
    const rows = await api("", key);
    if (current !== session) return;
    if (!Array.isArray(rows)) throw Error("Unexpected console response.");
    const selectedId = data[selected]?.id;
    selected = Math.max(0, rows.findIndex(r => r.id === selectedId));
    data = rows;
    $("#notice").textContent = "";
    render();
  } catch (err) {
    if (current === session)
      $("#notice").textContent = "Showing last snapshot. " + err.message;
  } finally {
    if (current === session) loading = $("#refresh").disabled = false;
  }
}
$("#refresh").onclick = refresh;
document.addEventListener("visibilitychange", refresh);
setInterval(refresh, 15000);
render();
