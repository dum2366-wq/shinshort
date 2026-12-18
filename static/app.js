let currentProject = null;
let showSafeZone = false;
let pollTimer = null;

const $ = (id) => document.getElementById(id);

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

// Tab navigation
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(btn.dataset.tab).classList.add("active");
  });
});

async function refreshProjects() {
  const data = await api("/api/projects");
  const sel = $("project-select");
  sel.innerHTML = "";
  data.projects.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `${p.name} (${p.beats.length} beat)`;
    sel.appendChild(opt);
  });
  if (!currentProject && data.projects.length > 0) {
    loadProject(data.projects[0].id);
  }
}

async function refreshVideos() {
  const data = await api("/api/media/videos");
  $("input-dir-label").textContent = `Folder input: ${data.input_dir}`;
  const sel = $("video-select");
  sel.innerHTML = '<option value="">-- Pilih Video --</option>';
  data.videos.forEach((v) => {
    const opt = document.createElement("option");
    opt.value = v.name;
    opt.textContent = `${v.name} (${v.size_mb} MB, ${v.duration}s)`;
    sel.appendChild(opt);
  });
  if (currentProject && currentProject.source_video) {
    sel.value = currentProject.source_video;
  }
}

async function refreshBgm() {
  const data = await api("/api/media/bgm");
  const sel = $("bgm-select");
  sel.innerHTML = '<option value="">-- Tanpa BGM --</option>';
  data.bgm.forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    sel.appendChild(opt);
  });
  if (currentProject && currentProject.bgm && currentProject.bgm.filename) {
    sel.value = currentProject.bgm.filename;
  }
}

async function loadProject(id) {
  currentProject = await api(`/api/projects/${id}`);
  renderProjectUI();
}

function renderProjectUI() {
  if (!currentProject) return;
  $("active-project-label").textContent = currentProject.name;
  $("project-select").value = currentProject.id;
  $("video-select").value = currentProject.source_video || "";
  $("recap-textarea").value = currentProject.raw_recap_text || "";

  // TTS & Subtitle & Polish & BGM
  $("tts-voice").value = currentProject.tts.voice;
  $("tts-rate").value = currentProject.tts.rate;
  $("tts-pad").value = currentProject.tts.pause_pad;
  $("sub-enabled").checked = currentProject.subtitle.enabled;
  $("sub-margin").value = currentProject.subtitle.margin_v_pct;
  $("sub-words").value = currentProject.subtitle.words_per_cue;
  $("sub-hook").value = currentProject.subtitle.hook_text || "";

  const hookSel = $("hook-options-select");
  hookSel.innerHTML = '<option value="">-- Pilih Opsi Hook (Bagian D) --</option>';
  (currentProject.hook_options || []).forEach((h) => {
    const opt = document.createElement("option");
    opt.value = h;
    opt.textContent = h;
    hookSel.appendChild(opt);
  });

  $("bgm-select").value = currentProject.bgm.filename || "";
  $("bgm-volume").value = currentProject.bgm.volume;
  $("bgm-vol-val").textContent = currentProject.bgm.volume;
  $("polish-hflip").checked = currentProject.polish.hflip;
  $("polish-color").checked = currentProject.polish.color_tweak;
  $("polish-zoom").checked = currentProject.polish.zoom_pulse;

  $("dl-draft").href = `/api/projects/${currentProject.id}/download/draft`;
  $("dl-final").href = `/api/projects/${currentProject.id}/download/final`;

  renderBeats();
}

function collectUIState() {
  if (!currentProject) return;
  currentProject.source_video = $("video-select").value || null;
  currentProject.tts.voice = $("tts-voice").value;
  currentProject.tts.rate = $("tts-rate").value;
  currentProject.tts.pause_pad = parseFloat($("tts-pad").value) || 0.15;
  currentProject.subtitle.enabled = $("sub-enabled").checked;
  currentProject.subtitle.margin_v_pct = parseInt($("sub-margin").value, 10) || 22;
  currentProject.subtitle.words_per_cue = parseInt($("sub-words").value, 10) || 3;
  currentProject.subtitle.hook_text = $("sub-hook").value;
  currentProject.bgm.filename = $("bgm-select").value || null;
  currentProject.bgm.volume = parseInt($("bgm-volume").value, 10) || 0;
  currentProject.polish.hflip = $("polish-hflip").checked;
  currentProject.polish.color_tweak = $("polish-color").checked;
  currentProject.polish.zoom_pulse = $("polish-zoom").checked;
}

async function saveCurrentProject() {
  if (!currentProject) return;
  collectUIState();
  currentProject = await api(`/api/projects/${currentProject.id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentProject),
  });
}

function renderBeats() {
  const container = $("beats-list");
  container.innerHTML = "";
  if (!currentProject || !currentProject.beats.length) {
    container.innerHTML = '<div class="card muted">Belum ada beat. Paste hasil anime-short-recap di tab Proyek.</div>';
    return;
  }

  currentProject.beats.forEach((b, idx) => {
    const card = document.createElement("div");
    card.className = "card";
    const dur = Math.max(0, b.end - b.start).toFixed(1);
    const ttsInfo = b.tts_duration ? ` | TTS: ${b.tts_duration}s` : "";

    card.innerHTML = `
      <div class="row" style="justify-content:space-between; margin-bottom:8px;">
        <strong>${b.code} <span class="muted">(${dur}s${ttsInfo})</span></strong>
        <div class="row">
          <button class="btn btn-sm" onclick="moveBeat(${idx}, -1)">↑</button>
          <button class="btn btn-sm" onclick="moveBeat(${idx}, 1)">↓</button>
          <button class="btn btn-sm" onclick="splitBeat(${idx})">Duplikat</button>
          <button class="btn btn-danger btn-sm" onclick="removeBeat(${idx})">×</button>
        </div>
      </div>
      <div class="grid-2" style="margin-bottom:8px;">
        <div><label class="muted">Start (dtk)</label><input type="number" step="0.1" value="${b.start}" onchange="updateBeatField(${idx}, 'start', parseFloat(this.value))" /></div>
        <div><label class="muted">End (dtk)</label><input type="number" step="0.1" value="${b.end}" onchange="updateBeatField(${idx}, 'end', parseFloat(this.value))" /></div>
      </div>
      <textarea onchange="updateBeatField(${idx}, 'vo_text', this.value)" placeholder="Teks VO...">${b.vo_text || ""}</textarea>
      ${b.action_desc ? `<div class="muted" style="margin-top:4px;">Aksi: ${b.action_desc}</div>` : ""}
      ${b.edit_note ? `<div class="muted">Catatan: ${b.edit_note}</div>` : ""}
      <div class="grid-2" style="margin-top:8px;">
        <select onchange="updateBeatField(${idx}, 'framing_mode', this.value)">
          ${["blur_fit", "blur_zoom", "smart_track", "crop_center", "crop_track"]
            .map((m) => `<option value="${m}" ${b.framing_mode === m ? "selected" : ""}>${m}</option>`)
            .join("")}
        </select>
        <select onchange="updateBeatField(${idx}, 'sync_policy', this.value)">
          ${["auto", "trim_start", "trim_end", "slow_freeze"]
            .map((s) => `<option value="${s}" ${b.sync_policy === s ? "selected" : ""}>${s}</option>`)
            .join("")}
        </select>
      </div>
      <div style="margin-top:8px;">
        <label class="muted">Offset X: <span id="ox-${idx}">${b.offset_x}</span></label>
        <input type="range" min="-1" max="1" step="0.05" value="${b.offset_x}" oninput="document.getElementById('ox-${idx}').textContent=this.value" onchange="updateBeatField(${idx}, 'offset_x', parseFloat(this.value))" />
      </div>
      <div class="row" style="margin-top:8px;">
        <button class="btn btn-sm" onclick="loadPreview('${b.id}', 'start', ${idx})">Prev Start</button>
        <button class="btn btn-sm" onclick="loadPreview('${b.id}', 'mid', ${idx})">Prev Mid</button>
        <button class="btn btn-sm" onclick="loadPreview('${b.id}', 'end', ${idx})">Prev End</button>
      </div>
      <div id="prev-wrap-${idx}" class="preview-box" style="display:none;">
        <img id="prev-img-${idx}" src="" alt="preview" />
        <div class="safe-zone ${showSafeZone ? "visible" : ""}">
          <div class="safe-top"></div><div class="safe-bottom"></div><div class="safe-right"></div>
        </div>
      </div>
    `;
    container.appendChild(card);
  });
}

window.updateBeatField = (idx, field, val) => {
  currentProject.beats[idx][field] = val;
};

window.moveBeat = (idx, dir) => {
  const target = idx + dir;
  if (target < 0 || target >= currentProject.beats.length) return;
  const arr = currentProject.beats;
  [arr[idx], arr[target]] = [arr[target], arr[idx]];
  renderBeats();
};

window.splitBeat = (idx) => {
  const orig = currentProject.beats[idx];
  const copy = JSON.parse(JSON.stringify(orig));
  copy.id = Math.random().toString(36).slice(2, 10);
  copy.code = orig.code + "b";
  currentProject.beats.splice(idx + 1, 0, copy);
  renderBeats();
};

window.removeBeat = (idx) => {
  currentProject.beats.splice(idx, 1);
  renderBeats();
};

window.loadPreview = async (beatId, pos, idx) => {
  await saveCurrentProject();
  const wrap = $(`prev-wrap-${idx}`);
  const img = $(`prev-img-${idx}`);
  wrap.style.display = "flex";
  img.src = `/api/projects/${currentProject.id}/preview/${beatId}/${pos}?t=${Date.now()}`;
};

// Event listeners
$("btn-create-project").addEventListener("click", async () => {
  const name = $("new-project-name").value.trim() || "Untitled Short";
  const proj = await api("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  $("new-project-name").value = "";
  currentProject = proj;
  await refreshProjects();
  renderProjectUI();
});

$("btn-load-project").addEventListener("click", () => {
  const id = $("project-select").value;
  if (id) loadProject(id);
});

$("btn-delete-project").addEventListener("click", async () => {
  const id = $("project-select").value;
  if (!id || !confirm("Hapus proyek ini?")) return;
  await api(`/api/projects/${id}`, { method: "DELETE" });
  currentProject = null;
  await refreshProjects();
});

$("btn-save-project").addEventListener("click", async () => {
  await saveCurrentProject();
  alert("Proyek disimpan!");
});

$("btn-refresh-videos").addEventListener("click", refreshVideos);

$("btn-upload-video").addEventListener("click", async () => {
  const file = $("upload-video-input").files[0];
  if (!file) return alert("Pilih file video dulu.");
  const fd = new FormData();
  fd.append("file", file);
  const res = await api("/api/media/upload-video", { method: "POST", body: fd });
  await refreshVideos();
  $("video-select").value = res.filename;
  alert("Video berhasil diupload!");
});

$("btn-upload-bgm").addEventListener("click", async () => {
  const file = $("upload-bgm-input").files[0];
  if (!file) return alert("Pilih file BGM dulu.");
  const fd = new FormData();
  fd.append("file", file);
  const res = await api("/api/media/upload-bgm", { method: "POST", body: fd });
  await refreshBgm();
  $("bgm-select").value = res.filename;
  alert("BGM berhasil diupload!");
});

$("btn-parse-recap").addEventListener("click", async () => {
  if (!currentProject) return alert("Buat atau buka proyek dulu.");
  const raw_text = $("recap-textarea").value;
  currentProject = await api(`/api/projects/${currentProject.id}/parse`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text }),
  });
  renderProjectUI();
  alert(`Berhasil parse ${currentProject.beats.length} beat!`);
});

$("btn-track-all").addEventListener("click", async () => {
  if (!currentProject) return;
  await saveCurrentProject();
  currentProject = await api(`/api/projects/${currentProject.id}/track`, { method: "POST" });
  renderBeats();
  alert("Auto-track selesai!");
});

$("toggle-safe-zone").addEventListener("change", (e) => {
  showSafeZone = e.target.checked;
  document.querySelectorAll(".safe-zone").forEach((el) => {
    el.classList.toggle("visible", showSafeZone);
  });
});

$("hook-options-select").addEventListener("change", (e) => {
  if (e.target.value) $("sub-hook").value = e.target.value;
});

$("bgm-volume").addEventListener("input", (e) => {
  $("bgm-vol-val").textContent = e.target.value;
});

async function startRender(mode) {
  if (!currentProject) return alert("Buka proyek dulu.");
  await saveCurrentProject();
  const fd = new FormData();
  fd.append("mode", mode);
  await api(`/api/projects/${currentProject.id}/render`, { method: "POST", body: fd });
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(pollStatus, 1000);
}

async function pollStatus() {
  if (!currentProject) return;
  const st = await api(`/api/projects/${currentProject.id}/status`);
  $("render-state").textContent = st.state.toUpperCase();
  $("render-pct").textContent = `${st.progress}%`;
  $("render-bar").style.width = `${st.progress}%`;
  $("render-msg").textContent = st.message || "";
  if (st.error) {
    $("render-err").style.display = "block";
    $("render-err").textContent = st.error;
  } else {
    $("render-err").style.display = "none";
  }
  if (st.state === "done" || st.state === "error") {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

$("btn-render-draft").addEventListener("click", () => startRender("draft"));
$("btn-render-final").addEventListener("click", () => startRender("final"));

$("btn-clear-cache").addEventListener("click", async () => {
  if (!currentProject) return;
  await api(`/api/projects/${currentProject.id}/clear-cache?keep_outputs=true`, { method: "POST" });
  alert("Cache klip dibersihkan!");
});

// Init
(async () => {
  await refreshVideos();
  await refreshBgm();
  await refreshProjects();
})();
