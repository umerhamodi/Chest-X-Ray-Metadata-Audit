"use strict";
const $ = id => document.getElementById(id);
const fmt = n => Number(n).toLocaleString("en-US");
let dashboard = null;
function element(tag, txt, cls) {
  const x = document.createElement(tag);
  if (txt !== undefined) x.textContent = txt;
  if (cls) x.className = cls;
  return x;
}
function bar(value, max, clazz) {
  const rail = element("div", undefined, "rail " + (clazz || ""));
  const node = element("progress");
  node.max = Math.max(1, max);
  node.value = value;
  node.setAttribute("aria-label", "Record count");
  rail.append(node);
  return rail;
}
function labels() {
  if (!dashboard) return;
  const selected = $("split-filter").value;
  const totals = new Map();
  for (const row of dashboard.labels) {
    if (selected === "all" || row.split === selected) {
      totals.set(row.label, (totals.get(row.label) || 0) + row.images);
    }
  }
  const top = [...totals].sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0])).slice(0, 7);
  $("finding-bars").replaceChildren(...top.map(([label, count]) => {
    const row = element("div", undefined, "find");
    row.append(element("span", label), bar(count, top[0][1]), element("strong", fmt(count)));
    return row;
  }));
  if (!top.length) $("finding-bars").append(element("p", "Load the sample to see findings.", "note"));
}
function render(data) {
  dashboard = data;
  $("patients").textContent = fmt(data.counts.patients);
  $("images").textContent = fmt(data.counts.images);
  $("labels").textContent = fmt(data.counts.image_labels);
  $("rejected").textContent = fmt(data.counts.quarantine);
  const failed = data.orphan_rows || data.patient_overlap;
  $("integrity").className = "tag" + (failed ? " bad" : "");
  $("integrity").textContent = failed ? "INTEGRITY CHECK FAILED" : data.counts.patients ? "0 OVERLAP / 0 ORPHANS" : "NO DATA LOADED";
  $("splits").replaceChildren(...data.splits.map(s => {
    const c = element("div", undefined, "split-row");
    const hdr = element("div", undefined, "split-head");
    hdr.append(element("strong", s.split[0].toUpperCase()+s.split.slice(1)),
      element("span", fmt(s.patients)+" patients • "+fmt(s.images)+" images"));
    c.append(hdr, bar(s.patients, data.counts.patients, s.split));
    return c;
  }));
  $("reject-reasons").replaceChildren(...data.quarantine.map(r => {
    const row = element("div", undefined, "key-value");
    row.append(element("span", r.reason), element("strong", fmt(r.rows)));
    return row;
  }));
  if (!data.quarantine.length) $("reject-reasons").append(element("p", "No quarantined records.", "note"));
  $("history").replaceChildren(...data.history.map(run => {
    const row = element("tr");
    for (const val of [run.run + " · " + run.action, fmt(run.read), fmt(run.inserted), fmt(run.updated), fmt(run.unchanged), fmt(run.rejected)]) row.append(element("td", val));
    row.title = run.time;
    return row;
  }));
  if (!data.history.length) {
    const tr = element("tr"), td = element("td", "No runs yet.");
    td.colSpan = 6; tr.append(td); $("history").append(tr);
  }
  labels();
}
const buttons = [...document.querySelectorAll("[data-action]")];
async function update(action) {
  buttons.forEach(b => {b.disabled = true;});
  $("status").textContent = action ? "Running pipeline…" : "Reading warehouse…";
  try {
    const res = await fetch("/api/" + (action || "dashboard"), action ?
      {method:"POST", headers:{"X-Pipeline-Action":"dashboard"}} : {});
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Request failed.");
    render(data);
    const b = data.last_batch;
    $("status").textContent = b ?
      fmt(b.inserted)+" new · "+fmt(b.unchanged)+" unchanged · "+fmt(b.rejected)+" rejected"
      : "Warehouse empty. Load the synthetic sample to begin.";
  } catch(error) {
    $("status").textContent = error.message || "Unable to read warehouse.";
  } finally {
    buttons.forEach(b => {b.disabled = false;});
  }
}
buttons.forEach(b => b.addEventListener("click", () => update(b.dataset.action)));
$("split-filter").addEventListener("change", labels);
update();
