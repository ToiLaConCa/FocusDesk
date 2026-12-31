/**
 * FocusDesk documents of a subject: their list, the files being read and what the server says about them.
 */

function renderDetailDocsList(docs, list, subjectId) {
  if (!docs || docs.length === 0) {
    list.innerHTML = `<div class="muted">Chưa có tài liệu nào. Hãy chọn file PDF, Word (.docx), PowerPoint (.pptx), MD hoặc TXT để tải lên nhé.</div>`;
    return;
  }
  list.innerHTML = docs
    .map(
      (d) => `
      <div class="doc-item">
        <div>
          <div class="inline-icon-label" style="font-weight:700; font-size:0.9rem;">${getDocIcon(d.file_type)}<span>${escapeHtml(d.filename)}</span></div>
          <div style="font-size:0.76rem; color:var(--soft);">
            ${escapeHtml((d.file_type || "").toUpperCase())} • ${d.chunk_count} đoạn kiến thức • ${Math.round(d.char_count / 100) / 10}k ký tự
          </div>
        </div>
        <div class="doc-actions">
          <button type="button" class="btn btn-sm btn-ghost" onclick="FocusDeskReview.open(${Number(d.id)})" aria-label="Xem lại câu hỏi của ${escapeHtml(d.filename)}">Xem lại câu hỏi${d.question_count ? ` (${Number(d.question_count)})` : ""}</button>
          <button class="btn btn-sm btn-danger-outline" data-name="${escapeHtml(d.filename)}" aria-label="Xóa ${escapeHtml(d.filename)}" onclick="handleDeleteDoc(${d.id}, ${Number(subjectId ?? d.subject_id ?? 0)}, this.dataset.name)">Xóa</button>
        </div>
      </div>
    `
    )
    .join("");
}

function getDocIcon(fileType) {
  const t = (fileType || "").toLowerCase();
  if (t === "pdf" || t === "docx" || t === "doc") return FocusDeckIcons.svg("file-text");
  if (t === "pptx" || t === "ppt") return FocusDeckIcons.svg("layers");
  if (t === "md" || t === "markdown") return FocusDeckIcons.svg("file-code");
  return FocusDeckIcons.svg("file");
}

function newUploadId() {
  return typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : "upl-" + Date.now() + "-" + Math.random().toString(36).substring(2, 9);
}

/** The job as the server knows it. An upload that repeats an earlier one is answered with that job, which may have ended long ago. */
async function takenJob(res, file, subjectId, snap) {
  const over = res.status === "ready" || res.status === "failed";
  const seen = over ? await api(`/api/jobs/${encodeURIComponent(res.job_id)}`, { timeoutMs: 5000 }, snap).catch(() => null) : null;
  // Not seen: "received", so that startUploadPolling asks again.
  const { status, progress, error, result } = seen || { status: over ? "received" : res.status || "received", progress: 0.1, error: null, result: null };
  return { id: res.job_id, filename: file.name, file, subjectId, status, progress, error, result, existing: res.status === "ready" };
}

/** What the card says about a finished file: the server's own words, or that the subject had it before. */
function readyJobText(job) {
  if (!job.existing) return job.result?.message || "";
  const kept = job.result?.filename;
  return kept && kept !== job.filename ? `Nội dung này đã có sẵn trong môn với tên “${kept}”.` : "Tài liệu này đã có sẵn trong môn, không cần thêm lại.";
}

/** Hands one file to the server, which reads it and makes its questions in the background (CONTRACT C27). Returns the job's id; throws when it was not taken. */
async function sendDocument(file, subjectId, sha256, uploadId, snap) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("subject_id", subjectId);
  fd.append("upload_id", uploadId);
  if (sha256) fd.append("sha256", sha256);
  const res = await api("/api/uploads", {
    method: "POST",
    body: fd, timeoutMs: 60000 + file.size / 50, // 50 KB/s, or it goes to the waiting list
  }, snap);
  const job = await takenJob(res, file, subjectId, snap);
  FocusDeskSession.commitIfCurrent(snap, () => {
    activeUploadJobs[job.id] = job;
  });
  if (window.FocusDeckDB) {
    FocusDeckDB.put("jobs", { id: res.job_id, filename: file.name, subject_id: subjectId, status: job.status, progress: job.progress }, snap.owner).catch(() => {});
  }
  return res.job_id;
}

/** The page of the subject shows it itself; elsewhere a short word tells how it went. */
function sayDocumentIsDone(job) {
  const watching = state.detailSubjectId === job.subjectId && !document.getElementById("subjectDetailModal").classList.contains("hidden");
  const words = job.status === "ready" ? readyJobText(job) : job.status === "failed" ? job.error?.detail : "";
  if (words && !watching) showToast(`${job.filename}: ${words}`, 6000);
}

function renderUploadJobs() {
  const container = document.getElementById("detailUploadJobs");
  if (!container) return;

  const jobList = Object.values(activeUploadJobs).filter(
    (j) => j.subjectId === state.detailSubjectId
  );

  if (jobList.length === 0) {
    container.innerHTML = "";
    container.classList.add("hidden");
    return;
  }

  container.classList.remove("hidden");
  container.innerHTML = jobList
    .map((job) => {
      let badgeHtml = "";
      if (job.status === "received") {
        badgeHtml = `<span class="job-badge job-badge-received inline-icon-label">${FocusDeckIcons.svg("clock")}<span>Chờ xử lý</span></span>`;
      } else if (job.status === "parsing") {
        badgeHtml = `<span class="job-badge job-badge-processing inline-icon-label">${FocusDeckIcons.svg("refresh-cw")}<span>Đang trích xuất</span></span>`;
      } else if (job.status === "generating") {
        const { parts_done: done, parts_total: total } = job.result || {};
        const step = total ? `Đang tạo câu: phần ${Math.min(Number(done) + 1, Number(total))}/${Number(total)}` : "Đang tạo câu hỏi";
        badgeHtml = `<span class="job-badge job-badge-processing inline-icon-label">${FocusDeckIcons.svg("sparkles")}<span>${step}</span></span>`;
      } else if (job.status === "ready") {
        badgeHtml = `<span class="job-badge job-badge-ready inline-icon-label">${FocusDeckIcons.svg("check-circle")}<span>Sẵn sàng</span></span>`;
      } else if (job.status === "failed") {
        badgeHtml = `<span class="job-badge job-badge-failed inline-icon-label">${FocusDeckIcons.svg("x-circle")}<span>Lỗi</span></span>`;
      } else {
        badgeHtml = `<span class="job-badge job-badge-received">${escapeHtml(job.status)}</span>`;
      }

      const progressPercent = Math.min(100, Math.max(0, Math.round((job.progress || 0) * 100)));
      const progressScale = (progressPercent / 100).toFixed(2);

      let errorHtml = "";
      if (job.status === "failed") {
        const errMsg = jobErrorText(job.error);
        errorHtml = `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-top:2px;">
            <span style="color:var(--danger-text-on-dark); font-size:0.75rem;">${escapeHtml(errMsg)}</span>
            <button class="job-retry-btn inline-icon-label" aria-label="Thử lại tải lên tài liệu" onclick="handleRetryUploadJob('${escapeHtml(job.id)}')">${FocusDeckIcons.svg("refresh-cw")}<span>Thử lại</span></button>
          </div>
        `;
      }

      return `
        <div class="job-item" id="job-card-${escapeHtml(job.id)}">
          <div class="job-header">
            <div class="job-filename" title="${escapeHtml(job.filename)}">${escapeHtml(job.filename)}</div>
            <div>${badgeHtml}</div>
          </div>
          <div class="job-progress-track">
            <div class="job-progress-fill" style="transform: scaleX(${progressScale});"></div>
          </div>
          ${errorHtml}
          <p class="job-message hidden"></p>
        </div>
      `;
    })
    .join("");
  // What the server says about the finished file, word for word.
  jobList.forEach((job) => {
    const line = container.querySelector(`#job-card-${CSS.escape(job.id)} .job-message`);
    line.textContent = job.status === "ready" ? readyJobText(job) : "";
    line.classList.toggle("hidden", !line.textContent);
  });
}

// Once per finished upload, only while its own subject is open.
function showUploadWarnings(subjectId) {
  const jobs = Object.values(activeUploadJobs).filter(
    (job) => job.subjectId === subjectId && !job.warned && job.result?.warnings?.length > 0
  );
  if (jobs.length === 0) return;
  jobs.forEach((job) => (job.warned = true));
  renderUploadWarnings(
    jobs.map((job) => ({ filename: job.filename, items: job.result.warnings })),
    document.getElementById("detailUploadWarnings")
  );
}
