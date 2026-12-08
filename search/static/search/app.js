(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  const HISTORY_KEY = "qidiruv-tarixi";

  const state = { docs: [], selected: new Set(), pollTimer: null };

  // ---------------------------------------------------------------- yordamchilar
  function el(tag, attrs = {}, text = "") {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
    if (text) node.textContent = text;
    return node;
  }

  function formatSize(bytes) {
    if (bytes > 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + " MB";
    return Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  async function api(url, options = {}) {
    const resp = await fetch(url, {
      ...options,
      headers: { "X-CSRFToken": csrf, ...(options.headers || {}) },
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok && !data.errors) throw new Error(data.error || `Server xatosi (${resp.status})`);
    return data;
  }

  // ---------------------------------------------------------------- hujjatlar
  async function loadDocuments() {
    try {
      const data = await api("/api/hujjatlar/");
      state.docs = data.documents;
      const ids = new Set(state.docs.map((d) => d.id));
      [...state.selected].forEach((id) => ids.has(id) || state.selected.delete(id));
      renderDocuments();
    } catch (e) {
      console.error(e);
    }
    schedulePoll();
  }

  function schedulePoll() {
    clearTimeout(state.pollTimer);
    const busy = state.docs.some((d) => d.status === "pending" || d.status === "processing");
    if (busy) state.pollTimer = setTimeout(loadDocuments, 2000);
  }

  function renderDocuments() {
    const list = $("#doc-list");
    list.replaceChildren();
    const ready = state.docs.filter((d) => d.status === "ready").length;
    $("#doc-count").textContent = state.docs.length ? `${ready}/${state.docs.length} tayyor` : "";

    if (!state.docs.length) {
      list.append(el("li", { class: "muted" }, "Hali hujjat yuklanmagan."));
    }
    for (const d of state.docs) {
      const li = el("li", { class: "doc" });
      const top = el("div", { class: "doc-top" });
      const label = el("label");
      const cb = el("input", { type: "checkbox" });
      cb.checked = state.selected.has(d.id);
      cb.disabled = d.status !== "ready";
      cb.addEventListener("change", () => {
        cb.checked ? state.selected.add(d.id) : state.selected.delete(d.id);
        renderFilterNote();
      });
      label.append(cb, el("span", { class: "name" }, d.name));

      const actions = el("span", { class: "actions" });
      if (d.status === "error" || d.status === "ready") {
        const re = el("button", { title: "Qayta indekslash", type: "button" }, "↻");
        re.addEventListener("click", () => reindexDocument(d));
        actions.append(re);
      }
      const del = el("button", { title: "O'chirish", type: "button" }, "✕");
      del.addEventListener("click", () => deleteDocument(d));
      actions.append(del);
      top.append(label, actions);

      const meta = el("div", { class: "meta muted" });
      meta.append(el("span", { class: `status ${d.status}` }, d.status_label));
      if (d.page_count) meta.append(el("span", {}, `${d.page_count} sahifa`));
      meta.append(el("span", {}, formatSize(d.size)));
      if (d.ocr_pages) meta.append(el("span", { title: "Skanerlangan sahifalar OCR qilindi" }, `OCR: ${d.ocr_pages}`));

      li.append(top, meta);
      if (d.status === "processing" || d.status === "pending") {
        const p = el("progress", { max: "100" });
        p.value = d.progress;
        li.append(p);
      }
      if (d.status === "error" && d.error) li.append(el("div", { class: "error" }, d.error));
      list.append(li);
    }
    renderFilterNote();
  }

  function renderFilterNote() {
    const note = $("#filter-note");
    if (!state.selected.size) { note.hidden = true; return; }
    const names = state.docs.filter((d) => state.selected.has(d.id)).map((d) => d.name);
    note.textContent = `Faqat tanlangan hujjatlarda qidiriladi: ${names.join(", ")}`;
    note.hidden = false;
  }

  async function deleteDocument(d) {
    if (!confirm(`"${d.name}" hujjatini o'chirasizmi?`)) return;
    try {
      await api(`/api/hujjatlar/${d.id}/ochirish/`, { method: "POST" });
      state.selected.delete(d.id);
      await loadDocuments();
    } catch (e) {
      alert(e.message);
    }
  }

  async function reindexDocument(d) {
    await api(`/api/hujjatlar/${d.id}/qayta-indekslash/`, { method: "POST" });
    await loadDocuments();
  }

  // ---------------------------------------------------------------- yuklash
  function uploadFiles(files) {
    if (!files.length) return;
    const form = new FormData();
    [...files].forEach((f) => form.append("files", f));
    const bar = $("#upload-progress");
    const box = $("#upload-messages");
    box.replaceChildren();
    bar.hidden = false;
    bar.value = 0;

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/hujjatlar/yuklash/");
    xhr.setRequestHeader("X-CSRFToken", csrf);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) bar.value = (100 * e.loaded) / e.total; };
    xhr.onload = () => {
      bar.hidden = true;
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (_) { data = { errors: [`Server xatosi (${xhr.status})`] }; }
      (data.created || []).forEach((d) => box.append(el("p", { class: "ok" }, `✓ ${d.name} yuklandi, indekslanmoqda…`)));
      (data.errors || []).forEach((m) => box.append(el("p", { class: "err" }, `✕ ${m}`)));
      loadDocuments();
    };
    xhr.onerror = () => { bar.hidden = true; box.append(el("p", { class: "err" }, "Tarmoq xatosi")); };
    xhr.send(form);
  }

  function setupUpload() {
    const zone = $("#dropzone");
    const input = $("#file-input");
    input.addEventListener("change", () => { uploadFiles(input.files); input.value = ""; });
    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove("drag"); }));
    zone.addEventListener("drop", (e) => uploadFiles(e.dataTransfer.files));
  }

  // ---------------------------------------------------------------- qidiruv
  function scoreClass(p) { return p >= 70 ? "high" : p >= 45 ? "mid" : "low"; }

  function renderResults(data) {
    const list = $("#results");
    const tpl = $("#result-tpl");
    list.replaceChildren();
    const empty = $("#empty-state");

    if (!data.ready_documents) {
      $("#search-meta").textContent = "";
      empty.hidden = false;
      empty.querySelector("p").textContent = "Qidiruvga tayyor hujjat yo'q. PDF yuklang va indekslash tugashini kuting.";
      return;
    }
    if (!data.results.length) {
      empty.hidden = false;
      empty.querySelector("p").textContent = "Hech narsa topilmadi.";
      return;
    }
    empty.hidden = true;
    const meta = $("#search-meta");
    meta.textContent =
      `${data.results.length} ta natija · ${data.ready_documents} ta hujjat bo'yicha · ${data.took_ms} ms`;
    if (data.low_confidence) {
      meta.append(el("div", { class: "warn" },
        "Hujjatlarda bu so'rovga yaqin ma'noli joy topilmadi — quyidagilar faqat eng yaqin taxminlar."));
    }

    data.results.forEach((r, i) => {
      const node = tpl.content.cloneNode(true);
      const url = `/hujjatlar/${r.document_id}/fayl/#page=${r.page}`;
      node.querySelector(".rank").textContent = `${i + 1}.`;
      const name = node.querySelector(".doc-name");
      name.textContent = r.document_name;
      name.href = url;
      node.querySelector(".page").textContent = `${r.page}-sahifa`;
      const score = node.querySelector(".score");
      score.textContent = `${r.percent}%`;
      score.classList.add(scoreClass(r.percent));
      node.querySelector(".bar span").style.width = `${r.percent}%`;
      // snippet_html serverda html.escape qilingan, faqat <mark> qo'shilgan
      node.querySelector(".snippet").innerHTML = r.snippet_html;
      node.querySelector(".breakdown").textContent =
        `ma'no bo'yicha: ${r.semantic}% · so'zlar mosligi: ${r.lexical}%`;
      node.querySelector(".open-pdf").href = url;
      list.append(node);
    });
  }

  async function runSearch(query) {
    query = query.trim();
    if (!query) return;
    const btn = $("#search-btn");
    btn.disabled = true;
    $("#search-meta").textContent = "Qidirilmoqda…";
    const params = new URLSearchParams({ q: query });
    state.selected.forEach((id) => params.append("doc", id));
    history.replaceState(null, "", `?q=${encodeURIComponent(query)}`);
    try {
      const data = await api(`/api/qidiruv/?${params}`);
      renderResults(data);
      saveHistory(query);
    } catch (e) {
      $("#search-meta").textContent = e.message;
      $("#results").replaceChildren();
    } finally {
      btn.disabled = false;
    }
  }

  // ---------------------------------------------------------------- so'rovlar tarixi
  function loadHistory() {
    try { return JSON.parse(localStorage.getItem(HISTORY_KEY)) || []; } catch (_) { return []; }
  }

  function saveHistory(q) {
    const items = [q, ...loadHistory().filter((x) => x !== q)].slice(0, 6);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(items));
    renderHistory();
  }

  function renderHistory() {
    const box = $("#history");
    box.replaceChildren();
    loadHistory().forEach((q) => {
      const b = el("button", { type: "button" }, q);
      b.addEventListener("click", () => { $("#q").value = q; runSearch(q); });
      box.append(b);
    });
  }

  // ---------------------------------------------------------------- start
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); runSearch($("#q").value); });
  setupUpload();
  renderHistory();
  loadDocuments();
  const initial = new URLSearchParams(location.search).get("q");
  if (initial) { $("#q").value = initial; runSearch(initial); }
})();
