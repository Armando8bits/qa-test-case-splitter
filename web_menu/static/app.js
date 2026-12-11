"use strict";

const $ = (id) => document.getElementById(id);
let jsonText = null;
let protoName = null;
let totalCases = 0;

function show(el, visible) { el.hidden = !visible; }

function message(text, kind) {
  const el = $("msg");
  el.textContent = text || "";
  el.className = kind || "";
  show(el, !!text);
}

async function api(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Error desconocido");
  return data;
}

function renderSummary(s) {
  const items = [
    ["SP objetivo", s.sp_objetivo], ["Base de datos", s.base_datos],
    ["Endpoint REST", s.endpoint], ["Host gRPC", s.grpc_host],
    ["Total casos", s.total_casos], ["Total grupos", s.total_grupos],
    ["Base URL", s.base_url], ["Método gRPC", s.grpc_service_method],
    ["Archivo .proto", s.proto_filename], ["Microservicio", s.microservicio],
    ["Fecha de generación", s.fecha_generacion],
  ];
  const list = $("summary-list");
  list.replaceChildren();
  for (const [k, v] of items) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v ?? "-";
    list.append(dt, dd);
  }
}

function renderNames() {
  const count = Math.max(1, Math.min(totalCases, parseInt($("count").value, 10) || 1));
  const box = $("names");
  const old = [...box.querySelectorAll("input")].map((i) => i.value);
  box.replaceChildren();
  for (let i = 0; i < count; i++) {
    const wrap = document.createElement("label");
    wrap.className = "field";
    wrap.textContent = `Nombre tester ${i + 1}`;
    const input = document.createElement("input");
    input.type = "text";
    input.value = old[i] || `Tester ${i + 1}`;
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
    $("count").max = totalCases;
    $("count").value = Math.min(parseInt($("count").value, 10) || 1, totalCases);
    renderNames();
    show($("summary"), true); show($("testers"), true);
    message("Archivo cargado y validado correctamente.", "success");
  } catch (err) {
    message(err.message, "error");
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

$("generate").addEventListener("click", async () => {
  const btn = $("generate");
  const testers = [...$("names").querySelectorAll("input")].map((i) => i.value.trim());
  btn.disabled = true; btn.textContent = "Generando...";
  try {
    const data = await api("/api/generate", { json_text: jsonText, proto_name: protoName, testers });
    renderResult(data);
    message("Artefactos generados correctamente.", "success");
  } catch (err) {
    message(err.message, "error");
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
