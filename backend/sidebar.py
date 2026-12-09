"""Render the injected sidebar fragment.

Everything is inline-styled and namespaced under #sis-copilot so SIS's CSS can't
restyle it and it can't restyle SIS. All values are auto-escaped.
"""
from jinja2 import Environment

_env = Environment(autoescape=True)

TEMPLATE = _env.from_string("""
<div id="sis-copilot" style="all:initial;position:fixed;top:72px;right:16px;z-index:2147483647;width:320px;max-height:calc(100vh - 96px);overflow:auto;box-sizing:border-box;background:#ffffff;color:#1f2933;border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:14px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 34px 10px 14px;background:#3172ae;color:#ffffff;border-radius:10px 10px 0 0;">
    <span style="font-weight:600;font-size:13px;letter-spacing:.02em;">SIS Course Copilot</span>
    <button type="button" onclick="var b=document.getElementById('sis-copilot-body');var h=b.style.display==='none';b.style.display=h?'block':'none';this.textContent=h?'–':'+';" style="all:unset;cursor:pointer;font-size:18px;line-height:1;padding:0 4px;color:#ffffff;" aria-label="Toggle sidebar">–</button>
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

    {# --- crowd tips (roadmap) --- #}
    <div style="margin-top:10px;">
      <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:#5f6b7a;margin-bottom:4px;">Student tips</div>
      {% for tip in tips %}<div style="font-size:13px;margin-bottom:4px;">“{{ tip }}”</div>
      {% else %}<div style="font-size:13px;color:#5f6b7a;">No tips yet.</div>{% endfor %}
    </div>

    <div style="margin-top:12px;padding-top:8px;border-top:1px solid #e4e7eb;font-size:11px;color:#7b8794;display:flex;justify-content:space-between;align-items:flex-end;gap:8px;">
      <span>Unofficial — confirm with your advisor. This tool never registers you for anything.</span>
      {% if student_name %}
      <button type="button" onclick="var btn=this;btn.disabled=true;btn.textContent='Loading...';fetch('http://localhost:5000/api/session',{method:'DELETE',credentials:'include'}).then(function(){return fetch('http://localhost:5000/enrich',{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:JSON.stringify({html:'<html><body></body></html>'})});}).then(function(r){return r.text();}).then(function(frag){var cur=document.getElementById('sis-copilot');if(cur&&frag.indexOf('sis-copilot')!==-1){var h=document.createElement('div');h.innerHTML=frag;var p=h.querySelector('#sis-copilot');if(p){cur.replaceWith(p);p.querySelectorAll('script').forEach(function(os){var s=document.createElement('script');s.textContent=os.textContent;os.parentNode.replaceChild(s,os);});}}});" style="all:unset;cursor:pointer;color:#3172ae;text-decoration:underline;white-space:nowrap;flex-shrink:0;">Change sheet</button>
      {% endif %}
    </div>
  </div>
</div>
""")

SETUP_TEMPLATE = _env.from_string("""
<div id="sis-copilot" style="all:initial;position:fixed;top:72px;right:16px;z-index:2147483647;width:340px;max-height:calc(100vh - 96px);overflow:auto;box-sizing:border-box;background:#ffffff;color:#1f2933;border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:13px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 14px;background:#3172ae;color:#ffffff;border-radius:10px 10px 0 0;">
    <span style="font-weight:600;font-size:13px;letter-spacing:.02em;">SIS Course Copilot</span>
    <button type="button" onclick="var b=document.getElementById('sis-copilot-body');var h=b.style.display==='none';b.style.display=h?'block':'none';this.textContent=h?'–':'+';" style="all:unset;cursor:pointer;font-size:18px;line-height:1;padding:0 4px;color:#ffffff;" aria-label="Toggle sidebar">–</button>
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

      <button id="sc-parse-btn" type="button" style="width:100%;padding:8px 12px;background:#3172ae;color:#fff;border:none;border-radius:6px;font-weight:600;font-size:13px;cursor:pointer;">Parse Degree Sheet</button>
      <div id="sc-parse-status" style="font-size:12px;color:#5f6b7a;margin-top:6px;"></div>
    </div>

    <div id="sc-step2" style="display:none;">
      <div style="font-weight:600;font-size:14px;margin-bottom:4px;">Confirm Your Courses</div>
      <div style="font-size:12px;color:#5f6b7a;margin-bottom:8px;">Remove any mistakes or add missing courses before saving.</div>

      <div style="font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">TAKEN (<span id="sc-taken-n">0</span>)</div>
      <div id="sc-taken-list" style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px;"></div>
      <div style="display:flex;gap:4px;margin-bottom:10px;">
        <input id="sc-add-taken" type="text" placeholder="e.g. CS 15" style="flex:1;padding:4px 6px;border:1px solid #cbd2d9;border-radius:5px;font-size:12px;" />
        <button id="sc-add-taken-btn" type="button" style="padding:4px 8px;background:#e4e7eb;color:#1f2933;border:none;border-radius:5px;font-size:12px;cursor:pointer;">Add</button>
      </div>

      <div style="font-size:11px;font-weight:600;color:#5f6b7a;margin-bottom:4px;">IN PROGRESS (<span id="sc-ip-n">0</span>)</div>
      <div id="sc-ip-list" style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px;"></div>
      <div style="display:flex;gap:4px;margin-bottom:12px;">
        <input id="sc-add-ip" type="text" placeholder="e.g. CS 105" style="flex:1;padding:4px 6px;border:1px solid #cbd2d9;border-radius:5px;font-size:12px;" />
        <button id="sc-add-ip-btn" type="button" style="padding:4px 8px;background:#e4e7eb;color:#1f2933;border:none;border-radius:5px;font-size:12px;cursor:pointer;">Add</button>
      </div>

      <button id="sc-confirm-btn" type="button" style="width:100%;padding:8px 12px;background:#1d6b38;color:#fff;border:none;border-radius:6px;font-weight:600;font-size:13px;cursor:pointer;">Confirm &amp; Save Session</button>
      <div id="sc-confirm-status" style="font-size:12px;color:#5f6b7a;margin-top:6px;"></div>
    </div>
  </div>
  <script>
  (function(){
    var API = "http://localhost:5000";
    var st = { student: { name: "Student" }, taken: [], ip: [], majorId: "comp_bscs_2028" };
    function el(id){ return document.getElementById(id); }
    function renderChips(boxId, countId, arr){
      el(countId).textContent = arr.length;
      el(boxId).innerHTML = "";
      arr.forEach(function(item, i){
        var code = typeof item === "string" ? item : item.code;
        var chip = document.createElement("span");
        chip.style.cssText = "display:inline-flex;align-items:center;gap:4px;padding:2px 7px;background:#f0f4f8;border:1px solid #d5dbe1;border-radius:999px;font-size:11px;";
        chip.textContent = code + " ";
        var x = document.createElement("button");
        x.type = "button"; x.textContent = "×";
        x.style.cssText = "all:unset;cursor:pointer;color:#7b8794;font-weight:700;";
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
      var f = el("sc-pdf").files[0];
      if (!f){ el("sc-parse-status").textContent = "Select a PDF first."; return; }
      el("sc-parse-btn").disabled = true;
      el("sc-parse-status").textContent = "Parsing with LLMProxy...";
      var fd = new FormData();
      fd.append("file", f);
      fd.append("major_id", el("sc-major").value);
      fetch(API + "/api/session/parse", { method: "POST", body: fd, credentials: "include" })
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
        .finally(function(){ el("sc-parse-btn").disabled = false; });
    };
    el("sc-add-taken-btn").onclick = function(){
      var v = el("sc-add-taken").value.trim().toUpperCase();
      if (v){ st.taken.push({ code: v }); el("sc-add-taken").value = ""; renderAll(); }
    };
    el("sc-add-ip-btn").onclick = function(){
      var v = el("sc-add-ip").value.trim().toUpperCase();
      if (v){ st.ip.push({ code: v }); el("sc-add-ip").value = ""; renderAll(); }
    };
    el("sc-confirm-btn").onclick = function(){
      el("sc-confirm-btn").disabled = true;
      el("sc-confirm-status").textContent = "Saving...";
      fetch(API + "/api/session/confirm", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          student: st.student,
          major_id: st.majorId,
          taken_courses: st.taken.map(function(c){ return typeof c === "string" ? c : c.code; }),
          in_progress_courses: st.ip.map(function(c){ return typeof c === "string" ? c : c.code; })
        })
      })
      .then(function(r){ if(!r.ok) throw new Error("Save failed"); return fetch(API + "/enrich", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ html: document.documentElement.outerHTML })
      }); })
      .then(function(r){ return r.text(); })
      .then(function(frag){
        var cur = document.getElementById("sis-copilot");
        if (cur && frag.indexOf("sis-copilot") !== -1) { cur.outerHTML = frag; }
        else { location.reload(); }
      })
      .catch(function(e){ el("sc-confirm-status").textContent = "Error: " + e.message; el("sc-confirm-btn").disabled = false; });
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


def render_sidebar(course, fit, rating, blurb, tips=(), student_name=None):
    fit = fit or {}
    headline, bg, border, fg = _fit_style(fit)
    return TEMPLATE.render(
        c=course, fit=fit, rating=rating, blurb=blurb, tips=list(tips),
        fit_headline=headline, fit_bg=bg, fit_border=border, fit_fg=fg,
        student_name=student_name,
    ).strip()


def render_setup_sidebar(majors):
    return SETUP_TEMPLATE.render(majors=list(majors or [])).strip()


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
