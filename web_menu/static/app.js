"use strict";

const $ = (id) => document.getElementById(id);
let jsonText = null;
let jsonName = null;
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

// Comando equivalente del modo CLI por parámetros, con las instrucciones básicas para Windows.
function buildCliInstructions(testers) {
  const json = jsonName || "ARCHIVO_CASOS.json";
  const proto = protoName || "ARCHIVO.proto";
  const cmd = `python cli_menu/main.py --json "RUTA\\${json}" --proto "RUTA\\${proto}" --testers "${testers.join(",")}"`;
  const lines = [
    "REPLICAR EL RESULTADO DESDE LA TERMINAL (MODO CLI)",
    "",
    "Requisitos: Python 3 instalado y los dos archivos de entrada (JSON y .proto).",
    "",
    "Pasos:",
    "  1. Abre la carpeta del proyecto (la que contiene la carpeta cli_menu).",
    "  2. Abre cmd o PowerShell en esa carpeta (en el Explorador: barra de direcciones, escribe cmd y Enter).",
    "  3. Reemplaza RUTA por la carpeta donde están tus archivos y ejecuta:",
    "",
    `     ${cmd}`,
    "",
    `  4. Los artefactos se guardan en la carpeta "output" del proyecto.`,
    "",
    `Testers usados: ${testers.join(", ")}`,
  ];
  return lines.join("\r\n");
}

// Los nombres de los campos actuales. Solo válido si testerNamesError() devuelve null.
function currentTesterNames() {
  return [...$("names").querySelectorAll("input")].map((i) => i.value.trim());
}

// Devuelve un mensaje si los nombres no sirven para la línea de comando, o null si sirven.
function testerNamesError() {
  const names = currentTesterNames();
  if (names.length < MIN_TESTERS) return `Indica al menos ${MIN_TESTERS} testers.`;
  const empty = names.indexOf("");
  if (empty !== -1) return `Falta el nombre del tester ${empty + 1}. Completa todos los nombres para descargar las instrucciones.`;
  const bad = names.find((n) => /[",%]/.test(n));
  if (bad) return `El nombre «${bad}» contiene coma, comillas o %, que no se pueden escribir en la línea de comando. Quítalos.`;
  return null;
}

// Descarga el .txt con las instrucciones. Devuelve el mensaje de error, o null si descargó.
// server: true ejecuta las mismas validaciones que "Generar artefactos" (lanza error si el servidor no responde).
async function downloadCliInstructions({ server }) {
  if (server) {
    const err = testerNamesError();
    if (err) return err;
    if (jsonText === null || protoName === null) return "Carga el archivo JSON y el .proto antes de descargar las instrucciones.";
    await api("/api/validate", { json_text: jsonText, proto_name: protoName, testers: currentTesterNames() });
  } else if ($("result").hidden) {
    // Sin servidor solo cuenta que la generación ya se hizo: el contenedor de resultados es visible.
    return "Primero genera los artefactos.";
  }
  // BOM UTF-8 para que el Bloc de notas y cmd muestren bien las tildes.
  const blob = new Blob(["﻿" + buildCliInstructions(currentTesterNames())], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = "instrucciones_cli.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return null;
}

function handleError(err) {
  if (err.connection) {
    message("");
    // Si ya hay resultados, se puede rescatar la configuración con el botón de descargas.
    const rescue = $("result").hidden ? [] : [
      " Para rescatar la configuración, pulsa «Descargar instrucciones CLI (.txt)» en la sección de descargas.",
    ];
    showModal("No se pudo conectar con el servidor", [
      "El servidor local no responde; es posible que se haya cerrado. Vuelve a iniciarlo con ",
      code("python web_menu/main.py"),
      " y recarga esta página, o usa el modo CLI: ",
      code("python cli_menu/main.py"),
      ".",
      ...rescue,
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

// Solo un botón CLI visible: el de testers antes de generar (o al cambiar nombres/cantidad),
// y el de descargas tras una generación correcta.
function setCliPlacement(afterGenerate) {
  show($("cli"), !afterGenerate);
  const inDownloads = document.querySelector("#downloads button.cli");
  if (inDownloads) show(inDownloads, afterGenerate);
}

async function tryParse() {
  show($("summary"), false); show($("testers"), false); show($("result"), false);
  setCliPlacement(false);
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
  jsonName = f ? f.name : null;
  e.target.parentElement.classList.toggle("ok", !!f);
  tryParse();
});

$("proto").addEventListener("change", (e) => {
  const f = e.target.files[0];
  protoName = f ? f.name : null;
  e.target.parentElement.classList.toggle("ok", !!f);
  tryParse();
});

$("count").addEventListener("input", () => { renderNames(); setCliPlacement(false); });
$("names").addEventListener("input", () => setCliPlacement(false));   // cambiar nombres invalida la generación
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
    setCliPlacement(true);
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

// Descarga el .zip con los cuatro archivos (un solo archivo, sin permisos de descargas múltiples).
function downloadBundle(f) {
  const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: f.mime }));
  const a = document.createElement("a");
  a.href = url; a.download = f.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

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
  const allBtn = document.createElement("button");
  allBtn.type = "button"; allBtn.className = "all";
  allBtn.textContent = "Descargar todo (.zip)";
  allBtn.addEventListener("click", () => downloadBundle(data.bundle));
  box.append(allBtn);
  const cliBtn = document.createElement("button");
  cliBtn.type = "button"; cliBtn.className = "cli";
  cliBtn.textContent = "Descargar instrucciones CLI (.txt)";
  cliBtn.addEventListener("click", onCliClick);
  box.append(cliBtn);
  show($("result"), true);
}

// Botones CLI de la sección de testers y de descargas: solo descargan si pasan las validaciones de generación.
async function onCliClick() {
  try {
    const err = await downloadCliInstructions({ server: true });
    if (err) message(err, "error");
  } catch (e) {
    if (!e.connection || $("result").hidden) return handleError(e);
    // Servidor caído con resultados ya generados: se rescata la configuración sin servidor.
    const err = await downloadCliInstructions({ server: false });
    if (err) message(err, "error");
    else message("El servidor no responde; las instrucciones se descargaron con la configuración ya generada.", "warning");
  }
}
$("cli").addEventListener("click", onCliClick);

$("close").addEventListener("click", async () => {
  try { await fetch("/api/shutdown", { method: "POST" }); } catch (_) { /* ya cerrado */ }
  document.body.innerHTML = '<main><p class="muted">Servidor cerrado. Ya puedes cerrar esta pestaña.</p></main>';
});

$("msg-close").addEventListener("click", () => message(""));
$("modal-ok").addEventListener("click", () => $("modal").close());
