"use strict";

const $ = (id) => document.getElementById(id);
const TYPES = { invoice: "Invoice", receipt: "Receipt", purchase_order: "Purchase order", unknown: "Unknown document" };
const TAGS = { pass: "Passed", warn: "Review", fail: "Failed" };
let current = null;   // last server response, edited in place
let requestId = 0;    // ignores answers to requests that were superseded

/** Create an element. Text goes through textContent, so document content cannot inject HTML. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function show(text, kind = "") {
  $("message").textContent = text;
  $("message").className = "message " + kind;
  $("message").hidden = false;
  $("result").hidden = true;
}

async function call(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("The server is not responding. Check that python server.py is still running.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The request failed.");
  return body;
}

async function extract(url, options, sampleFile) {
  const id = ++requestId;
  for (const b of $("samples").querySelectorAll("button")) b.setAttribute("aria-current", b.dataset.file === sampleFile);
  $("paper").replaceChildren(el("p", { className: "empty", textContent: "Opening the document" }));
  show("Reading, extracting and checking", "busy");
  try {
    const result = await call(url, options);
    if (id !== requestId) return;
    current = result;
    $("message").hidden = true;
    $("result").hidden = false;
    renderPaper();
    renderSteps();
    renderFields();
    renderReport();
  } catch (error) {
    if (id !== requestId) return;
    $("paper").replaceChildren();
    show(error.message, "error");
  }
}

function upload(file) {
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  form.append("engine", $("engine").value);
  extract("/api/extract", { method: "POST", body: form });
}

function renderPaper() {
  const pages = current.previews.map((src, i) => {
    const img = el("img", { src, alt: `Page ${i + 1} of ${current.file}` });
    img.onload = () => img.classList.toggle("narrow", img.naturalWidth < 800);
    return img;
  });
  $("paper").replaceChildren(...(pages.length ? pages : [el("pre", { textContent: current.text })]));
  $("paper").scrollTop = 0;
}

function renderSteps() {
  $("steps").replaceChildren(...current.steps.map((s) =>
    el("li", {}, el("b", { textContent: s.name }),
      el("span", { textContent: s.detail, className: s.ok ? "" : "bad" }),
      el("time", { textContent: s.seconds.toFixed(2) + " s" }))));
}

// --- Editable fields -------------------------------------------------------

function read(path) {
  return path.split(".").reduce((node, key) => node?.[key], current.data);
}

function write(path, value) {
  const keys = path.split(".");
  const last = keys.pop();
  keys.reduce((node, key) => node[key], current.data)[last] = value;
}

function input(path, numeric = false, label = "") {
  const value = read(path);
  const node = el("input", { className: "v" + (numeric ? " num" : ""), value: value ?? "" });
  if (numeric) {
    node.inputMode = "decimal";
    if (value != null && !path.endsWith("quantity")) node.value = value.toFixed(2);
  }
  if (label) node.setAttribute("aria-label", label);
  node.dataset.path = path;
  node.onchange = () => {
    const text = node.value.trim();
    const parsed = numeric ? Number(text.replace(/,/g, "")) : text;
    if (numeric && text && !Number.isFinite(parsed)) {
      node.value = read(path) ?? "";
      return;
    }
    write(path, text === "" ? (path.endsWith("description") ? "" : null) : parsed);
    // The printed text no longer applies once a person overrides a date.
    if (path === "issue_date" || path === "due_date") write(path + "_raw", null);
    revalidate();
  };
  return node;
}

function field(label, path, wide = false) {
  return el("label", { className: wide ? "wide" : "" }, label, input(path));
}

function renderFields() {
  const type = el("select", { className: "v" },
    ...Object.entries(TYPES).map(([value, text]) => el("option", { value, textContent: text })));
  type.value = current.data.document_type;
  type.dataset.path = "document_type";
  type.onchange = () => { write("document_type", type.value); revalidate(); };

  const isOrder = current.data.document_type === "purchase_order";
  const grid = el("div", { className: "grid" },
    el("label", {}, "Document type", type), field("Document number", "document_number"),
    field("Issue date", "issue_date"), field(isOrder ? "Delivery date" : "Due date", "due_date"),
    field("Vendor", "vendor.name"), field("Vendor tax ID", "vendor.tax_id"),
    field("Vendor address", "vendor.address", true),
    field("Customer", "customer.name"), field("Customer tax ID", "customer.tax_id"),
    field("Customer address", "customer.address", true),
    field("Reference number", "reference_number"), field("Currency", "currency"),
    field("Payment method", "payment_method"));

  const columns = [["description", "Description"], ["sku", "Code"], ["quantity", "Qty"], ["unit_price", "Unit price"], ["amount", "Amount"]];
  const table = el("table", {},
    el("thead", {}, el("tr", {}, ...columns.map(([, text], i) => el("th", { textContent: text, className: i > 1 ? "num" : "" })))),
    el("tbody", {}, ...current.data.line_items.map((_, row) =>
      el("tr", {}, ...columns.map(([key, text], i) =>
        el("td", {}, input(`line_items.${row}.${key}`, i > 1, `${text}, line ${row + 1}`)))))));

  const sums = [["Subtotal", "subtotal"], ["Discount", "discount"],
    [current.data.tax_included ? "Tax (included)" : "Tax", "tax"], ["Shipping", "shipping"], ["Rounding", "rounding"], ["Total", "total"]];
  const sum = el("div", { className: "sum" }, ...sums.map(([label, key]) =>
    el("label", { className: key === "total" ? "grand" : "" }, label, input(key, true))));

  $("tab-fields").replaceChildren(grid,
    el("h2", { textContent: `Line items (${current.data.line_items.length})` }),
    current.data.line_items.length ? el("div", { className: "scroll" }, table) : el("p", { className: "note", textContent: "No line items were found." }),
    sum);
}

// --- Checks ----------------------------------------------------------------

function renderReport() {
  const { status, checks, passed, warnings, failures } = current.validation;
  const headline = {
    valid: `All ${passed} checks passed`,
    needs_review: `${warnings} ${warnings === 1 ? "value needs" : "values need"} a look`,
    invalid: `${failures} ${failures === 1 ? "check" : "checks"} failed`,
  }[status];
  const issues = checks.filter((c) => c.status !== "pass");
  $("verdict").className = "verdict " + status;
  $("verdict").replaceChildren(el("strong", { textContent: headline }),
    ...(issues.length ? [el("ul", {}, ...issues.map((c) => el("li", { textContent: c.message })))] : []));

  $("tab-checks").replaceChildren(...[...issues, ...checks.filter((c) => c.status === "pass")].map((c) =>
    el("div", { className: "check" },
      el("span", { className: "tag " + c.status, textContent: TAGS[c.status] }),
      el("strong", { textContent: c.label }), el("p", { textContent: c.message }))));

  const flagged = {};
  for (const c of issues) for (const f of c.fields) if (flagged[f] !== "fail") flagged[f] = c.status;
  for (const node of $("tab-fields").querySelectorAll("[data-path]")) {
    node.classList.remove("warn", "fail");
    if (flagged[node.dataset.path]) node.classList.add(flagged[node.dataset.path]);
  }
  $("tab-json").textContent = exportJson();
}

async function revalidate() {
  const target = current;
  try {
    const report = await call("/api/validate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ data: target.data, text: target.text }),
    });
    if (target !== current) return;
    current.validation = report;
    renderReport();
  } catch (error) {
    if (target === current) show(error.message, "error");
  }
}

function exportJson() {
  const { file, engine, data, validation } = current;
  return JSON.stringify({ file, engine, data, validation }, null, 2);
}

// --- Wiring ----------------------------------------------------------------

for (const tab of document.querySelectorAll("[role=tab]")) {
  tab.onclick = () => {
    for (const other of document.querySelectorAll("[role=tab]")) {
      other.setAttribute("aria-selected", other === tab);
      $("tab-" + other.dataset.tab).hidden = other !== tab;
    }
  };
}

$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(exportJson());
    $("copy").textContent = "Copied";
  } catch {
    $("copy").textContent = "Copy failed";
  }
  setTimeout(() => { $("copy").textContent = "Copy JSON"; }, 1500);
};

$("download").onclick = () => {
  const url = URL.createObjectURL(new Blob([exportJson()], { type: "application/json" }));
  el("a", { href: url, download: current.file.replace(/\.[^.]+$/, "") + ".json" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

$("file").onchange = (event) => { upload(event.target.files[0]); event.target.value = ""; };
for (const type of ["dragover", "drop"]) document.addEventListener(type, (e) => e.preventDefault());
$("drop").addEventListener("dragover", () => $("drop").classList.add("over"));
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
document.addEventListener("drop", (event) => { $("drop").classList.remove("over"); upload(event.dataTransfer.files[0]); });

call("/api/info").then((info) => {
  $("engineNote").textContent = info.gemini_ready ? `Gemini ready (${info.model})` : "No Gemini key set, using offline rules";
  $("engine").querySelector("[value=gemini]").disabled = !info.gemini_ready;
  $("samples").replaceChildren(...info.samples.map(({ file, label }) => {
    const button = el("button", { textContent: label });
    button.dataset.file = file;
    button.onclick = () => extract(`/api/samples/${encodeURIComponent(file)}?engine=${$("engine").value}`, { method: "POST" }, file);
    return el("li", {}, button);
  }));
  const wanted = new URLSearchParams(location.search).get("sample");
  if (wanted) $("samples").querySelector(`[data-file="${CSS.escape(wanted)}"]`)?.click();
}).catch((error) => show(error.message, "error"));
