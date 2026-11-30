const savedCasesKey = "cybercomunidad:saved-cases";
const densityKey = "cybercomunidad:feed-density";
const analysisHistoryKey = "cybercomunidad:analysis-history";
let selectedPostIndex = -1;

function showToast(message, kind = "success") {
  const region = document.getElementById("toast-region");
  if (!region) return;
  const toast = document.createElement("div");
  toast.className = `app-toast ${kind === "error" ? "toast-error" : ""}`;
  toast.textContent = message;
  region.append(toast);
  window.setTimeout(() => toast.remove(), 3200);
}

function getSavedCases() {
  try {
    const saved = JSON.parse(localStorage.getItem(savedCasesKey) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

function updateSavedPosts() {
  const saved = new Set(getSavedCases().map(String));
  document.querySelectorAll("[data-save-case]").forEach((button) => {
    const isSaved = saved.has(button.dataset.saveCase);
    button.classList.toggle("is-saved", isSaved);
    button.textContent = isSaved ? "★ Guardado" : "☆ Guardar";
  });
  if (document.body.dataset.savedOnly === "true") {
    document.querySelectorAll("[data-case-post]").forEach((post) => {
      post.hidden = !saved.has(post.dataset.casePost);
    });
  }
}

document.addEventListener("DOMContentLoaded", updateSavedPosts);

function initializeChecklists() {
  document.querySelectorAll("[data-checklist]").forEach((checklist) => {
    const key = `cybercomunidad:checklist:${checklist.dataset.checklist}`;
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(key) || "{}"); } catch { saved = {}; }
    const checks = [...checklist.querySelectorAll("[data-checklist-item]")];
    checks.forEach((input, index) => {
      input.checked = Boolean(saved[index]);
      input.addEventListener("change", () => {
        saved[index] = input.checked;
        try { localStorage.setItem(key, JSON.stringify(saved)); } catch { showToast("No se pudo guardar el avance local.", "error"); }
        updateChecklistProgress(checklist, checks);
      });
    });
    updateChecklistProgress(checklist, checks);
  });
}

function updateChecklistProgress(checklist, checks) {
  const completed = checks.filter((input) => input.checked).length;
  const percent = checks.length ? Math.round(completed / checks.length * 100) : 0;
  const bar = checklist.querySelector("[data-checklist-progress]");
  const progress = checklist.querySelector(".checklist-progress");
  bar.style.width = `${percent}%`;
  bar.textContent = `${percent}%`;
  progress.setAttribute("aria-valuenow", String(percent));
  checklist.querySelector("[data-checklist-status]").textContent =
    `${percent}% completado · avance guardado en este navegador`;
}

function initializeDensity() {
  const feed = document.querySelector(".reddit-post-list");
  const toggle = document.querySelector("[data-density-toggle]");
  if (!feed || !toggle) return;
  const apply = (compact) => {
    feed.classList.toggle("is-compact", compact);
    toggle.setAttribute("aria-pressed", String(compact));
    toggle.textContent = compact ? "▦ Vista amplia" : "▤ Vista compacta";
  };
  let compact = false;
  try { compact = localStorage.getItem(densityKey) === "compact"; } catch { compact = false; }
  apply(compact);
  toggle.addEventListener("click", () => {
    const compact = !feed.classList.contains("is-compact");
    try { localStorage.setItem(densityKey, compact ? "compact" : "cards"); } catch { /* preference remains available for this page */ }
    apply(compact);
  });
}

function initializeReactions() {
  document.querySelectorAll("[data-reaction-group]").forEach((group) => {
    let selected = [];
    try { selected = JSON.parse(localStorage.getItem(`cybercomunidad:reactions:${group.dataset.reactionGroup}`) || "[]"); } catch { selected = []; }
    group.querySelectorAll("[data-reaction]").forEach((button) => {
      const active = selected.includes(button.dataset.reaction);
      button.classList.toggle("is-selected", active);
      button.querySelector("[data-reaction-count]").textContent = active ? "1" : "0";
    });
  });
}

function initializeAnalysisHistory() {
  const form = document.querySelector('form[action="/ia/analizar-incidente"]');
  const list = document.getElementById("analysis-history");
  let history = [];
  try { history = JSON.parse(localStorage.getItem(analysisHistoryKey) || "[]"); } catch { history = []; }
  if (form) {
    form.addEventListener("submit", () => {
      const text = form.elements.experiencia_usuario.value.trim();
      if (!text) return;
      history = [{ text, date: new Date().toLocaleString() }, ...history.filter((item) => item.text !== text)].slice(0, 8);
      try { localStorage.setItem(analysisHistoryKey, JSON.stringify(history)); } catch { showToast("No se pudo guardar el historial local.", "error"); }
    });
  }
  if (list) {
    list.replaceChildren();
    history.forEach((item) => {
      const li = document.createElement("li");
      const description = document.createElement("span");
      description.textContent = `${item.date} · ${item.text.slice(0, 110)}`;
      const link = document.createElement("a");
      const params = new URLSearchParams({ borrador: item.text, titulo: "Análisis asistido por IA" });
      link.href = `/comunidad?${params}`;
      link.textContent = "Escalar";
      li.append(description, link);
      list.append(li);
    });
  }
  const escalate = document.querySelector(".escalate-link");
  const analyzedText = form?.elements.experiencia_usuario.value;
  if (escalate && analyzedText) {
    const params = new URLSearchParams({ borrador: analyzedText, titulo: "Análisis asistido por IA" });
    escalate.href = `/comunidad?${params}`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initializeChecklists();
  initializeDensity();
  initializeReactions();
  initializeAnalysisHistory();
  const params = new URLSearchParams(window.location.search);
  try {
    if (localStorage.getItem("cybercomunidad:projector") === "on") {
      document.body.classList.add("projector-mode");
      document.querySelector("[data-projector-toggle]")?.setAttribute("aria-pressed", "true");
    }
  } catch { /* projector toggle remains available during this visit */ }
  const draft = params.get("borrador");
  if (draft) {
    const composer = document.getElementById("crear-publicacion");
    const description = composer?.querySelector('textarea[name="experiencia"]');
    const title = composer?.querySelector('input[name="titulo"]');
    if (composer && description) {
      composer.open = true;
      description.value = draft;
      if (title && params.get("titulo")) title.value = params.get("titulo");
      composer.querySelector('input[name="usuario"]')?.focus({ preventScroll: true });
      showToast("Borrador de análisis preparado; revisa y completa antes de publicar.");
    }
  }
  const challenge = document.querySelector("[data-weekly-challenge]");
  if (challenge) {
    const week = new Date();
    const quizKey = `cybercomunidad:quiz:${week.getUTCFullYear()}-${getIsoWeek(week)}`;
    let answered = false;
    try { answered = Boolean(localStorage.getItem(quizKey)); } catch { answered = false; }
    if (answered) challenge.classList.add("quiz-completed");
    challenge.querySelectorAll("[data-quiz-choice]").forEach((button) => {
      button.addEventListener("click", () => {
        const correct = button.dataset.quizChoice === "phishing";
        challenge.querySelector("[data-quiz-feedback]").textContent = correct
          ? "Correcto: las señales apuntan a phishing."
          : "No es legítimo: identifica las señales de suplantación.";
        challenge.querySelector("[data-quiz-clues]").hidden = false;
        challenge.classList.add("quiz-completed");
        challenge.querySelectorAll("[data-quiz-choice]").forEach((choice) => { choice.disabled = true; });
        try { localStorage.setItem(quizKey, correct ? "correct" : "reviewed"); } catch { /* quiz still works for this view */ }
        showToast(correct ? "Reto completado: bien identificado." : "Pistas reveladas. Repasa antes de compartir datos.");
      });
    });
  }
  document.querySelectorAll(".duplicate-suggestions").forEach((box) => {
    const title = box.closest("form")?.querySelector('input[name="titulo"]');
    if (!title) return;
    let timer;
    title.addEventListener("input", () => {
      window.clearTimeout(timer);
      box.hidden = true;
      if (title.value.trim().length < 6) return;
      timer = window.setTimeout(async () => {
        box.innerHTML = '<span class="skeleton-line"></span><span class="skeleton-line"></span>';
        box.hidden = false;
        try {
          const response = await fetch(`/comunidad/casos/similares?titulo=${encodeURIComponent(title.value.trim())}`, { headers: { Accept: "application/json" } });
          if (!response.ok) throw new Error("No se pudieron consultar casos similares.");
          const similar = await response.json();
          box.replaceChildren();
          if (!similar.length) {
            box.textContent = "No encontramos reportes parecidos; puedes continuar.";
            return;
          }
          const heading = document.createElement("strong");
          heading.textContent = "Posibles reportes relacionados:";
          box.append(heading);
          similar.forEach((item) => {
            const link = document.createElement("a");
            link.href = item.url;
            link.textContent = `${item.titulo} · ${item.subcomunidad}${item.resuelto ? " · posible resuelto" : ""}`;
            box.append(link);
          });
        } catch {
          box.textContent = "No se pudo completar la sugerencia; puedes publicar de todas formas.";
        }
      }, 350);
    });
  });
});

function getIsoWeek(date) {
  const utc = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()));
  const day = utc.getUTCDay() || 7;
  utc.setUTCDate(utc.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1));
  return String(Math.ceil((((utc - yearStart) / 86400000) + 1) / 7)).padStart(2, "0");
}

document.addEventListener("click", async (event) => {
  const saveButton = event.target.closest("[data-save-case]");
  if (saveButton) {
    const saved = new Set(getSavedCases().map(String));
    const id = saveButton.dataset.saveCase;
    if (saved.has(id)) saved.delete(id);
    else saved.add(id);
    try {
      localStorage.setItem(savedCasesKey, JSON.stringify([...saved]));
      updateSavedPosts();
      showToast(saved.has(id) ? "Publicación guardada en este navegador." : "Publicación quitada de guardados.");
    } catch {
      showToast("El navegador no permitió guardar esta publicación.", "error");
    }
    return;
  }

  const savedFilter = event.target.closest("[data-saved-filter]");
  if (savedFilter) {
    const active = document.body.dataset.savedOnly === "true";
    document.body.dataset.savedOnly = String(!active);
    savedFilter.classList.toggle("selected", !active);
    updateSavedPosts();
    return;
  }

  const replyButton = event.target.closest("[data-reply-to]");
  if (replyButton) {
    const form = document.getElementById("reply-form");
    if (!form) return;
    form.elements.parent_id.value = replyButton.dataset.replyTo;
    const context = form.querySelector(".reply-context");
    const notice = context.querySelector(".replying-to");
    context.hidden = false;
    const authorEl = replyButton.closest(".reddit-comment")?.querySelector(".reddit-comment-meta .username, .reddit-comment-meta strong");
    notice.textContent = authorEl ? `Respondiendo a ${authorEl.textContent.trim()}` : "Respondiendo al comentario";
    form.scrollIntoView({ behavior: "smooth", block: "center" });
    form.querySelector('textarea[name="consejo_o_solucion"]').focus({ preventScroll: true });
    return;
  }

  const cancelReply = event.target.closest("[data-cancel-reply]");
  if (cancelReply) {
    const form = document.getElementById("reply-form");
    form.elements.parent_id.value = "";
    form.querySelector(".reply-context").hidden = true;
    form.querySelector('textarea[name="consejo_o_solucion"]').focus();
    return;
  }

  const threadToggle = event.target.closest("[data-toggle-thread]");
  if (threadToggle) {
    const body = threadToggle.closest(".reddit-comment-body");
    const branch = body?.querySelector(":scope > [data-thread-branch], :scope > .quarantine-warning > .quarantined-content > [data-thread-branch]");
    if (branch) {
      const collapsed = branch.hidden;
      branch.hidden = !collapsed;
      threadToggle.setAttribute("aria-expanded", String(collapsed));
      threadToggle.textContent = collapsed ? "⌄ Ocultar hilo" : "› Mostrar hilo";
      showToast(collapsed ? "Hilo expandido." : "Hilo contraído.");
    }
    return;
  }

  const copyButton = event.target.closest("[data-copy-recommendation]");
  if (copyButton) {
    const body = copyButton.closest(".reddit-comment-body");
    const paragraph = body?.querySelector(":scope > p, :scope > .quarantine-warning > .quarantined-content > p");
    const text = paragraph ? paragraph.textContent.trim() : "";
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      showToast("Recomendación copiada.");
    } catch {
      showToast("No fue posible acceder al portapapeles.", "error");
    }
    return;
  }

  const reaction = event.target.closest("[data-reaction]");
  if (reaction) {
    const group = reaction.closest("[data-reaction-group]");
    const key = `cybercomunidad:reactions:${group.dataset.reactionGroup}`;
    let selected = [];
    try { selected = JSON.parse(localStorage.getItem(key) || "[]"); } catch { selected = []; }
    const value = reaction.dataset.reaction;
    selected = selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value];
    try { localStorage.setItem(key, JSON.stringify(selected)); } catch { showToast("No se pudo guardar la reacción local.", "error"); }
    reaction.classList.toggle("is-selected", selected.includes(value));
    reaction.querySelector("[data-reaction-count]").textContent = selected.includes(value) ? "1" : "0";
    showToast(selected.includes(value) ? `Reacción registrada: ${value}.` : "Reacción retirada.");
    return;
  }

  const profileButton = event.target.closest("[data-user-profile]");
  if (profileButton) {
    const drawer = document.getElementById("profile-drawer");
    const content = document.getElementById("profile-drawer-content");
    const backdrop = document.querySelector(".profile-drawer-backdrop");
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    backdrop.hidden = false;
    content.textContent = "Consultando actividad comunitaria…";
    try {
      const response = await fetch(`/comunidad/perfil/${encodeURIComponent(profileButton.dataset.userProfile)}`, { headers: { Accept: "application/json" } });
      const profile = await response.json();
      if (!response.ok) throw new Error(profile.detail || "No se pudo consultar el perfil.");
      const title = document.createElement("p");
      title.className = "eyebrow";
      title.textContent = "EXPEDIENTE DE ANALISTA";
      const name = document.createElement("h2");
      name.className = "username";
      name.textContent = `u/${profile.usuario}`;
      const rank = document.createElement("span");
      rank.className = "karma-badge";
      rank.textContent = `${profile.rango} · ${profile.karma} karma`;
      const progress = document.createElement("div");
      progress.className = "progress rank-progress profile-rank-progress";
      progress.setAttribute("role", "progressbar");
      progress.setAttribute("aria-valuemin", "0");
      progress.setAttribute("aria-valuemax", "100");
      progress.setAttribute("aria-valuenow", String(profile.progreso_pct));
      const progressBar = document.createElement("span");
      progressBar.className = "progress-bar";
      progressBar.style.width = `${profile.progreso_pct}%`;
      progress.append(progressBar);
      const progressLabel = document.createElement("small");
      progressLabel.textContent = `Faltan ${profile.faltan} karma para ${profile.siguiente_rango}`;
      const stats = document.createElement("p");
      stats.className = "profile-stats";
      stats.textContent = `${profile.casos} casos · ${profile.soluciones} respuestas · ${profile.soluciones_verificadas} verificadas`;
      const badges = document.createElement("div");
      badges.className = "profile-badges";
      profile.medallas.forEach((medal) => {
        const chip = document.createElement("span");
        chip.className = "badge";
        chip.textContent = medal;
        badges.append(chip);
      });
      const historyLink = document.createElement("a");
      historyLink.className = "button primary";
      historyLink.href = profile.historial_url;
      historyLink.textContent = "Ver historial del autor";
      content.replaceChildren(title, name, rank, progress, progressLabel, stats, badges, historyLink);
    } catch (error) {
      content.textContent = error.message;
      showToast(error.message, "error");
    }
    return;
  }

  const closeProfile = event.target.closest("[data-close-profile]");
  if (closeProfile) {
    const drawer = document.getElementById("profile-drawer");
    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    document.querySelector(".profile-drawer-backdrop").hidden = true;
    return;
  }

  const insertTemplate = event.target.closest("[data-insert-template]");
  if (insertTemplate) {
    const textarea = insertTemplate.closest("form").querySelector('textarea[name="experiencia"]');
    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    const addition = insertTemplate.dataset.insertTemplate.replaceAll("\\n", "\n");
    textarea.value = `${textarea.value.slice(0, start)}${addition}${textarea.value.slice(end)}`;
    textarea.focus();
    textarea.setSelectionRange(start + addition.length, start + addition.length);
    return;
  }

  const clearHistory = event.target.closest("[data-clear-analysis-history]");
  if (clearHistory) {
    try { localStorage.removeItem(analysisHistoryKey); } catch { showToast("No se pudo limpiar el historial local.", "error"); }
    document.getElementById("analysis-history")?.replaceChildren();
    showToast("Historial local eliminado.");
    return;
  }

  const chapter = event.target.closest("[data-video-chapter]");
  if (chapter) {
    const capsule = chapter.closest(".video-capsule, .knowledge-capsule");
    const frame = capsule?.querySelector("[data-chapter-frame]");
    if (frame) {
      const base = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(frame.dataset.videoId)}`;
      frame.src = `${base}?start=${encodeURIComponent(chapter.dataset.videoChapter)}&autoplay=1`;
      capsule.classList.add("video-playing");
      showToast(`Saltando al capítulo ${chapter.textContent.trim()}.`);
    }
    return;
  }

  const projectorToggle = event.target.closest("[data-projector-toggle]");
  if (projectorToggle) {
    const active = document.body.classList.toggle("projector-mode");
    projectorToggle.setAttribute("aria-pressed", String(active));
    try { localStorage.setItem("cybercomunidad:projector", active ? "on" : "off"); } catch { /* page preference remains active */ }
    showToast(active ? "Modo proyector activado." : "Modo proyector desactivado.");
    return;
  }

  const openShortcuts = event.target.closest("[data-open-shortcuts]");
  if (openShortcuts) {
    const modalElement = document.getElementById("shortcuts-modal");
    if (window.bootstrap?.Modal) window.bootstrap.Modal.getOrCreateInstance(modalElement).show();
    return;
  }

  const evidence = event.target.closest("[data-evidence-lightbox]");
  if (evidence) {
    const image = document.getElementById("evidence-modal-image");
    image.src = evidence.dataset.evidenceLightbox;
    if (window.bootstrap?.Modal) window.bootstrap.Modal.getOrCreateInstance(document.getElementById("evidence-modal")).show();
    return;
  }

  const bulletinButton = event.target.closest("[data-case-bulletin], [data-case-print]");
  if (bulletinButton) {
    const data = bulletinButton.closest(".case-bulletin-data").dataset;
    const text = [
      `FICHA TÉCNICA · ${data.caseTitle}`,
      `Autor: ${data.caseAuthor}`,
      `Expediente: ${data.caseUrl}`,
      "",
      "RELATO:",
      data.caseDescription,
      "",
      data.verifiedSolution ? `SOLUCIÓN VERIFICADA:\n${data.verifiedSolution}` : "No hay solución verificada.",
      "",
      "Nota: los indicadores fueron neutralizados para evitar navegación accidental."
    ].join("\n");
    if (bulletinButton.hasAttribute("data-case-print")) {
      printBulletin(text);
    } else {
      try {
        await navigator.clipboard.writeText(text);
        showToast("Ficha técnica copiada al portapapeles.");
      } catch {
        showToast("No fue posible copiar la ficha; utiliza Imprimir.", "error");
      }
    }
    return;
  }

  const verifyButton = event.target.closest("[data-verify-solution]");
  if (verifyButton) {
    verifyButton.disabled = true;
    try {
      const response = await fetch(verifyButton.dataset.verifySolution, {
        method: "PATCH",
        headers: { Accept: "application/json" }
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "No se pudo verificar la respuesta.");
      showToast("Solución verificada.");
      window.location.reload();
    } catch (error) {
      showToast(error.message, "error");
      verifyButton.disabled = false;
    }
    return;
  }

  const voteDirection = event.target.closest("[data-vote-direction]");
  if (voteDirection) {
    const control = voteDirection.closest("[data-vote-control]");
    if (!control) return;
    const buttons = control.querySelectorAll("[data-vote-direction]");
    buttons.forEach((button) => { button.disabled = true; });
    try {
      const response = await fetch(control.dataset.voteUrl, {
        method: "PATCH",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ direccion: voteDirection.dataset.voteDirection })
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "No se pudo registrar el voto.");
      control.querySelector("[data-vote-score]").textContent = result.puntaje;
      voteDirection.classList.add("is-rippling");
      window.setTimeout(() => voteDirection.classList.remove("is-rippling"), 550);
      buttons.forEach((button) => {
        button.classList.toggle("selected", button === voteDirection);
        button.disabled = false;
      });
      showToast("Voto registrado.");
      return;
    } catch (error) {
      showToast(error.message, "error");
      buttons.forEach((button) => { button.disabled = false; });
      return;
    }
  }

  const composerButton = event.target.closest("[data-open-composer]");
  if (composerButton) {
    const composer = document.getElementById("crear-publicacion");
    if (composer) {
      composer.open = true;
      composer.scrollIntoView({ behavior: "smooth", block: "center" });
      composer.querySelector('input[name="usuario"]')?.focus({ preventScroll: true });
    }
    return;
  }

  const closeComposer = event.target.closest("[data-close-composer]");
  if (closeComposer) {
    const composer = document.getElementById("crear-publicacion");
    if (composer) composer.open = false;
    return;
  }

  const removeButton = event.target.closest("[data-delete]");
  const voteButton = event.target.closest("[data-vote]");
  const button = removeButton || voteButton;
  if (!button) return;
  if (removeButton && !window.confirm("¿Confirmas esta acción?")) return;
  button.disabled = true;
  try {
    const response = await fetch(button.dataset.delete || button.dataset.vote, {
      method: removeButton ? "DELETE" : "PATCH",
      headers: { Accept: "application/json" }
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "No se pudo completar la acción.");
    if (removeButton) {
      const card = button.closest(".content-card, .solution-card, .reddit-post");
      if (card) card.remove();
      showToast("Registro archivado; se conserva en el histórico.");
    } else {
      button.textContent = `+1 Útil (${result.solucion.votos_utiles})`;
    }
  } catch (error) {
    window.alert(error.message);
    button.disabled = false;
  }
});

document.addEventListener("keydown", (event) => {
  const editing = event.target instanceof Element && event.target.matches("input, textarea, select, [contenteditable='true']");
  const helpModal = document.getElementById("shortcuts-modal");
  if (event.key === "?" && !editing) {
    event.preventDefault();
    if (window.bootstrap?.Modal) window.bootstrap.Modal.getOrCreateInstance(helpModal).show();
    return;
  }
  if (event.key === "/" && !editing && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault();
    document.getElementById("global-q")?.focus();
  }
  if (event.key === "Escape") {
    const composer = document.getElementById("crear-publicacion");
    if (composer?.open) composer.open = false;
    return;
  }
  if (editing || event.ctrlKey || event.metaKey || event.altKey) return;

  const posts = [...document.querySelectorAll(".reddit-post-list [data-post-index]")];
  if (posts.length && (event.key.toLowerCase() === "j" || event.key.toLowerCase() === "k")) {
    event.preventDefault();
    selectedPostIndex = event.key.toLowerCase() === "j"
      ? Math.min(posts.length - 1, selectedPostIndex + 1)
      : Math.max(0, selectedPostIndex - 1);
    posts.forEach((post, index) => {
      post.classList.toggle("keyboard-selected", index === selectedPostIndex);
      if (index === selectedPostIndex) post.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    return;
  }
  if ((event.key === "ArrowUp" || event.key === "ArrowDown") && selectedPostIndex >= 0) {
    event.preventDefault();
    const post = posts[selectedPostIndex];
    post?.querySelector(`[data-vote-direction="${event.key === "ArrowUp" ? "up" : "down"}"]`)?.click();
  }
});

document.addEventListener("submit", (event) => {
  const search = event.target.closest(".reddit-search, .search-filters, .knowledge-search");
  if (search) search.closest(".reddit-feed")?.classList.add("is-loading");
});

function printBulletin(text) {
  const printWindow = window.open("about:blank", "_blank", "width=800,height=700");
  if (!printWindow) {
    showToast("El navegador bloqueó la ventana de impresión.", "error");
    return;
  }
  printWindow.opener = null;
  const documentRef = printWindow.document;
  documentRef.title = "Ficha técnica de incidente";
  const style = documentRef.createElement("style");
  style.textContent = "body{font:16px/1.6 system-ui,sans-serif;max-width:780px;margin:40px auto;padding:0 24px;color:#111}h1{font-size:24px}pre{white-space:pre-wrap;font:14px/1.6 monospace}footer{margin-top:30px;color:#555;font-size:12px}@media print{body{margin:0}}";
  const heading = documentRef.createElement("h1");
  heading.textContent = "CyberComunidad · Ficha técnica";
  const content = documentRef.createElement("pre");
  content.textContent = text;
  const footer = documentRef.createElement("footer");
  footer.textContent = `Generado ${new Date().toLocaleString()} · Uso educativo; valida el contenido antes de actuar.`;
  documentRef.head.append(style);
  documentRef.body.append(heading, content, footer);
  printWindow.setTimeout(() => printWindow.print(), 250);
  showToast("Ficha preparada para imprimir.");
}

document.addEventListener("change", (event) => {
  const input = event.target.closest("#evidence-file");
  if (!input) return;
  const feedback = document.getElementById("evidence-feedback");
  const file = input.files[0];
  input.setCustomValidity("");
  if (feedback) feedback.textContent = "";
  if (!file) return;
  const allowed = /\.(jpe?g|png|gif|webp)$/i.test(file.name);
  const underLimit = file.size <= 5 * 1024 * 1024;
  if (!allowed) {
    input.setCustomValidity("Selecciona un archivo JPEG, PNG, GIF o WebP.");
    if (feedback) feedback.textContent = "Formato permitido: JPEG, PNG, GIF o WebP.";
  } else if (!underLimit) {
    input.setCustomValidity("La imagen debe ser de 5 MB o menos.");
    if (feedback) feedback.textContent = "La imagen supera el límite de 5 MB.";
  } else {
    if (feedback) feedback.textContent = `${file.name} · ${(file.size / 1024).toFixed(0)} KB · listo para adjuntar`;
  }
});
