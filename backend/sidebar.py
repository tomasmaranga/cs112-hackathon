"""Render the injected sidebar fragment.

Everything is inline-styled and namespaced under #sis-copilot so SIS's CSS can't
restyle it and it can't restyle SIS. All values are auto-escaped.
"""
from jinja2 import Environment

_env = Environment(autoescape=True)

TEMPLATE = _env.from_string("""
<div id="sis-copilot" style="all:initial;position:fixed;top:72px;right:16px;z-index:2147483647;width:320px;max-height:calc(100vh - 96px);overflow:auto;box-sizing:border-box;background:#ffffff;color:#1f2933;border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);font:14px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 14px;background:#3172ae;color:#ffffff;border-radius:10px 10px 0 0;">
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
      <div style="font-size:11px;color:#7b8794;margin-top:6px;">Source: your degree sheet{% if fit.stub %} (demo data){% endif %}</div>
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

    <div style="margin-top:12px;padding-top:8px;border-top:1px solid #e4e7eb;font-size:11px;color:#7b8794;">
      Unofficial — confirm with your advisor. This tool never registers you for anything.
    </div>
  </div>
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


def render_sidebar(course, fit, rating, blurb, tips=()):
    fit = fit or {}
    headline, bg, border, fg = _fit_style(fit)
    return TEMPLATE.render(
        c=course, fit=fit, rating=rating, blurb=blurb, tips=list(tips),
        fit_headline=headline, fit_bg=bg, fit_border=border, fit_fg=fg,
    ).strip()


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
