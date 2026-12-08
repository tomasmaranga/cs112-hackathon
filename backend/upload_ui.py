"""Self-contained HTML UI for degree sheet upload, course confirmation, and session resume."""

UPLOAD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SIS Course Copilot — Degree Sheet Setup</title>
  <style>
    :root {
      --bg: #0f172a; --card: #1e293b; --border: #334155;
      --text: #f8fafc; --muted: #94a3b8; --accent: #38bdf8;
      --green: #22c55e; --amber: #f59e0b; --red: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.5; padding: 32px 16px;
    }
    .container { max-width: 820px; margin: 0 auto; }
    h1 { margin: 0 0 6px; font-size: 26px; }
    .subtitle { color: var(--muted); margin: 0 0 24px; font-size: 14px; }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 12px;
      padding: 20px; margin-bottom: 20px;
    }
    .card h2 { margin: 0 0 12px; font-size: 18px; }
    .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
    label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 6px; }
    input[type="text"], input[type="file"], select {
      width: 100%; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border);
      background: #0f172a; color: var(--text); font-size: 14px;
    }
    .field { flex: 1; min-width: 220px; margin-bottom: 14px; }
    button {
      background: var(--accent); color: #0f172a; border: none; border-radius: 8px;
      padding: 10px 16px; font-weight: 600; font-size: 14px; cursor: pointer;
    }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    button.secondary { background: #334155; color: var(--text); }
    button.danger { background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.4); }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600;
      background: rgba(56,189,248,0.15); color: var(--accent);
    }
    .badge.green { background: rgba(34,197,94,0.15); color: #86efac; }
    .badge.amber { background: rgba(245,158,11,0.15); color: #fcd34d; }
    .course-list { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 14px; }
    .chip {
      display: inline-flex; align-items: center; gap: 8px; padding: 6px 10px;
      background: #0f172a; border: 1px solid var(--border); border-radius: 8px; font-size: 13px;
    }
    .chip small { color: var(--muted); }
    .chip button {
      background: transparent; color: var(--muted); padding: 0 4px; font-size: 15px; line-height: 1;
    }
    .chip button:hover { color: var(--red); }
    .hidden { display: none; }
    .status { font-size: 13px; color: var(--muted); margin-top: 8px; }
    .req-row {
      display: flex; justify-content: space-between; align-items: center;
      padding: 10px 0; border-bottom: 1px solid var(--border); font-size: 14px;
    }
    .req-row:last-child { border-bottom: none; }
  </style>
</head>
<body>
  <div class="container">
    <h1>SIS Course Copilot</h1>
    <p class="subtitle">Upload your Tufts degree audit PDF, confirm your parsed courses, and save your session.</p>

    <!-- Previous session prompt -->
    <div id="resumeCard" class="card hidden">
      <div class="row" style="justify-content: space-between;">
        <div>
          <h2 style="margin-bottom:4px;">Continue previous session?</h2>
          <div id="resumeInfo" class="subtitle" style="margin:0;"></div>
        </div>
        <div class="row">
          <button id="continueBtn">Continue Session</button>
          <button id="resetBtn" class="secondary">Upload New Sheet</button>
        </div>
      </div>
    </div>

    <!-- Step 1: Upload + Major selection -->
    <div id="uploadCard" class="card">
      <h2>1. Upload Degree Sheet &amp; Select Major</h2>
      <div class="row">
        <div class="field">
          <label for="pdfFile">Degree Audit / Transcript PDF</label>
          <input type="file" id="pdfFile" accept="application/pdf,.pdf" />
        </div>
        <div class="field">
          <label for="majorSelect">Target Major / Degree Sheet</label>
          <select id="majorSelect"></select>
        </div>
      </div>
      <button id="parseBtn">Parse Degree Sheet</button>
      <div id="parseStatus" class="status"></div>
    </div>

    <!-- Step 2: Confirm parsed courses -->
    <div id="confirmCard" class="card hidden">
      <div class="row" style="justify-content: space-between; margin-bottom: 10px;">
        <h2 style="margin:0;">2. Confirm Your Courses</h2>
        <span id="parserBadge" class="badge"></span>
      </div>
      <p class="subtitle" style="margin-bottom: 14px;">
        Verify the extracted courses below. Remove any mistakes or add missing courses before saving.
      </p>

      <div class="row">
        <div class="field">
          <label for="studentName">Student Name</label>
          <input type="text" id="studentName" placeholder="Your name" />
        </div>
        <div class="field">
          <label for="confirmMajorSelect">Major</label>
          <select id="confirmMajorSelect"></select>
        </div>
      </div>

      <label>Completed / Taken Courses (<span id="takenCount">0</span>)</label>
      <div id="takenList" class="course-list"></div>
      <div class="row" style="margin-bottom: 16px;">
        <input type="text" id="addTakenInput" placeholder="Add course (e.g. CS 15)" style="max-width:220px;" />
        <button id="addTakenBtn" class="secondary" type="button">Add Taken</button>
      </div>

      <label>In-Progress Courses (<span id="ipCount">0</span>)</label>
      <div id="ipList" class="course-list"></div>
      <div class="row" style="margin-bottom: 18px;">
        <input type="text" id="addIpInput" placeholder="Add IP course (e.g. CS 105)" style="max-width:220px;" />
        <button id="addIpBtn" class="secondary" type="button">Add In-Progress</button>
      </div>

      <div class="row">
        <button id="confirmBtn">Confirm &amp; Save Session</button>
        <span id="confirmStatus" class="status" style="margin:0;"></span>
      </div>
    </div>

    <!-- Step 3: Degree progress summary -->
    <div id="summaryCard" class="card hidden">
      <div class="row" style="justify-content: space-between; margin-bottom: 10px;">
        <h2 style="margin:0;">Active Session — Degree Progress</h2>
        <button id="editSessionBtn" class="secondary" type="button">Edit Courses</button>
      </div>
      <div id="summaryMeta" class="subtitle" style="margin-bottom: 12px;"></div>
      <div id="summaryRows"></div>
    </div>
  </div>

  <script>
    let majors = [];
    let state = {
      student: { name: "Student" },
      taken: [],
      inProgress: [],
      majorId: "comp_bscs_2028",
      parserMode: "llm"
    };

    const $ = (id) => document.getElementById(id);

    async function loadMajors() {
      const res = await fetch("/api/majors");
      majors = await res.json();
      const opts = majors.map(m => `<option value="${m.id}">${m.name}</option>`).join("");
      $("majorSelect").innerHTML = opts;
      $("confirmMajorSelect").innerHTML = opts;
    }

    function renderChips(containerId, items, countId, onRemove) {
      $(countId).textContent = items.length;
      $(containerId).innerHTML = items.map((c, idx) => {
        const label = typeof c === "string" ? c : c.code;
        const meta = (typeof c === "object" && (c.title || c.grade))
          ? `<small>${[c.title, c.grade].filter(Boolean).join(" · ")}</small>` : "";
        return `<span class="chip"><strong>${label}</strong>${meta}<button type="button" data-idx="${idx}" title="Remove">×</button></span>`;
      }).join("");
      $(containerId).querySelectorAll("button").forEach(btn => {
        btn.onclick = () => onRemove(Number(btn.dataset.idx));
      });
    }

    function renderConfirm() {
      $("studentName").value = state.student.name || "Student";
      $("confirmMajorSelect").value = state.majorId;
      $("parserBadge").textContent = state.parserMode === "llm" ? "Parsed with LLMProxy" : "Regex fallback";
      renderChips("takenList", state.taken, "takenCount", (i) => {
        state.taken.splice(i, 1);
        renderConfirm();
      });
      renderChips("ipList", state.inProgress, "ipCount", (i) => {
        state.inProgress.splice(i, 1);
        renderConfirm();
      });
      $("confirmCard").classList.remove("hidden");
    }

    async function loadSummary() {
      const res = await fetch("/api/session/summary");
      if (!res.ok) return;
      const data = await res.json();
      $("summaryMeta").textContent = `${data.student?.name || "Student"} · ${data.major_name} · ${data.taken_count} taken (${data.in_progress_count} in-progress)`;
      $("summaryRows").innerHTML = (data.requirements || []).map(r => {
        const badge = r.left === 0
          ? `<span class="badge green">Done (${r.satisfied_count}/${r.needed})</span>`
          : `<span class="badge amber">${r.left} left (${r.satisfied_count}/${r.needed})</span>`;
        return `<div class="req-row"><div><strong>${r.category}</strong></div><div>${badge}</div></div>`;
      }).join("");
      $("summaryCard").classList.remove("hidden");
    }

    async function checkExistingSession() {
      const res = await fetch("/api/session");
      if (!res.ok) return;
      const sess = await res.json();
      if (!sess.active) return;
      const s = sess.session;
      const m = majors.find(x => x.id === s.major_id);
      $("resumeInfo").textContent =
        `${s.student?.name || "Student"} · ${m ? m.name : s.major_id} · ${s.taken_courses.length} taken, ${s.in_progress_courses.length} in-progress`;
      $("resumeCard").classList.remove("hidden");

      $("continueBtn").onclick = async () => {
        state.student = s.student || { name: "Student" };
        state.taken = s.taken_courses.map(c => ({ code: c }));
        state.inProgress = s.in_progress_courses.map(c => ({ code: c }));
        state.majorId = s.major_id;
        $("resumeCard").classList.add("hidden");
        await loadSummary();
      };

      $("resetBtn").onclick = async () => {
        await fetch("/api/session", { method: "DELETE" });
        $("resumeCard").classList.add("hidden");
        $("summaryCard").classList.add("hidden");
        $("confirmCard").classList.add("hidden");
      };
    }

    $("parseBtn").onclick = async () => {
      const file = $("pdfFile").files[0];
      if (!file) {
        $("parseStatus").textContent = "Please choose a PDF file first.";
        return;
      }
      $("parseBtn").disabled = true;
      $("parseStatus").textContent = "Extracting text and parsing with LLMProxy...";
      const fd = new FormData();
      fd.append("file", file);
      fd.append("major_id", $("majorSelect").value);
      try {
        const res = await fetch("/api/session/parse", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Parse failed");
        state.student = data.student || { name: "Student" };
        state.taken = data.taken_courses || [];
        state.inProgress = data.in_progress_courses || [];
        state.majorId = data.major_id || $("majorSelect").value;
        state.parserMode = data.parser_mode || "llm";
        $("parseStatus").textContent = `Parsed ${state.taken.length} taken and ${state.inProgress.length} in-progress courses. Please confirm below.`;
        renderConfirm();
      } catch (err) {
        $("parseStatus").textContent = "Error: " + err.message;
      } finally {
        $("parseBtn").disabled = false;
      }
    };

    $("addTakenBtn").onclick = () => {
      const val = $("addTakenInput").value.trim().toUpperCase();
      if (!val) return;
      state.taken.push({ code: val });
      $("addTakenInput").value = "";
      renderConfirm();
    };

    $("addIpBtn").onclick = () => {
      const val = $("addIpInput").value.trim().toUpperCase();
      if (!val) return;
      state.inProgress.push({ code: val, grade: "IP" });
      $("addIpInput").value = "";
      renderConfirm();
    };

    $("confirmBtn").onclick = async () => {
      $("confirmBtn").disabled = true;
      $("confirmStatus").textContent = "Saving session...";
      const payload = {
        student: { ...state.student, name: $("studentName").value.trim() || "Student" },
        major_id: $("confirmMajorSelect").value,
        taken_courses: state.taken.map(c => typeof c === "string" ? c : c.code),
        in_progress_courses: state.inProgress.map(c => typeof c === "string" ? c : c.code),
      };
      try {
        const res = await fetch("/api/session/confirm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Save failed");
        $("confirmStatus").textContent = "Session saved!";
        await loadSummary();
      } catch (err) {
        $("confirmStatus").textContent = "Error: " + err.message;
      } finally {
        $("confirmBtn").disabled = false;
      }
    };

    $("editSessionBtn").onclick = () => renderConfirm();

    (async () => {
      await loadMajors();
      await checkExistingSession();
    })();
  </script>
</body>
</html>
"""
