let currentProject = null;
let showSafeZone = false;
let pollTimer = null;
let mediaRecorder = null;
let recordedChunks = [];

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

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(btn.dataset.tab).classList.add("active");
    if (btn.dataset.tab === "tab-queue") refreshQueue();
    if (btn.dataset.tab === "tab-export") refreshHealth();
  });
});

async function refreshHealth() {
  try {
    const h = await api("/api/system/health");
    $("gemini-badge").textContent = h.gemini_available ? "(Aktif)" : "(Nonaktif)";
    $("health-box").innerHTML = `
      Disk kosong: <strong>${h.disk_free_gb} GB</strong> |
      Suhu: <strong>${h.thermal_c !== null ? h.thermal_c + "°C" : "N/A"}</strong><br/>
      OpenCV: ${h.opencv ? "Ya" : "Tidak"} |
      AnimeFace: ${h.animeface_cascade ? "Ya" : "Fallback"} |
      Gemini: ${h.gemini_available ? "Aktif" : "Off"} |
      Telegram: ${h.telegram_configured ? "Aktif" : "Off"}
    `;
  } catch (_) {}
}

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
  if (currentProject && currentProject.source_video) sel.value = currentProject.source_video;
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

async function refreshPresets() {
  const data = await api("/api/presets");
  const sel = $("preset-select");
  sel.innerHTML = '<option value="">-- Pilih Preset --</option>';
  data.presets.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.slug;
    opt.textContent = p.name;
    sel.appendChild(opt);
  });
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

  $("tts-voice").value = currentProject.tts.voice;
  $("tts-rate").value = currentProject.tts.rate;
  $("sub-style").value = currentProject.subtitle.style_preset || "karaoke_yellow";
  $("sub-margin").value = currentProject.subtitle.margin_v_pct;
  $("sub-hook").value = currentProject.subtitle.hook_text || "";
  $("sub-cta").value = currentProject.subtitle.cta_text || "";

  const hookSel = $("hook-options-select");
  hookSel.innerHTML = '<option value="">-- Pilih Hook Bagian D --</option>';
  (currentProject.hook_options || []).forEach((h) => {
    const opt = document.createElement("option");
    opt.value = h;
    opt.textContent = h;
    hookSel.appendChild(opt);
  });

  $("bgm-select").value = currentProject.bgm.filename || "";
  $("bgm-volume").value = currentProject.bgm.volume;
  $("bgm-vol-val").textContent = currentProject.bgm.volume;
  $("polish-hflip").checked = currentProject.polish.hflip || currentProject.polish.mirror_h;
  $("polish-color").checked = currentProject.polish.color_tweak;
  $("polish-vignette").checked = currentProject.polish.vignette;
  $("polish-grain").checked = currentProject.polish.grain;
  $("polish-progress").checked = currentProject.polish.progress_bar;
  $("polish-watermark").value = currentProject.polish.watermark_text || "";

  $("dl-draft").href = `/api/projects/${currentProject.id}/download/draft`;
  $("dl-final").href = `/api/projects/${currentProject.id}/download/final`;
  $("dl-srt").href = `/api/projects/${currentProject.id}/caption.srt`;
  $("dl-pack").href = `/api/projects/${currentProject.id}/export-pack`;

  if (currentProject.metadata && currentProject.metadata.titles && currentProject.metadata.titles.length) {
    $("metadata-out").innerHTML = `<strong>Judul:</strong> ${currentProject.metadata.titles.join(" | ")}<br/><strong>Hashtag:</strong> ${currentProject.metadata.hashtags}`;
  }

  renderBeats();
}

function collectUIState() {
  if (!currentProject) return;
  currentProject.source_video = $("video-select").value || null;
  currentProject.tts.voice = $("tts-voice").value;
  currentProject.tts.rate = $("tts-rate").value;
  currentProject.subtitle.style_preset = $("sub-style").value;
  currentProject.subtitle.margin_v_pct = parseInt($("sub-margin").value, 10) || 22;
  currentProject.subtitle.hook_text = $("sub-hook").value;
  currentProject.subtitle.cta_text = $("sub-cta").value;
  currentProject.bgm.filename = $("bgm-select").value || null;
  currentProject.bgm.volume = parseInt($("bgm-volume").value, 10) || 0;
  currentProject.polish.hflip = $("polish-hflip").checked;
  currentProject.polish.mirror_h = $("polish-hflip").checked;
  currentProject.polish.color_tweak = $("polish-color").checked;
  currentProject.polish.vignette = $("polish-vignette").checked;
  currentProject.polish.grain = $("polish-grain").checked;
  currentProject.polish.progress_bar = $("polish-progress").checked;
  currentProject.polish.watermark_text = $("polish-watermark").value;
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
    container.innerHTML = '<div class="card muted">Belum ada beat.</div>';
    return;
  }

  currentProject.beats.forEach((b, idx) => {
    const card = document.createElement("div");
    card.className = "card";
    const dur = Math.max(0, b.end - b.start).toFixed(1);
    card.innerHTML = `
      <div class="row" style="justify-content:space-between; margin-bottom:8px;">
        <strong>${b.code} <span class="muted">(${dur}s | ${b.track_source || "manual"})</span></strong>
        <div class="row">
          <button class="btn btn-sm" onclick="moveBeat(${idx}, -1)">↑</button>
          <button class="btn btn-sm" onclick="moveBeat(${idx}, 1)">↓</button>
          <button class="btn btn-sm" onclick="splitBeat(${idx})">Duplikat</button>
          <button class="btn btn-danger btn-sm" onclick="removeBeat(${idx})">×</button>
        </div>
      </div>
      <div class="grid-2" style="margin-bottom:8px;">
        <input type="number" step="0.1" value="${b.start}" onchange="updateBeatField(${idx}, 'start', parseFloat(this.value))" />
        <input type="number" step="0.1" value="${b.end}" onchange="updateBeatField(${idx}, 'end', parseFloat(this.value))" />
      </div>
      <textarea onchange="updateBeatField(${idx}, 'vo_text', this.value)">${b.vo_text || ""}</textarea>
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
      <div class="grid-2" style="margin-top:8px;">
        <div>
          <label class="muted">X: <span id="ox-${idx}">${b.offset_x}</span></label>
          <input type="range" min="-1" max="1" step="0.05" value="${b.offset_x}" oninput="document.getElementById('ox-${idx}').textContent=this.value" onchange="updateBeatField(${idx}, 'offset_x', parseFloat(this.value))" />
        </div>
        <div>
          <label class="muted">Zoom: <span id="zm-${idx}">${b.zoom || 1.0}</span>x</label>
          <input type="range" min="1" max="2" step="0.05" value="${b.zoom || 1.0}" oninput="document.getElementById('zm-${idx}').textContent=this.value" onchange="updateBeatField(${idx}, 'zoom', parseFloat(this.value))" />
        </div>
      </div>
      <div class="row" style="margin-top:8px;">
        <button class="btn btn-sm" onclick="loadPreview('${b.id}', 'mid', ${idx})">Preview Mid</button>
        <button class="btn btn-sm" onclick="toggleMic('${b.id}', this)">Rekam Mic</button>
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

window.updateBeatField = (idx, field, val) => { currentProject.beats[idx][field] = val; };
window.moveBeat = (idx, dir) => {
  const t = idx + dir;
  if (t < 0 || t >= currentProject.beats.length) return;
  [currentProject.beats[idx], currentProject.beats[t]] = [currentProject.beats[t], currentProject.beats[idx]];
  renderBeats();
};
window.splitBeat = (idx) => {
  const copy = JSON.parse(JSON.stringify(currentProject.beats[idx]));
  copy.id = Math.random().toString(36).slice(2, 10);
  copy.code += "b";
  currentProject.beats.splice(idx + 1, 0, copy);
  renderBeats();
};
window.removeBeat = (idx) => { currentProject.beats.splice(idx, 1); renderBeats(); };

window.loadPreview = async (beatId, pos, idx) => {
  await saveCurrentProject();
  $(`prev-wrap-${idx}`).style.display = "flex";
  $(`prev-img-${idx}`).src = `/api/projects/${currentProject.id}/preview/${beatId}/${pos}?t=${Date.now()}`;
};

window.toggleMic = async (beatId, btn) => {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return alert("Rekam mic membutuhkan HTTPS / localhost (aturan keamanan browser). Gunakan upload MP3 manual jika memakai HTTP.");
  }
  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    btn.textContent = "Rekam Mic";
    return;
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  recordedChunks = [];
  mediaRecorder = new MediaRecorder(stream);
  mediaRecorder.ondataavailable = (e) => { if (e.data.size > 0) recordedChunks.push(e.data); };
  mediaRecorder.onstop = async () => {
    const blob = new Blob(recordedChunks, { type: "audio/webm" });
    const fd = new FormData();
    fd.append("file", blob, "mic.webm");
    await api(`/api/projects/${currentProject.id}/beats/${beatId}/audio`, { method: "POST", body: fd });
    alert("Rekaman mic tersimpan!");
  };
  mediaRecorder.start();
  btn.textContent = "Stop Mic";
};

$("btn-create-project").addEventListener("click", async () => {
  const name = $("new-project-name").value.trim() || "Untitled Short";
  currentProject = await api("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  $("new-project-name").value = "";
  await refreshProjects();
  renderProjectUI();
});
$("btn-load-project").addEventListener("click", () => { if ($("project-select").value) loadProject($("project-select").value); });
$("btn-delete-project").addEventListener("click", async () => {
  const id = $("project-select").value;
  if (id && confirm("Hapus proyek?")) {
    await api(`/api/projects/${id}`, { method: "DELETE" });
    currentProject = null;
    await refreshProjects();
  }
});
$("btn-save-project").addEventListener("click", async () => { await saveCurrentProject(); alert("Disimpan!"); });
$("btn-refresh-videos").addEventListener("click", refreshVideos);

$("btn-inspect-media").addEventListener("click", async () => {
  const v = $("video-select").value;
  if (!v) return alert("Pilih video dulu.");
  const info = await api(`/api/media/inspect/${encodeURIComponent(v)}`);
  $("media-inspect-out").textContent = `Durasi: ${info.duration.toFixed(1)}s | Audio: ${info.audio_tracks.length} | Sub: ${info.subtitle_tracks.length}`;
});
$("btn-extract-sub").addEventListener("click", async () => {
  const v = $("video-select").value;
  if (!v) return alert("Pilih video dulu.");
  const fd = new FormData();
  fd.append("filename", v);
  const res = await api("/api/media/extract-sub", { method: "POST", body: fd });
  alert(`Subtitle diekstrak ke ${res.srt_file}`);
});
$("btn-detect-seg").addEventListener("click", async () => {
  const v = $("video-select").value;
  if (!v) return alert("Pilih video dulu.");
  const fd = new FormData();
  fd.append("filename", v);
  const res = await api("/api/media/detect-segments", { method: "POST", body: fd });
  $("segments-out").innerHTML = res.segments.map((s) => `<div class="muted">${s.label}: ${s.start}s - ${s.end}s</div>`).join("");
});
$("btn-make-proxy").addEventListener("click", async () => {
  const v = $("video-select").value;
  if (!v) return alert("Pilih video dulu.");
  const fd = new FormData();
  fd.append("filename", v);
  const res = await api("/api/media/proxy", { method: "POST", body: fd });
  await refreshVideos();
  alert(`Proxy dibuat: ${res.filename}`);
});

$("btn-parse-recap").addEventListener("click", async () => {
  if (!currentProject) return alert("Buka proyek dulu.");
  currentProject = await api(`/api/projects/${currentProject.id}/parse`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: $("recap-textarea").value }),
  });
  renderProjectUI();
  alert(`Berhasil parse ${currentProject.beats.length} beat!`);
});

$("btn-ai-recap").addEventListener("click", async () => {
  if (!currentProject) return alert("Buka proyek dulu.");
  await saveCurrentProject();
  const fd = new FormData();
  fd.append("model", $("gemini-model-select").value);
  try {
    currentProject = await api(`/api/projects/${currentProject.id}/ai-recap`, { method: "POST", body: fd });
    renderProjectUI();
    alert("AI Recap selesai!");
  } catch (e) {
    alert(e.message);
  }
});

$("btn-ai-metadata").addEventListener("click", async () => {
  if (!currentProject) return alert("Buka proyek dulu.");
  const fd = new FormData();
  fd.append("model", $("gemini-model-select").value);
  try {
    currentProject = await api(`/api/projects/${currentProject.id}/ai-metadata`, { method: "POST", body: fd });
    renderProjectUI();
  } catch (e) {
    alert(e.message);
  }
});

$("btn-track-all").addEventListener("click", async () => {
  if (!currentProject) return;
  await saveCurrentProject();
  currentProject = await api(`/api/projects/${currentProject.id}/track`, { method: "POST" });
  renderBeats();
});

$("toggle-safe-zone").addEventListener("change", (e) => {
  showSafeZone = e.target.checked;
  document.querySelectorAll(".safe-zone").forEach((el) => el.classList.toggle("visible", showSafeZone));
});

$("bgm-volume").addEventListener("input", (e) => { $("bgm-vol-val").textContent = e.target.value; });

$("btn-thumb-cand").addEventListener("click", async () => {
  if (!currentProject) return;
  await saveCurrentProject();
  const res = await api(`/api/projects/${currentProject.id}/thumbnail/candidates`, { method: "POST" });
  $("thumb-candidates").innerHTML = res.candidates.map((c) => `
    <button class="btn btn-sm" onclick="renderThumb('${c.filename}')">${c.beat_code} (${c.sharpness})</button>
  `).join("");
});

window.renderThumb = async (filename) => {
  const fd = new FormData();
  fd.append("candidate_filename", filename);
  fd.append("headline_text", $("sub-hook").value);
  await api(`/api/projects/${currentProject.id}/thumbnail/render`, { method: "POST", body: fd });
  alert("thumbnail.jpg dibuat!");
};

async function refreshQueue() {
  const data = await api("/api/queue");
  $("queue-list").innerHTML = data.items.length
    ? data.items.map((it) => `<div><strong>${it.project_id}</strong> [${it.mode}] — ${it.status} (${it.progress}%) ${it.message}</div>`).join("")
    : "Antrean kosong.";
}

$("btn-enqueue-draft").addEventListener("click", async () => {
  if (!currentProject) return;
  await saveCurrentProject();
  const fd = new FormData();
  fd.append("project_id", currentProject.id);
  fd.append("mode", "draft");
  await api("/api/queue/enqueue", { method: "POST", body: fd });
  refreshQueue();
});
$("btn-enqueue-final").addEventListener("click", async () => {
  if (!currentProject) return;
  await saveCurrentProject();
  const fd = new FormData();
  fd.append("project_id", currentProject.id);
  fd.append("mode", "final");
  await api("/api/queue/enqueue", { method: "POST", body: fd });
  refreshQueue();
});
$("btn-queue-pause").addEventListener("click", () => api("/api/queue/pause", { method: "POST" }));
$("btn-queue-resume").addEventListener("click", () => api("/api/queue/resume", { method: "POST" }));

async function startRender(mode) {
  if (!currentProject) return alert("Buka proyek dulu.");
  await saveCurrentProject();
  const fd = new FormData();
  fd.append("mode", mode);
  await api(`/api/projects/${currentProject.id}/render`, { method: "POST", body: fd });
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    const st = await api(`/api/projects/${currentProject.id}/status`);
    $("render-state").textContent = st.state.toUpperCase();
    $("render-pct").textContent = `${st.progress}%`;
    $("render-bar").style.width = `${st.progress}%`;
    $("render-msg").textContent = st.message || "";
    if (st.state === "done" || st.state === "error") {
      clearInterval(pollTimer);
      pollTimer = null;
      if (st.error) {
        $("render-err").style.display = "block";
        $("render-err").textContent = st.error;
      }
    }
  }, 1000);
}

$("btn-render-draft").addEventListener("click", () => startRender("draft"));
$("btn-render-final").addEventListener("click", () => startRender("final"));
$("btn-send-tg").addEventListener("click", async () => {
  if (!currentProject) return;
  try {
    await api(`/api/projects/${currentProject.id}/telegram`, { method: "POST" });
    alert("Terkirim ke Telegram!");
  } catch (e) {
    alert(e.message);
  }
});
$("btn-clear-cache").addEventListener("click", async () => {
  if (!currentProject) return;
  await api(`/api/projects/${currentProject.id}/clear-cache?keep_outputs=true`, { method: "POST" });
  alert("Cache dibersihkan!");
});

(async () => {
  await refreshHealth();
  await refreshVideos();
  await refreshBgm();
  await refreshPresets();
  await refreshProjects();
})();
