/**
 * app.js — YoloPestTrap Dashboard
 * Polls /api/status, /api/stats, /api/logs, /api/images every 5 s.
 * Zero external dependencies.
 */

'use strict';

// ── Config ────────────────────────────────────────────────────
const POLL_INTERVAL_MS = 5000;
let badBugsList = ['bad', 'aphids', 'tree borer', 'white fly'];

// ── DOM refs ──────────────────────────────────────────────────
const $ = id => document.getElementById(id);

const els = {
  enginePill:    $('engine-pill'),
  engineLabel:   $('engine-label'),
  pulseDot:      $('pulse-dot'),
  lastUpdated:   $('last-updated'),

  // KPI
  kpiEngineVal:  $('kpi-engine-val'),
  kpiUptime:     $('kpi-uptime'),
  kpiCpu:        $('kpi-cpu'),
  kpiMem:        $('kpi-mem'),
  kpiDisk:       $('kpi-disk'),
  kpiDiskPct:    $('kpi-disk-pct'),
  diskFill:      $('disk-fill'),
  kpiTotal:      $('kpi-total'),
  kpiToday:      $('kpi-today'),

  // Breakdown
  countGood:     $('count-good'),
  countBad:      $('count-bad'),

  // System meters
  sysCpuFill:    $('sys-cpu-fill'),
  sysCpuVal:     $('sys-cpu-val'),
  sysRamFill:    $('sys-ram-fill'),
  sysRamVal:     $('sys-ram-val'),
  pidLine:       $('pid-line'),

  // Gallery
  galleryGrid:   $('gallery-grid'),
  galleryCount:  $('gallery-count'),

  // Logs
  logViewer:     $('log-viewer'),
  logLinesSelect:$('log-lines-select'),
  logClearBtn:   $('log-clear-btn'),

  // Controls
  refreshBtn:    $('refresh-btn'),
  refreshIcon:   $('refresh-icon'),
  pageTitle:     $('page-title'),

  // Lightbox
  lightbox:      $('lightbox'),
  lightboxImg:   $('lightbox-img'),
  lightboxCap:   $('lightbox-caption'),
  lightboxClose: $('lightbox-close'),

  // Model Settings
  modelFilename:   $('model-filename'),
  modelSize:       $('model-size'),
  modelModified:   $('model-modified'),
  dropZone:        $('drop-zone'),
  browseBtn:       $('browse-btn'),
  modelFileInput:  $('model-file-input'),
  uploadProgressContainer: $('upload-progress-container'),
  uploadStatusText: $('upload-status-text'),
  uploadProgressPercent: $('upload-progress-percent'),
  uploadProgressBar: $('upload-progress-bar'),
  uploadMsg:       $('upload-msg'),

  // Settings Form
  configForm:      $('config-form'),
  configFps:       $('config-fps'),
  configSensitivity: $('config-sensitivity'),
  configCooldown:  $('config-cooldown'),
  configConfidence: $('config-confidence'),
  configMsg:       $('config-msg'),
};

// ── Navigation ────────────────────────────────────────────────
const sections = {
  overview: $('section-overview'),
  gallery:  $('section-gallery'),
  logs:     $('section-logs'),
  model:    $('section-model'),
};

const sectionTitles = {
  overview: 'Overview',
  gallery:  'Detection Gallery',
  logs:     'System Logs',
  model:    'Settings',
};

let activeSection = 'overview';

document.querySelectorAll('.nav-link').forEach(link => {
  link.addEventListener('click', e => {
    e.preventDefault();
    const sec = link.dataset.section;
    switchSection(sec);
  });
});

function switchSection(sec) {
  if (!sections[sec]) return;
  activeSection = sec;

  Object.entries(sections).forEach(([k, el]) => {
    el.classList.toggle('active', k === sec);
  });

  document.querySelectorAll('.nav-link').forEach(l => {
    l.classList.toggle('active', l.dataset.section === sec);
  });

  els.pageTitle.textContent = sectionTitles[sec] || sec;
}

// ── API helpers ───────────────────────────────────────────────
async function apiFetch(path) {
  const res = await fetch(path, { cache: 'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

// ── Status update ─────────────────────────────────────────────
async function updateStatus() {
  const data = await apiFetch('/api/status');

  const active = Boolean(data.detection_active);

  // Sidebar pill
  els.pulseDot.className   = 'pulse-dot ' + (active ? 'online' : 'offline');
  els.engineLabel.textContent = active
    ? `Online · PID ${data.pid}`
    : 'Offline';

  // KPI - engine
  els.kpiEngineVal.textContent = active ? 'Online' : 'Offline';
  els.kpiEngineVal.style.color = active ? 'var(--green)' : 'var(--red)';
  els.kpiUptime.textContent    = active ? `↑ ${data.uptime}` : 'Not running';

  // KPI - CPU / RAM
  els.kpiCpu.textContent = active ? data.cpu_usage : '—';
  els.kpiMem.textContent = active ? `${data.memory_mb} MB RAM` : '—';

  // KPI - disk
  const disk = data.disk || {};
  const pct  = disk.percent ?? 0;
  els.diskFill.style.width   = pct + '%';
  els.diskFill.style.background = pct > 80 ? 'var(--red)' : pct > 60 ? 'var(--yellow)' : 'var(--yellow)';
  els.kpiDisk.textContent    = `${disk.image_gb ?? '—'} GB`;
  els.kpiDiskPct.textContent = `${pct}% of ${disk.limit_gb ?? 5} GB limit`;

  // System meters
  const sys = data.system || {};
  setMeter(els.sysCpuFill, els.sysCpuVal, sys.cpu_percent ?? 0);
  setMeter(els.sysRamFill, els.sysRamVal, sys.ram_percent ?? 0);

  // PID line
  els.pidLine.textContent = data.ps_line || '';
}

function setMeter(fillEl, valEl, pct) {
  fillEl.style.width = pct + '%';
  fillEl.className   = 'meter-fill' + (pct > 85 ? ' crit' : pct > 65 ? ' warn' : '');
  valEl.textContent  = pct.toFixed(1) + '%';
}

// ── Stats update ──────────────────────────────────────────────
async function updateStats() {
  const data = await apiFetch('/api/stats');

  if (data.bad_bugs) {
    badBugsList = data.bad_bugs.map(b => b.toLowerCase());
  }

  els.kpiTotal.textContent = data.total ?? '—';
  els.kpiToday.textContent = `${data.today ?? 0} today`;

  const counts = data.counts || {};
  els.countGood.textContent = counts.good ?? counts.Good ?? 0;
  els.countBad.textContent  = counts.bad  ?? counts.Bad  ?? 0;
}

// ── Gallery update ────────────────────────────────────────────
async function updateGallery() {
  const [statsData, recentData] = await Promise.all([
    apiFetch('/api/stats'),
    apiFetch('/api/recent?limit=5'),
  ]);

  if (statsData.bad_bugs) {
    badBugsList = statsData.bad_bugs.map(b => b.toLowerCase());
  }

  const detections = recentData.detections || [];
  els.galleryCount.textContent = `${detections.length} most recent detections`;

  if (!detections.length) {
    els.galleryGrid.innerHTML = '<div class="gallery-empty">No detections yet.</div>';
    return;
  }

  els.galleryGrid.innerHTML = detections.map(d => {
    const fname   = d.image_path ? d.image_path.split('/').pop() : null;
    const imgSrc  = fname ? `/api/images/${encodeURIComponent(fname)}` : '';
    const label   = (d.label || 'unknown').toLowerCase();
    
    let tagCls = 'tag-good';
    if (badBugsList.includes(label)) {
      tagCls = 'tag-bad';
    } else if (label === 'motion') {
      tagCls = 'tag-motion';
    }
    
    const ts      = d.timestamp ? d.timestamp.substring(0, 19) : '';
    const conf    = d.confidence != null ? (d.confidence * 100).toFixed(0) + '%' : '';

    return `
      <div class="gallery-card" data-src="${imgSrc}" data-cap="${label.toUpperCase()} · ${conf} · ${ts}">
        ${imgSrc
          ? `<img src="${imgSrc}" alt="${label}" loading="lazy" onerror="this.style.display='none'">`
          : `<div style="height:150px;display:flex;align-items:center;justify-content:center;color:var(--text-3);font-size:0.75rem">No image</div>`
        }
        <div class="gallery-info">
          <span class="tag ${tagCls}">${label}</span>
          <span class="gallery-ts">${ts.substring(11)}</span>
        </div>
      </div>`;
  }).join('');

  // Click → lightbox
  els.galleryGrid.querySelectorAll('.gallery-card[data-src]').forEach(card => {
    card.addEventListener('click', () => openLightbox(card.dataset.src, card.dataset.cap));
  });
}

// ── Logs update ───────────────────────────────────────────────
async function updateLogs() {
  const lines = parseInt(els.logLinesSelect.value, 10) || 100;
  const data  = await apiFetch(`/api/logs?lines=${lines}`);
  const raw   = data.lines || [];

  if (!raw.length) {
    els.logViewer.innerHTML = '<span class="log-placeholder">No log entries found.</span>';
    return;
  }

  els.logViewer.innerHTML = raw.map(line => {
    const lvl = classifyLog(line);
    const safe = escapeHtml(line);
    return `<span class="log-line lvl-${lvl}">${safe}</span>`;
  }).join('\n');

  // Auto-scroll to bottom
  els.logViewer.scrollTop = els.logViewer.scrollHeight;
}

function classifyLog(line) {
  const u = line.toUpperCase();
  if (u.includes('CRITICAL'))  return 'critical';
  if (u.includes('ERROR'))     return 'error';
  if (u.includes('WARNING'))   return 'warning';
  if (u.includes('DEBUG'))     return 'debug';
  if (u.includes('DETECTION')) return 'detect';
  return 'info';
}

function escapeHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// ── Lightbox ──────────────────────────────────────────────────
function openLightbox(src, cap) {
  els.lightboxImg.src         = src;
  els.lightboxCap.textContent = cap;
  els.lightbox.classList.add('open');
}

function closeLightbox() {
  els.lightbox.classList.remove('open');
  els.lightboxImg.src = '';
}

els.lightboxClose.addEventListener('click', closeLightbox);
els.lightbox.addEventListener('click', e => { if (e.target === els.lightbox) closeLightbox(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeLightbox(); });

// ── Log clear ─────────────────────────────────────────────────
els.logClearBtn.addEventListener('click', () => {
  els.logViewer.innerHTML = '<span class="log-placeholder">View cleared — will refresh on next poll.</span>';
});

// ── Refresh ───────────────────────────────────────────────────
async function refreshAll() {
  els.refreshIcon.classList.add('spinning');

  const tasks = [
    updateStatus().catch(e => console.warn('status:', e)),
    updateStats().catch(e => console.warn('stats:', e)),
  ];

  if (activeSection === 'gallery') {
    tasks.push(updateGallery().catch(e => console.warn('gallery:', e)));
  }
  if (activeSection === 'logs') {
    tasks.push(updateLogs().catch(e => console.warn('logs:', e)));
  }
  if (activeSection === 'model') {
    tasks.push(updateModelInfo().catch(e => console.warn('model:', e)));
  }

  await Promise.allSettled(tasks);

  els.refreshIcon.classList.remove('spinning');
  els.lastUpdated.textContent = new Date().toLocaleTimeString();
}

els.refreshBtn.addEventListener('click', refreshAll);

// Also refresh sections when switching tabs
document.querySelectorAll('.nav-link').forEach(link => {
  link.addEventListener('click', () => {
    const sec = link.dataset.section;
    if (sec === 'gallery') updateGallery().catch(console.warn);
    if (sec === 'logs')    updateLogs().catch(console.warn);
    if (sec === 'model') {
      updateModelInfo().catch(console.warn);
      updateConfigFields().catch(console.warn);
    }
  });
});

// ── Model Info API ────────────────────────────────────────────
async function updateModelInfo() {
  try {
    const data = await apiFetch('/api/model/info');
    els.modelFilename.textContent = data.filename || '—';
    els.modelSize.textContent = data.exists ? `${data.size_mb.toFixed(2)} MB` : '—';
    els.modelModified.textContent = data.modified || '—';
  } catch (e) {
    console.warn('model-info:', e);
  }
}

// ── Model Upload Handling ─────────────────────────────────────
if (els.dropZone && els.modelFileInput) {
  // Prevent default drag behaviors
  ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
    els.dropZone.addEventListener(eventName, e => {
      e.preventDefault();
      e.stopPropagation();
    }, false);
  });

  // Highlight/unhighlight drop zone
  ['dragenter', 'dragover'].forEach(eventName => {
    els.dropZone.addEventListener(eventName, () => {
      els.dropZone.classList.add('dragover');
    }, false);
  });

  ['dragleave', 'drop'].forEach(eventName => {
    els.dropZone.addEventListener(eventName, () => {
      els.dropZone.classList.remove('dragover');
    }, false);
  });

  // Handle dropped files
  els.dropZone.addEventListener('drop', e => {
    const dt = e.dataTransfer;
    const files = dt.files;
    if (files.length) {
      handleModelUpload(files[0]);
    }
  });

  // Browse button triggers file input
  els.browseBtn.addEventListener('click', () => {
    els.modelFileInput.click();
  });

  els.modelFileInput.addEventListener('change', () => {
    const files = els.modelFileInput.files;
    if (files.length) {
      handleModelUpload(files[0]);
      els.modelFileInput.value = ''; // reset
    }
  });
}

function handleModelUpload(file) {
  if (!file.name.endsWith('.pt')) {
    showUploadAlert('Only PyTorch weights (.pt) files are allowed.', 'error');
    return;
  }

  // Reset UI
  els.uploadProgressContainer.style.display = 'block';
  els.uploadProgressBar.style.width = '0%';
  els.uploadProgressPercent.textContent = '0%';
  els.uploadStatusText.textContent = 'Uploading ' + file.name + '...';
  els.uploadMsg.style.display = 'none';

  const formData = new FormData();
  formData.append('file', file);

  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/model/upload', true);

  // Track progress
  xhr.upload.addEventListener('progress', e => {
    if (e.lengthComputable) {
      const percentComplete = Math.round((e.loaded / e.total) * 100);
      els.uploadProgressBar.style.width = percentComplete + '%';
      els.uploadProgressPercent.textContent = percentComplete + '%';
      if (percentComplete === 100) {
        els.uploadStatusText.textContent = 'Saving file on Pi (processing)…';
      }
    }
  });

  // Response handler
  xhr.onload = () => {
    els.uploadProgressContainer.style.display = 'none';
    if (xhr.status === 200) {
      const resp = JSON.parse(xhr.responseText);
      showUploadAlert(resp.message || 'Model uploaded successfully!', 'success');
      updateModelInfo();
    } else {
      let errMsg = 'Upload failed.';
      try {
        const resp = JSON.parse(xhr.responseText);
        errMsg = resp.detail || errMsg;
      } catch (err) {}
      showUploadAlert(errMsg, 'error');
    }
  };

  xhr.onerror = () => {
    els.uploadProgressContainer.style.display = 'none';
    showUploadAlert('A network error occurred during upload.', 'error');
  };

  xhr.send(formData);
}

function showUploadAlert(text, type) {
  els.uploadMsg.textContent = text;
  els.uploadMsg.className = 'upload-alert upload-alert--' + type;
  els.uploadMsg.style.display = 'block';
}

// ── Config Parameters API ──────────────────────────────────────
async function updateConfigFields() {
  try {
    // Skip updating inputs if the user is currently editing/focusing on any of them
    const inputs = [els.configFps, els.configSensitivity, els.configCooldown, els.configConfidence];
    if (inputs.some(input => input && document.activeElement === input)) {
      return;
    }
    
    const data = await apiFetch('/api/config');
    if (els.configFps) els.configFps.value = data.fps;
    if (els.configSensitivity) els.configSensitivity.value = data.motion_sensitivity;
    if (els.configCooldown) els.configCooldown.value = data.check_interval_seconds;
    if (els.configConfidence) els.configConfidence.value = data.confidence_threshold;
  } catch (e) {
    console.warn('config-get:', e);
  }
}

// ── Settings Submit Handling ───────────────────────────────────
if (els.configForm) {
  els.configForm.addEventListener('submit', async e => {
    e.preventDefault();
    
    showConfigAlert('Saving settings...', 'success');
    
    const payload = {
      fps: parseInt(els.configFps.value, 10),
      motion_sensitivity: parseInt(els.configSensitivity.value, 10),
      check_interval_seconds: parseFloat(els.configCooldown.value),
      confidence_threshold: parseFloat(els.configConfidence.value)
    };

    try {
      const res = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      
      const data = await res.json();
      if (res.ok) {
        showConfigAlert(data.message || 'Settings saved successfully!', 'success');
        updateConfigFields();
      } else {
        showConfigAlert(data.detail || 'Failed to save settings.', 'error');
      }
    } catch (err) {
      showConfigAlert('Network error occurred while saving settings.', 'error');
      console.error(err);
    }
  });
}

function showConfigAlert(text, type) {
  if (!els.configMsg) return;
  els.configMsg.textContent = text;
  els.configMsg.className = 'upload-alert upload-alert--' + type;
  els.configMsg.style.display = 'block';
  
  if (type === 'success' && text !== 'Saving settings...') {
    setTimeout(() => {
      if (els.configMsg.textContent === text) {
        els.configMsg.style.display = 'none';
      }
    }, 5000);
  }
}

// ── Polling ───────────────────────────────────────────────────
refreshAll();
setInterval(refreshAll, POLL_INTERVAL_MS);
