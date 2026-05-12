/* Whisper Transcribe — frontend logic.
   Talks to: GET /api/config, POST /transcribe, GET /progress/<job_id> (SSE), GET /download/<file> */
'use strict';

(function () {
  const $ = (id) => document.getElementById(id);
  const API = ''; // same origin

  // ── elements ───────────────────────────────────────────────────────────────
  const el = {
    themeToggle: $('themeToggle'),
    year: $('year'),
    form: $('transcribeForm'),
    dropzone: $('dropzone'),
    dropPrompt: $('dropPrompt'),
    fileChip: $('fileChip'),
    fileInput: $('fileInput'),
    fileName: $('fileName'),
    fileSize: $('fileSize'),
    removeFile: $('removeFile'),
    fileError: $('fileError'),
    formatHint: $('formatHint'),
    language: $('language'),
    format: $('format'),
    model: $('model'),
    translate: $('translate'),
    wordTimestamps: $('wordTimestamps'),
    noCondition: $('noCondition'),
    submitBtn: $('submitBtn'),
    btnLabel: document.querySelector('#submitBtn .btn-label'),
    btnSpinner: document.querySelector('#submitBtn .btn-spinner'),
    progress: $('progress'),
    progressFill: $('progressFill'),
    progressPct: $('progressPct'),
    progressEta: $('progressEta'),
    progressStatus: $('progressStatus'),
    emptyState: $('emptyState'),
    resultBody: $('resultBody'),
    resultError: $('resultError'),
    resultErrorMsg: $('resultErrorMsg'),
    langName: $('langName'),
    langConf: $('langConf'),
    fmtBadge: $('fmtBadge'),
    modelBadge: $('modelBadge'),
    cachedBadge: $('cachedBadge'),
    resultTitle: $('resultTitle'),
    transcriptText: $('transcriptText'),
    copyBtn: $('copyBtn'),
    downloadBtn: $('downloadBtn'),
    resetBtn: $('resetBtn'),
  };

  let appConfig = {
    languages: { auto: 'Auto-detect', en: 'English' },
    language_names: {},
    formats: { srt: 'SRT subtitles (.srt)' },
    models: ['large-v3'],
    default_model: 'large-v3',
    default_format: 'srt',
    max_upload_mb: 500,
    allowed_extensions: ['mp3', 'wav', 'm4a', 'mp4', 'mkv', 'mov', 'webm'],
  };
  let currentFile = null;
  let currentEs = null;
  let busy = false;

  // ── helpers ────────────────────────────────────────────────────────────────
  function humanSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    return (bytes / (1024 * 1024 * 1024)).toFixed(2) + ' GB';
  }
  function fmtClock(seconds) {
    seconds = Math.max(0, Math.round(seconds || 0));
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    return `${m}:${String(s).padStart(2, '0')}`;
  }
  function tsLabel(seconds) {
    seconds = Math.max(0, seconds || 0);
    const total = Math.floor(seconds);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const ms = Math.round((seconds - total) * 1000);
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${String(ms).padStart(3, '0')}`;
  }
  function extOf(name) {
    const i = name.lastIndexOf('.');
    return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
  }
  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function show(node) { node.classList.remove('hidden'); }
  function hide(node) { node.classList.add('hidden'); }

  // ── theme ──────────────────────────────────────────────────────────────────
  el.themeToggle.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('theme', next); } catch (e) {}
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', next === 'dark' ? '#fbbf24' : '#0ea5e9');
  });
  if (el.year) el.year.textContent = String(new Date().getFullYear());

  // ── load config ────────────────────────────────────────────────────────────
  async function loadConfig() {
    try {
      const res = await fetch(`${API}/api/config`, { cache: 'no-store' });
      if (res.ok) appConfig = Object.assign(appConfig, await res.json());
    } catch (e) {
      console.warn('Could not load /api/config — using defaults.', e);
    }
    // languages
    el.language.innerHTML = '';
    for (const [code, name] of Object.entries(appConfig.languages)) {
      el.language.add(new Option(name, code));
    }
    // formats
    el.format.innerHTML = '';
    for (const [key, label] of Object.entries(appConfig.formats)) {
      el.format.add(new Option(label, key));
    }
    el.format.value = appConfig.default_format in appConfig.formats ? appConfig.default_format : Object.keys(appConfig.formats)[0];
    // models
    el.model.innerHTML = '';
    const accuracy = { tiny: 'fastest', base: 'fast', small: 'balanced', medium: 'accurate', 'large-v2': 'most accurate', 'large-v3': 'most accurate' };
    for (const m of appConfig.models) {
      const tag = m === appConfig.default_model ? ' — default' : (accuracy[m] ? ` — ${accuracy[m]}` : '');
      el.model.add(new Option(`${m}${tag}`, m));
    }
    el.model.value = appConfig.models.includes(appConfig.default_model) ? appConfig.default_model : appConfig.models[0];
    // hint
    const exts = (appConfig.allowed_extensions || []).slice(0, 6).map((e) => e.toUpperCase()).join(', ');
    el.formatHint.textContent = `${exts || 'audio & video'} & more, up to ${appConfig.max_upload_mb} MB`;
  }

  // ── file selection ─────────────────────────────────────────────────────────
  function clearFileError() { hide(el.fileError); el.fileError.textContent = ''; }
  function setFileError(msg) {
    el.fileError.innerHTML = `<svg class="icon"><use href="#i-alert"/></svg><span>${escapeHtml(msg)}</span>`;
    show(el.fileError);
  }
  function validateFile(file) {
    const ext = extOf(file.name);
    const allowed = appConfig.allowed_extensions || [];
    if (allowed.length && !allowed.includes(ext)) {
      return `Unsupported file type ".${ext || '?'}". Allowed: ${allowed.map((e) => '.' + e).join(', ')}.`;
    }
    const maxBytes = (appConfig.max_upload_mb || 500) * 1024 * 1024;
    if (file.size > maxBytes) {
      return `File is ${humanSize(file.size)} — the limit is ${appConfig.max_upload_mb} MB.`;
    }
    if (file.size === 0) return 'That file is empty.';
    return null;
  }
  function selectFile(file) {
    clearFileError();
    if (!file) return;
    const err = validateFile(file);
    if (err) { currentFile = null; el.fileInput.value = ''; setFileError(err); return; }
    currentFile = file;
    el.fileName.textContent = file.name;
    el.fileSize.textContent = humanSize(file.size);
    hide(el.dropPrompt);
    show(el.fileChip);
  }
  function clearFile() {
    currentFile = null;
    el.fileInput.value = '';
    show(el.dropPrompt);
    hide(el.fileChip);
    clearFileError();
  }

  el.dropzone.addEventListener('click', (e) => {
    if (e.target.closest('#removeFile')) return; // handled separately
    el.fileInput.click();
  });
  el.dropzone.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.fileInput.click(); }
  });
  el.fileInput.addEventListener('change', () => { if (el.fileInput.files.length) selectFile(el.fileInput.files[0]); });
  el.removeFile.addEventListener('click', (e) => { e.stopPropagation(); clearFile(); });

  ['dragenter', 'dragover'].forEach((evt) =>
    el.dropzone.addEventListener(evt, (e) => { e.preventDefault(); e.stopPropagation(); el.dropzone.classList.add('dragover'); }));
  ['dragleave', 'dragend'].forEach((evt) =>
    el.dropzone.addEventListener(evt, (e) => { e.preventDefault(); e.stopPropagation(); el.dropzone.classList.remove('dragover'); }));
  el.dropzone.addEventListener('drop', (e) => {
    e.preventDefault(); e.stopPropagation();
    el.dropzone.classList.remove('dragover');
    const files = e.dataTransfer && e.dataTransfer.files;
    if (files && files.length) {
      try { el.fileInput.files = files; } catch (err) { /* not assignable in some browsers */ }
      selectFile(files[0]);
    }
  });
  // prevent the browser from navigating away when a file is dropped outside the zone
  ['dragover', 'drop'].forEach((evt) => window.addEventListener(evt, (e) => { if (e.target !== el.dropzone && !el.dropzone.contains(e.target)) e.preventDefault(); }));

  // ── progress / busy UI ─────────────────────────────────────────────────────
  function setBusy(on) {
    busy = on;
    el.submitBtn.disabled = on;
    el.submitBtn.classList.toggle('is-busy', on);
    el.btnLabel.classList.toggle('hidden', on);
    el.btnSpinner.classList.toggle('hidden', !on);
  }
  function resetProgress() {
    el.progress.className = 'progress hidden';
    el.progressFill.style.width = '0%';
    el.progressPct.textContent = '0%';
    el.progressEta.textContent = '';
    el.progressStatus.textContent = 'Starting…';
  }
  function setProgress(pct, status, etaSeconds) {
    show(el.progress);
    const p = Math.max(0, Math.min(100, pct || 0));
    el.progressFill.style.width = p + '%';
    el.progressPct.textContent = Math.round(p) + '%';
    el.progressStatus.textContent = status || '';
    el.progressEta.textContent = (etaSeconds != null && etaSeconds > 1 && p < 100) ? `~${fmtClock(etaSeconds)} left` : '';
  }

  // ── result rendering ───────────────────────────────────────────────────────
  function languageLabel(code) {
    if (!code) return 'Unknown';
    return (appConfig.language_names && appConfig.language_names[code]) || (appConfig.languages && appConfig.languages[code]) || code.toUpperCase();
  }
  function buildTranscriptHtml(result) {
    const segs = result.segments || [];
    const fmt = result.format;
    if (!segs.length) return escapeHtml(result.text || '(empty transcript)');
    if (fmt === 'txt') {
      return escapeHtml(segs.map((s) => s.text).join(' ').replace(/\s+/g, ' ').trim());
    }
    // timestamped view for srt / vtt / txt_ts / tsv / json previews
    return segs.map((s) =>
      `<span class="ts">[${tsLabel(s.start)} → ${tsLabel(s.end)}]</span> ${escapeHtml(s.text)}`
    ).join('\n');
  }
  function showResult(result) {
    hide(el.emptyState);
    hide(el.resultError);
    show(el.resultBody);

    el.langName.textContent = languageLabel(result.language);
    const conf = result.language_probability != null ? Math.round(result.language_probability * 100) : null;
    if (conf != null) { el.langConf.textContent = `${conf}%`; show(el.langConf); } else { hide(el.langConf); }

    el.fmtBadge.textContent = (result.format || '').toUpperCase().replace('_', '+');
    el.modelBadge.textContent = result.model_size || '';
    el.modelBadge.classList.toggle('hidden', !result.model_size);
    el.cachedBadge.classList.toggle('hidden', !result.cached);

    el.resultTitle.textContent = result.task === 'translate' ? 'English translation' : 'Transcript';
    el.transcriptText.innerHTML = buildTranscriptHtml(result);

    el.downloadBtn.href = `${API}${result.download_url}`;
    el.downloadBtn.setAttribute('download', result.filename || 'transcript');
    el.copyBtn.dataset.url = `${API}${result.download_url}`;
  }
  function showError(message) {
    hide(el.emptyState);
    hide(el.resultBody);
    el.resultErrorMsg.textContent = message || 'Unknown error.';
    show(el.resultError);
  }

  el.copyBtn.addEventListener('click', async () => {
    // copy the exact downloadable file content (falls back to the on-screen preview)
    let text = el.transcriptText.textContent || '';
    const url = el.copyBtn.dataset.url;
    if (url) {
      try { const r = await fetch(url); if (r.ok) text = await r.text(); } catch (e) { /* keep preview */ }
    }
    try {
      await navigator.clipboard.writeText(text);
      const span = el.copyBtn.querySelector('span');
      const use = el.copyBtn.querySelector('use');
      const prev = span.textContent;
      span.textContent = 'Copied!';
      use.setAttribute('href', '#i-check');
      setTimeout(() => { span.textContent = prev; use.setAttribute('href', '#i-copy'); }, 1500);
    } catch (e) {
      // clipboard unavailable (e.g. non-secure context): select the preview so the user can Ctrl-C
      const range = document.createRange();
      range.selectNodeContents(el.transcriptText);
      const sel = window.getSelection();
      sel.removeAllRanges(); sel.addRange(range);
    }
  });

  el.resetBtn.addEventListener('click', () => {
    if (currentEs) { currentEs.close(); currentEs = null; }
    setBusy(false);
    resetProgress();
    clearFile();
    hide(el.resultBody);
    hide(el.resultError);
    show(el.emptyState);
  });

  // ── submit ─────────────────────────────────────────────────────────────────
  el.form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (busy) return;
    clearFileError();
    if (!currentFile) { setFileError('Please choose an audio or video file first.'); return; }
    const err = validateFile(currentFile);
    if (err) { setFileError(err); return; }

    setBusy(true);
    hide(el.resultError);
    resetProgress();
    setProgress(0, 'Uploading file…', null);

    const fd = new FormData();
    fd.append('file', currentFile);
    fd.append('language', el.language.value);
    fd.append('format', el.format.value);
    fd.append('model_size', el.model.value);
    if (el.translate.checked) fd.append('translate', 'on');
    if (el.wordTimestamps.checked) fd.append('word_timestamps', 'on');
    if (el.noCondition.checked) fd.append('no_condition', 'on');

    let jobId;
    try {
      const res = await fetch(`${API}/transcribe`, { method: 'POST', body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Server returned ${res.status}.`);
      jobId = data.job_id;
      if (!jobId) throw new Error('Server did not return a job id.');
    } catch (e2) {
      setBusy(false);
      el.progress.classList.add('is-error');
      el.progressFill.style.width = '100%';
      el.progressStatus.textContent = 'Upload failed';
      showError(e2.message || String(e2));
      return;
    }

    setProgress(2, 'Queued — preparing model…', null);
    listenForProgress(jobId);
  });

  function listenForProgress(jobId) {
    if (currentEs) { currentEs.close(); currentEs = null; }
    const es = new EventSource(`${API}/progress/${encodeURIComponent(jobId)}`);
    currentEs = es;
    let finished = false;
    let reconnects = 0;

    es.addEventListener('open', () => { reconnects = 0; });
    es.onmessage = (ev) => {
      let d; try { d = JSON.parse(ev.data); } catch (e) { return; }
      setProgress(d.percent || 0, d.status || 'Working…', d.eta);
    };
    es.addEventListener('done', (ev) => {
      finished = true;
      let result; try { result = JSON.parse(ev.data); } catch (e) { result = {}; }
      es.close(); currentEs = null;
      el.progress.classList.add('is-done');
      setProgress(100, result.cached ? 'Loaded from cache' : 'Transcription complete', 0);
      setTimeout(() => { hide(el.progress); }, 1400);
      setBusy(false);
      showResult(result);
    });
    es.addEventListener('error', (ev) => {
      // a server-sent error frame carries data; a dropped connection does not
      if (ev && ev.data) {
        finished = true;
        let msg = 'Transcription failed.';
        try { const d = JSON.parse(ev.data); if (d.error) msg = d.error; } catch (e) {}
        es.close(); currentEs = null;
        el.progress.classList.add('is-error');
        el.progressFill.style.width = '100%';
        el.progressStatus.textContent = 'Failed';
        setBusy(false);
        showError(msg);
        return;
      }
      if (finished) return;
      // transient drop: EventSource auto-reconnects and the server resumes the stream —
      // only give up after several consecutive failures.
      reconnects += 1;
      if (reconnects <= 8 && es.readyState !== EventSource.CLOSED) {
        el.progressStatus.textContent = 'Reconnecting…';
        return;
      }
      es.close(); currentEs = null;
      el.progress.classList.add('is-error');
      el.progressStatus.textContent = 'Connection lost';
      setBusy(false);
      showError('Lost the connection while transcribing. The job may still be running on the server — try refreshing.');
    });
  }

  // ── init ───────────────────────────────────────────────────────────────────
  loadConfig();
})();
