"use strict";

const $ = (id) => document.getElementById(id);
let jsonText = null;
let protoName = null;
const GROUPS_TIP =
  "Cada caso de prueba pertenece a un grupo (escenario funcional), indicado en su campo \"grupo\". " +
  "Este valor no se calcula: se lee tal cual de metadata.total_grupos del JSON, o es 0 si no viene. " +
  "El reparto entre testers no usa los grupos: es secuencial, por orden de aparición.";
const MIN_TESTERS = 2;
const MAX_NAME_LENGTH = 40;   // igual que en el servidor   // con un solo tester no tiene sentido repartir
let totalCases = 0;

function show(el, visible) { el.hidden = !visible; }
function setOpen(el, open) { el.open = open; }

function message(text, kind) {
  const el = $("msg");
  $("msg-text").textContent = text || "";
  el.className = kind || "";
  show(el, !!text);
}

function showModal(title, text, detail) {
  $("modal-title").textContent = title;
  $("modal-text").replaceChildren(...text);
  $("modal-detail").textContent = detail || "";
  if (!$("modal").open) $("modal").showModal();
}

function code(t) { const c = document.createElement("code"); c.textContent = t; return c; }

// Error de red: el servidor no responde (cerrado, caído o puerto cambiado).
function connectionError(cause) {
  const err = new Error("No se pudo conectar con el servidor.");
  err.connection = true;
  err.detail = `Detalle técnico: ${cause && cause.message ? cause.message : cause}`;
  return err;
}

function handleError(err) {
  if (err.connection) {
    message("");
    showModal("No se pudo conectar con el servidor", [
      "El servidor local no responde; es posible que se haya cerrado. Vuelve a iniciarlo con ",
      code("python web_menu/main.py"),
      " y recarga esta página, o usa el modo CLI: ",
      code("python cli_menu/main.py"),
      ".",
    ], err.detail);
  } else {
    message(err.message, "error");
  }
}

async function api(path, payload) {
  let res;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (e) {
    throw connectionError(e);
  }
  let data;
  try { data = await res.json(); } catch (e) { throw connectionError(e); }
  if (!res.ok) throw new Error(data.error || "Error desconocido");
  return data;
}

function renderSummary(s) {
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  let tipId = 0;
  const stat = (label, value, tip) => {
    const box = el("div", "stat");
    const labelEl = el("span", "stat-label", label);
    if (tip) {   // icono "?" con tooltip explicativo (hover y foco de teclado)
      const id = `tip-${++tipId}`;
      const info = el("span", "info", "?");
      info.tabIndex = 0;
      info.setAttribute("role", "button");
      info.setAttribute("aria-label", `Qué significa: ${label}`);
      info.setAttribute("aria-describedby", id);
      const bubble = el("span", "tip", tip);
      bubble.id = id;
      bubble.setAttribute("role", "tooltip");
      info.append(bubble);
      labelEl.append(info);
    }
    box.append(el("span", "stat-value", value ?? "-"), labelEl);
    return box;
  };
  const group = (title, rows) => {
    const box = el("div", "group");
    box.append(el("h3", "", title));
    for (const [label, value, mono] of rows) {
      const row = el("div", "row");
      row.append(el("span", "row-label", label), el("span", mono ? "row-value mono" : "row-value", value || "-"));
      box.append(row);
    }
    return box;
  };

  const list = $("summary-list");
  list.replaceChildren();
  const stats = el("div", "stats");
  stats.append(stat("Casos de prueba", s.total_casos), stat("Grupos", s.total_grupos, GROUPS_TIP));
  const groups = el("div", "groups");
  groups.append(
    group("Origen", [
      ["SP objetivo", s.sp_objetivo, true],
      ["Base de datos", s.base_datos],
      ["Microservicio", s.microservicio],
      ["Fecha de generación", s.fecha_generacion],
    ]),
    group("Conexión", [
      ["Endpoint REST", s.endpoint, true],
      ["Base URL", s.base_url, true],
      ["Host gRPC", s.grpc_host, true],
      ["Método gRPC", s.grpc_service_method, true],
      ["Archivo .proto", s.proto_filename, true],
    ]),
  );
  list.append(stats, groups);
}

function renderNames() {
  const count = Math.max(MIN_TESTERS, Math.min(totalCases, parseInt($("count").value, 10) || MIN_TESTERS));
  const box = $("names");
  box.classList.toggle("scroll", count > 9);   // más de 9 nombres: contenedor con scroll
  // Se añaden/quitan solo las casillas que sobran o faltan: así no se pierde el foco ni lo escrito.
  while (box.children.length > count) box.lastElementChild.remove();
  for (let i = box.children.length; i < count; i++) {
    const wrap = document.createElement("label");
    wrap.className = "field";
    wrap.append(`Nombre tester ${i + 1}`);
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = MAX_NAME_LENGTH;
    input.value = `Tester ${i + 1}`;
    wrap.append(input);
    box.append(wrap);
  }
}

async function tryParse() {
  show($("summary"), false); show($("testers"), false); show($("result"), false);
  if (jsonText === null || protoName === null) {
    message(jsonText === null && protoName === null
      ? "Esperando el archivo JSON y el archivo .proto." : "Falta cargar el otro archivo.");
    return;
  }
  try {
    const s = await api("/api/parse", { json_text: jsonText, proto_name: protoName });
    totalCases = s.total_casos;
    renderSummary(s);
    if (totalCases < MIN_TESTERS) {
      message(`El archivo tiene ${totalCases} caso(s); se necesitan al menos ${MIN_TESTERS} para repartir entre testers.`, "error");
      return;
    }
    $("count").max = totalCases;
    $("count").value = Math.max(MIN_TESTERS, Math.min(parseInt($("count").value, 10) || MIN_TESTERS, totalCases));
    renderNames();
    $("summary-hint").textContent = `${s.sp_objetivo} · ${s.total_casos} casos · ${s.total_grupos} grupos`;
    $("testers-hint").textContent = "";
    show($("summary"), true); show($("testers"), true);
    setOpen($("summary"), false);   // paso hecho: se pliega
    setOpen($("testers"), true);    // siguiente paso: se abre
    message("Archivo cargado y validado correctamente.", "success");
  } catch (err) {
    handleError(err);
  }
}

$("json").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  jsonText = f ? await f.text() : null;
  e.target.parentElement.classList.toggle("ok", !!f);
  tryParse();
});

$("proto").addEventListener("change", (e) => {
  const f = e.target.files[0];
  protoName = f ? f.name : null;
  e.target.parentElement.classList.toggle("ok", !!f);
  tryParse();
});

$("count").addEventListener("input", renderNames);
$("count").addEventListener("change", () => {   // normaliza el número mostrado al rango válido
  const n = Math.max(MIN_TESTERS, Math.min(totalCases, parseInt($("count").value, 10) || MIN_TESTERS));
  $("count").value = n;
  renderNames();
});

$("generate").addEventListener("click", async () => {
  const btn = $("generate");
  const testers = [...$("names").querySelectorAll("input")].map((i) => i.value.trim());
  btn.disabled = true; btn.textContent = "Generando...";
  try {
    const data = await api("/api/generate", { json_text: jsonText, proto_name: protoName, testers });
    renderResult(data);
    $("testers-hint").textContent = data.assignments.map((a) => a.tester).join(", ");
    $("result-hint").textContent = `${data.assignments.length} testers · ${data.files.length} archivos`;
    setOpen($("testers"), false);   // paso hecho: se pliega
    setOpen($("result"), true);     // siguiente paso: se abre
    if (data.warnings.length) {
      message("Artefactos generados. Aviso: " + data.warnings.join(" "), "warning");
    } else {
      message("Artefactos generados correctamente.", "success");
    }
  } catch (err) {
    handleError(err);
  } finally {
    btn.disabled = false; btn.textContent = "Generar artefactos";
  }
});

function renderResult(data) {
  const rows = $("rows");
  rows.replaceChildren();
  for (const a of data.assignments) {
    const tr = document.createElement("tr");
    for (const v of [a.tester, a.casos, a.primero, a.ultimo]) {
      const td = document.createElement("td"); td.textContent = v; tr.append(td);
    }
    rows.append(tr);
  }
  const labels = {
    "postman_collection.json": "Colección REST (Postman)",
    "distribucion_ejecucion_por_tester.zip": "Distribución TXT (ZIP)",
    "comandos_grpcurl_por_tester.zip": "Comandos gRPC (ZIP)",
    "casos_detallados_por_tester.zip": "Casos detallados (ZIP)",
  };
  const box = $("downloads");
  box.replaceChildren();
  for (const f of data.files) {
    const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: f.mime }));
    const a = document.createElement("a");
    a.href = url; a.download = f.name;
    const b = document.createElement("button");
    b.type = "button"; b.textContent = "Descargar " + (labels[f.name] || f.name);
    b.style.width = "100%";
    a.append(b);
    box.append(a);
  }
  show($("result"), true);
}

$("close").addEventListener("click", async () => {
  try { await fetch("/api/shutdown", { method: "POST" }); } catch (_) { /* ya cerrado */ }
  document.body.innerHTML = '<main><p class="muted">Servidor cerrado. Ya puedes cerrar esta pestaña.</p></main>';
});

$("msg-close").addEventListener("click", () => message(""));
$("modal-ok").addEventListener("click", () => $("modal").close());
