"""Render the injected sidebar fragment.

Everything is inline-styled and namespaced under #sis-copilot so SIS's CSS can't
restyle it and it can't restyle SIS. All values are auto-escaped.
"""
from jinja2 import Environment

_env = Environment(autoescape=True)

TEMPLATE = _env.from_string("""
<div id="sis-copilot"{% if session_id %} data-session-id="{{ session_id }}"{% endif %} style="all:initial;position:fixed;top:72px;right:16px;z-index:2147483647;width:320px;max-height:calc(100vh - 96px);overflow:auto;box-sizing:border-box;background:#ffffff;color:#1f2933;border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:14px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 36px 10px 14px;background:#3172ae;color:#ffffff;border-radius:10px 10px 0 0;min-height:40px;box-sizing:border-box;">
    <span style="font-weight:600;font-size:13px;letter-spacing:.02em;">SIS Course Copilot</span>
    <div style="display:flex;align-items:center;gap:8px;">
      {% if student_name %}
      <span role="button" tabindex="0" onclick="var b=this;b.style.opacity='0.6';b.textContent='Loading...';var sid=(window.__sisCopilotSession&&window.__sisCopilotSession.get())||'';fetch('/__copilot/enrich?action=reset&session_id='+encodeURIComponent(sid),{method:'POST',credentials:'omit',body:'reset'}).then(function(r){return r.text();}).then(function(frag){if(window.__sisCopilotShow){window.__sisCopilotShow(frag);}});" style="cursor:pointer;font-size:11px;font-weight:500;color:#ffffff;background:rgba(255,255,255,0.18);padding:2px 8px;border-radius:999px;white-space:nowrap;line-height:1.4;">Change sheet</span>
      {% endif %}
      <span role="button" tabindex="0" onclick="var b=document.getElementById('sis-copilot-body');var h=b.style.display==='none';b.style.display=h?'block':'none';this.textContent=h?'–':'+';" style="cursor:pointer;font-size:18px;line-height:1;width:22px;height:22px;display:inline-flex;align-items:center;justify-content:center;color:#ffffff;" aria-label="Toggle sidebar">–</span>
    </div>
  </div>
  <div id="sis-copilot-body" style="padding:12px 14px;">
    <div style="font-size:12px;color:#5f6b7a;">{{ c.code or "Course" }}</div>
    <div style="font-size:16px;font-weight:600;margin:2px 0 8px;">{{ c.title or "Untitled course" }}</div>
    {% if c.instructor %}<div style="font-size:13px;color:#3e4c59;">{{ c.instructor }}</div>{% endif %}
    {% for t in c.meeting_times %}<div style="font-size:12px;color:#5f6b7a;">{{ t }}</div>{% endfor %}

    {# --- degree fit --- #}
    <div style="margin-top:12px;padding:10px;border-radius:8px;background:{{ fit_bg }};border:1px solid {{ fit_border }};">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:4px;">Degree fit</div>
      <div style="font-weight:600;color:{{ fit_fg }};">{{ fit_headline }}</div>
      {% if fit.prereqs_met is sameas false %}
      <div style="font-size:13px;color:#a61b1b;margin-top:4px;">Missing prereqs: {{ fit.missing_prereqs | join(", ") }}</div>
      {% elif fit.prereqs_met %}
      <div style="font-size:13px;color:#3e4c59;margin-top:4px;">Prereqs met ✓</div>
      {% endif %}
      <div style="font-size:11px;color:#7b8794;margin-top:6px;">Source: {{ student_name or "your degree sheet" }}{% if fit.stub %} (demo data){% endif %}</div>
    </div>

    {# --- reputation --- #}
    <div style="margin-top:10px;padding:10px;border-radius:8px;background:#f5f7fa;border:1px solid #e4e7eb;">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:6px;">Professor reputation</div>
      {% if rating %}
      <div style="display:flex;gap:12px;">
        <div><div style="font-size:20px;font-weight:600;">{{ "%.1f"|format(rating.rating) }}</div><div style="font-size:11px;color:#5f6b7a;">rating /5</div></div>
        <div><div style="font-size:20px;font-weight:600;">{{ "%.1f"|format(rating.difficulty) }}</div><div style="font-size:11px;color:#5f6b7a;">difficulty /5</div></div>
        {% if rating.would_take_again is not none %}
        <div><div style="font-size:20px;font-weight:600;">{{ (rating.would_take_again * 100)|round|int }}%</div><div style="font-size:11px;color:#5f6b7a;">would retake</div></div>
        {% endif %}
      </div>
      <div style="font-size:11px;color:#7b8794;margin-top:6px;">Source: {{ rating.source }}{% if rating.stub %} (demo data){% endif %}. Self-selected reviews.</div>
      {% else %}
      <div style="font-size:13px;color:#5f6b7a;">No rating found{% if c.instructor %} for {{ c.instructor }}{% endif %}.</div>
      {% endif %}
    </div>

    {# --- LLM blurb --- #}
    {% if blurb %}
    <div style="margin-top:10px;">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:4px;">Why this fits you</div>
      <div style="font-size:13px;">{{ blurb }}</div>
      <div style="font-size:11px;color:#7b8794;margin-top:4px;">{% if blurb.ai %}AI-generated{% else %}Summary from your degree sheet (no AI){% endif %}</div>
    </div>
    {% endif %}

    {# --- seat pulse --- #}
    {% if pulse %}
    <div style="margin-top:10px;padding:10px;border-radius:8px;background:#f5f7fa;border:1px solid #e4e7eb;">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:4px;">Seat pulse</div>
      <div style="font-weight:600;font-size:13px;margin-bottom:6px;">{{ pulse.headline }}</div>
      {% for s in pulse.sections %}
      <div style="display:flex;align-items:baseline;gap:6px;font-size:12px;margin-bottom:3px;">
        <span style="display:inline-block;min-width:58px;padding:0 6px;border-radius:999px;text-align:center;font-weight:600;font-size:11px;{% if s.status == 'O' %}background:#e8f5ec;color:#1d6b38;{% elif s.status == 'W' %}background:#fff8e1;color:#8a6100;{% else %}background:#fdecea;color:#a61b1b;{% endif %}">{{ s.status_label }}</span>
        <span style="font-weight:500;">{{ s.section }}</span>
        {% if s.note %}<span style="color:#5f6b7a;">{{ s.note }}</span>{% endif %}
      </div>
      {% endfor %}
      <div style="font-size:11px;color:#7b8794;margin-top:6px;">Source: SIS searches seen by Copilot{% if pulse.mock %} (includes demo history){% endif %}.</div>
    </div>
    {% endif %}

    {# --- crowd tips (roadmap) --- #}
    <div style="margin-top:10px;">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:4px;">Student tips</div>
      {% for tip in tips %}<div style="font-size:13px;margin-bottom:4px;">“{{ tip }}”</div>
      {% else %}<div style="font-size:13px;color:#5f6b7a;">No tips yet.</div>{% endfor %}
    </div>

    <div style="margin-top:12px;padding-top:8px;border-top:1px solid #e4e7eb;font-size:11px;color:#7b8794;">
      Unofficial — confirm with your advisor. This tool never registers you for anything.
    </div>
  </div>
</div>
""")

SETUP_TEMPLATE = _env.from_string("""
<div id="sis-copilot"{% if reset %} data-reset="1"{% endif %} style="all:initial;position:fixed;top:72px;right:16px;z-index:2147483647;width:340px;max-height:calc(100vh - 96px);overflow:auto;box-sizing:border-box;background:#ffffff;color:#1f2933;border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:13px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 36px 10px 14px;background:#3172ae;color:#ffffff;border-radius:10px 10px 0 0;min-height:40px;box-sizing:border-box;">
    <span style="font-weight:600;font-size:13px;letter-spacing:.02em;">SIS Course Copilot</span>
    <span role="button" tabindex="0" onclick="var b=document.getElementById('sis-copilot-body');var h=b.style.display==='none';b.style.display=h?'block':'none';this.textContent=h?'–':'+';" style="cursor:pointer;font-size:18px;line-height:1;width:22px;height:22px;display:inline-flex;align-items:center;justify-content:center;color:#ffffff;" aria-label="Toggle sidebar">–</span>
  </div>
  <div id="sis-copilot-body" style="padding:12px 14px;">
    <div id="sc-step1">
      <div style="font-weight:600;font-size:14px;margin-bottom:4px;">Upload Degree Sheet</div>
      <div style="font-size:12px;color:#5f6b7a;margin-bottom:10px;">Upload your Tufts degree audit PDF and pick your major to personalize course fit.</div>

      <label style="display:block;font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">DEGREE AUDIT PDF</label>
      <input id="sc-pdf" type="file" accept="application/pdf,.pdf" style="width:100%;font-size:12px;margin-bottom:10px;" />

      <label style="display:block;font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">TARGET MAJOR</label>
      <select id="sc-major" style="width:100%;padding:6px 8px;border:1px solid #cbd2d9;border-radius:6px;font-size:12px;background:#fff;color:#1f2933;margin-bottom:10px;">
        {% for m in majors %}
        <option value="{{ m.id }}">{{ m.name }}</option>
        {% endfor %}
      </select>

      <div id="sc-parse-btn" role="button" tabindex="0" style="width:100%;box-sizing:border-box;text-align:center;padding:8px 12px;background:#3172ae;color:#fff;border-radius:6px;font-weight:600;font-size:13px;cursor:pointer;">Parse Degree Sheet</div>
      <div id="sc-parse-status" style="font-size:12px;color:#5f6b7a;margin-top:6px;"></div>
    </div>

    <div id="sc-step2" style="display:none;">
      <div style="font-weight:600;font-size:14px;margin-bottom:4px;">Confirm Your Courses</div>
      <div style="font-size:12px;color:#5f6b7a;margin-bottom:8px;">Remove any mistakes or add missing courses before saving.</div>

      <div style="font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">TAKEN (<span id="sc-taken-n">0</span>)</div>
      <div id="sc-taken-list" style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:6px;"></div>
      <div style="display:flex;gap:6px;margin-bottom:10px;">
        <input id="sc-add-taken" type="text" placeholder="e.g. CS 15" style="flex:1;padding:5px 8px;border:1px solid #cbd2d9;border-radius:5px;font-size:12px;" />
        <div id="sc-add-taken-btn" role="button" tabindex="0" style="padding:5px 10px;background:#e4e7eb;color:#1f2933;border-radius:5px;font-size:12px;font-weight:600;cursor:pointer;display:flex;align-items:center;">Add</div>
      </div>

      <div style="font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">IN PROGRESS (<span id="sc-ip-n">0</span>)</div>
      <div id="sc-ip-list" style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:6px;"></div>
      <div style="display:flex;gap:6px;margin-bottom:12px;">
        <input id="sc-add-ip" type="text" placeholder="e.g. CS 105" style="flex:1;padding:5px 8px;border:1px solid #cbd2d9;border-radius:5px;font-size:12px;" />
        <div id="sc-add-ip-btn" role="button" tabindex="0" style="padding:5px 10px;background:#e4e7eb;color:#1f2933;border-radius:5px;font-size:12px;font-weight:600;cursor:pointer;display:flex;align-items:center;">Add</div>
      </div>

      <div id="sc-confirm-btn" role="button" tabindex="0" style="width:100%;box-sizing:border-box;text-align:center;padding:8px 12px;background:#1d6b38;color:#fff;border-radius:6px;font-weight:600;font-size:13px;cursor:pointer;">Confirm &amp; Save Session</div>
      <div id="sc-confirm-status" style="font-size:12px;color:#5f6b7a;margin-top:6px;"></div>
    </div>
  </div>
  <script>
  (function(){
    var st = { student: { name: "Student" }, taken: [], ip: [], majorId: "comp_bscs_2028" };
    function el(id){ return document.getElementById(id); }
    function normCode(raw){
      var m = /\b([A-Z]{2,6})[\s\-]?0*(\d+[A-Z]?)\b/.exec((raw || "").toUpperCase());
      if (!m) return "";
      var dept = m[1] === "COMP" ? "CS" : m[1];
      return dept + " " + m[2];
    }
    function hasCode(arr, code){
      return arr.some(function(item){
        var c = typeof item === "string" ? item : item.code;
        return normCode(c) === code;
      });
    }
    function renderChips(boxId, countId, arr){
      el(countId).textContent = arr.length;
      el(boxId).innerHTML = "";
      arr.forEach(function(item, i){
        var code = typeof item === "string" ? item : item.code;
        var chip = document.createElement("span");
        chip.style.cssText = "display:inline-flex;align-items:center;gap:5px;padding:3px 8px;background:#f0f4f8;border:1px solid #d5dbe1;border-radius:999px;font-size:11px;color:#1f2933;";
        chip.textContent = code + " ";
        var x = document.createElement("span");
        x.setAttribute("role", "button");
        x.textContent = "×";
        x.style.cssText = "cursor:pointer;color:#7b8794;font-weight:700;font-size:13px;line-height:1;";
        x.onclick = function(){ arr.splice(i, 1); renderAll(); };
        chip.appendChild(x);
        el(boxId).appendChild(chip);
      });
    }
    function renderAll(){
      renderChips("sc-taken-list", "sc-taken-n", st.taken);
      renderChips("sc-ip-list", "sc-ip-n", st.ip);
    }
    el("sc-parse-btn").onclick = function(){
      var btn = el("sc-parse-btn");
      if (btn.dataset.busy === "1") return;
      var f = el("sc-pdf").files[0];
      if (!f){ el("sc-parse-status").textContent = "Select a PDF first."; return; }
      btn.dataset.busy = "1";
      btn.style.opacity = "0.6";
      el("sc-parse-status").textContent = "Parsing with LLMProxy...";
      var reader = new FileReader();
      reader.onload = function(){
        fetch("/__copilot/enrich?action=parse", {
          method: "POST",
          credentials: "omit",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pdf_base64: reader.result, major_id: el("sc-major").value })
        })
          .then(function(r){ return r.json().then(function(d){ if(!r.ok) throw new Error(d.error||"Parse failed"); return d; }); })
          .then(function(d){
            st.student = d.student || { name: "Student" };
            st.taken = d.taken_courses || [];
            st.ip = d.in_progress_courses || [];
            st.majorId = d.major_id || el("sc-major").value;
            el("sc-step1").style.display = "none";
            el("sc-step2").style.display = "block";
            renderAll();
          })
          .catch(function(e){ el("sc-parse-status").textContent = "Error: " + e.message; })
          .finally(function(){ btn.dataset.busy = "0"; btn.style.opacity = "1"; });
      };
      reader.readAsDataURL(f);
    };
    el("sc-add-taken-btn").onclick = function(){
      var code = normCode(el("sc-add-taken").value);
      if (!code){ el("sc-confirm-status").textContent = "Enter a valid course code (e.g. CS 15)."; return; }
      if (hasCode(st.taken, code) || hasCode(st.ip, code)){
        el("sc-confirm-status").textContent = code + " is already in your list.";
      } else {
        st.taken.push({ code: code });
        el("sc-confirm-status").textContent = "";
      }
      el("sc-add-taken").value = "";
      renderAll();
    };
    el("sc-add-ip-btn").onclick = function(){
      var code = normCode(el("sc-add-ip").value);
      if (!code){ el("sc-confirm-status").textContent = "Enter a valid course code (e.g. CS 105)."; return; }
      if (hasCode(st.ip, code) || hasCode(st.taken, code)){
        el("sc-confirm-status").textContent = code + " is already in your list.";
      } else {
        st.ip.push({ code: code });
        el("sc-confirm-status").textContent = "";
      }
      el("sc-add-ip").value = "";
      renderAll();
    };
    el("sc-confirm-btn").onclick = function(){
      var btn = el("sc-confirm-btn");
      if (btn.dataset.busy === "1") return;
      btn.dataset.busy = "1";
      btn.style.opacity = "0.6";
      el("sc-confirm-status").textContent = "Saving...";
      fetch("/__copilot/enrich?action=confirm", {
        method: "POST",
        credentials: "omit",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          student: st.student,
          major_id: st.majorId,
          taken_courses: st.taken.map(function(c){ return typeof c === "string" ? c : c.code; }),
          in_progress_courses: st.ip.map(function(c){ return typeof c === "string" ? c : c.code; }),
          course_html: window.__sisCopilotLastHtml || "<html><body><h1>Course</h1></body></html>",
          course_code: window.__sisCopilotLastCourse || ""
        })
      })
      .then(function(r){ return r.text(); })
      .then(function(frag){
        if (window.__sisCopilotShow && frag.indexOf("sis-copilot") !== -1) {
          window.__sisCopilotShow(frag);
        } else {
          location.reload();
        }
      })
      .catch(function(e){ el("sc-confirm-status").textContent = "Error: " + e.message; btn.dataset.busy = "0"; btn.style.opacity = "1"; });
    };
  })();
  </script>
</div>
""")


def _fit_style(fit):
    if fit.get("already_taken"):
        return "Already taken", "#fff8e1", "#f0d58a", "#8a6100"
    if fit.get("counts_toward"):
        head = f"Counts toward: {fit['counts_toward']}"
        if fit.get("left") is not None and fit.get("needed") is not None:
            head += f" ({fit['left']} of {fit['needed']} left)"
        return head, "#e8f5ec", "#a8d5b5", "#1d6b38"
    return "Doesn't fill a remaining requirement", "#f5f7fa", "#e4e7eb", "#3e4c59"


def render_sidebar(course, fit, rating, blurb, tips=(), student_name=None, session_id=None, pulse=None):
    fit = fit or {}
    headline, bg, border, fg = _fit_style(fit)
    return TEMPLATE.render(
        c=course, fit=fit, rating=rating, blurb=blurb, tips=list(tips),
        fit_headline=headline, fit_bg=bg, fit_border=border, fit_fg=fg,
        student_name=student_name, session_id=session_id, pulse=pulse,
    ).strip()


def render_setup_sidebar(majors, reset=False):
    return SETUP_TEMPLATE.render(majors=list(majors or []), reset=reset).strip()


def render_hardcoded():
    """Step-1 sidebar for Person A: no parsing, no lookups."""
    return render_sidebar(
        {"code": "CS 112", "title": "Networks and Protocols",
         "instructor": "Demo Instructor", "meeting_times": ["MoWe 10:30AM–11:45AM"]},
        {"counts_toward": "CS elective", "left": 1, "needed": 2,
         "prereqs_met": True, "stub": True},
        {"rating": 4.2, "difficulty": 3.1, "would_take_again": 0.85,
         "source": "RateMyProfessor", "stub": True},
        "Hardcoded sidebar: if you can see this on an SIS page, injection works.",
    )
