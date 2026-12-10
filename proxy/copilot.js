/* SIS Course Copilot: injected by the proxy into the SIS class-search page.
 *
 * SIS renders search results client-side as .tfp_accordion_row blocks. We add a
 * "Copilot" button to each one; clicking it POSTs that course's facts to
 * /__copilot/enrich on the SIS origin, which the proxy answers itself by
 * calling the Python backend. The returned fragment (#sis-copilot) is shown
 * as a fixed sidebar.
 */
(function () {
  if (window.__sisCopilot) return;
  window.__sisCopilot = true;

  var BTN_STYLE =
    "display:inline-flex;align-items:center;margin-left:10px;padding:3px 9px;" +
    "font:600 11px/1.2 -apple-system,BlinkMacSystemFont,sans-serif;color:#fff;" +
    "background:#3172ae;border:0;border-radius:999px;cursor:pointer;" +
    "vertical-align:middle;position:relative;top:-1px";

  function esc(s) {
    return String(s || "").replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function text(el) {
    return el ? el.textContent.replace(/\s+/g, " ").trim() : "";
  }

  // "CS-0015" -> "CS 15", "MATH-0042A" -> "MATH 42A"
  function normCode(raw) {
    var m = /([A-Z]{2,5})-?0*(\d+[A-Z]?)/.exec(raw || "");
    return m ? m[1] + " " + m[2] : "";
  }

  function courseFacts(row) {
    var head = row.querySelector("a.accorion-head");
    var title = text(head && head.querySelector("span"));
    var code = normCode(text(head));
    var desc = text(row.querySelector(".tfp-course-desc"));
    var faculty = [], meets = [];
    row.querySelectorAll(".tfp-ins").forEach(function (el) {
      var t = text(el);
      if (t && faculty.indexOf(t) < 0) faculty.push(t);
    });
    row.querySelectorAll(".tfp-loc > div:first-child").forEach(function (el) {
      var t = text(el);
      if (t && meets.indexOf(t) < 0) meets.push(t);
    });
    var named = faculty.filter(function (f) { return !/^staff$/i.test(f); });
    return { code: code, title: title, desc: desc,
             instructor: (named[0] || faculty[0] || ""), meets: meets };
  }

  // Same shape as backend/samples/fake_course.html, which parse.py understands.
  function factsToHtml(f) {
    return "<html><head><title>" + esc(f.code) + "</title></head><body>" +
      "<h1>" + esc(f.code + " - " + f.title) + "</h1><table>" +
      "<tr><th>Instructor</th><td>" + esc(f.instructor) + "</td></tr>" +
      f.meets.map(function (m) {
        return "<tr><th>Meets</th><td>" + esc(m) + "</td></tr>";
      }).join("") +
      "</table><h3>Description</h3><p>" + esc(f.desc) + "</p></body></html>";
  }

  function getCookieSession() {
    var m = /(?:^|;\s*)copilot_session=([^;]+)/.exec(document.cookie || "");
    return m ? decodeURIComponent(m[1]) : "";
  }
  function setCookieSession(sid) {
    if (!sid) return;
    document.cookie = "copilot_session=" + encodeURIComponent(sid) + "; path=/; max-age=2592000; SameSite=Lax";
  }
  function clearCookieSession() {
    document.cookie = "copilot_session=; path=/; max-age=0; SameSite=Lax";
  }
  window.__sisCopilotSession = { get: getCookieSession, set: setCookieSession, clear: clearCookieSession };

  function showPanel(html) {
    var old = document.getElementById("sis-copilot");
    if (old) old.remove();
    var holder = document.createElement("div");
    holder.innerHTML = html;
    var panel = holder.querySelector("#sis-copilot") || holder.firstElementChild;
    if (!panel) return;
    if (!panel.id) panel.id = "sis-copilot";
    var sid = panel.getAttribute("data-session-id");
    if (sid) setCookieSession(sid);
    if (panel.getAttribute("data-reset") === "1") clearCookieSession();
    var x = document.createElement("span");
    x.setAttribute("role", "button");
    x.setAttribute("tabindex", "0");
    x.textContent = "×";
    x.title = "Close";
    x.setAttribute("style",
      "position:absolute;top:9px;right:10px;width:22px;height:22px;" +
      "display:flex;align-items:center;justify-content:center;" +
      "font:18px/1 sans-serif;color:#ffffff;cursor:pointer;border-radius:4px");
    x.onclick = function () { panel.remove(); };
    panel.appendChild(x);
    document.body.appendChild(panel);
    panel.querySelectorAll("script").forEach(function (oldScript) {
      var s = document.createElement("script");
      s.textContent = oldScript.textContent;
      oldScript.parentNode.replaceChild(s, oldScript);
    });
  }
  window.__sisCopilotShow = showPanel;

  function status(msg) {
    showPanel('<div id="sis-copilot" style="position:fixed;top:72px;right:16px;' +
      "z-index:2147483647;width:320px;padding:14px;background:#fff;" +
      "border:1px solid #d5dbe1;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.18);" +
      'font:14px sans-serif;color:#1f2933">' + esc(msg) + "</div>");
  }

  function open(row, btn) {
    var f = courseFacts(row);
    if (!f.code) return;
    window.__sisCopilotLastCourse = f.code;
    window.__sisCopilotLastHtml = factsToHtml(f);
    status("Copilot is looking up " + f.code + "…");
    btn.disabled = true;
    var sid = getCookieSession();
    var url = "/__copilot/enrich?course=" + encodeURIComponent(f.code) +
      "&session_id=" + encodeURIComponent(sid || "none") +
      (currentTerm() ? "&term=" + currentTerm() : "");
    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "text/html; charset=utf-8" },
      body: window.__sisCopilotLastHtml,
      credentials: "omit",
    })
      .then(function (r) {
        if (r.status !== 200) throw new Error("status " + r.status);
        return r.text();
      })
      .then(function (html) {
        if (!html.trim()) throw new Error("empty");
        showPanel(html);
      })
      .catch(function () {
        status("Copilot backend is unavailable right now. SIS still works normally.");
      })
      .then(function () { btn.disabled = false; });
  }

  function decorate() {
    var rows = document.querySelectorAll(".tfp_accordion_row");
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      if (row.__copilot) continue;
      var head = row.querySelector("a.accorion-head");
      if (!head) continue;
      row.__copilot = true;
      var btn = document.createElement("span");
      btn.setAttribute("role", "button");
      btn.setAttribute("tabindex", "0");
      btn.textContent = "✦ Copilot";
      btn.title = "Degree fit, ratings and a summary for this course";
      btn.setAttribute("style", BTN_STYLE);
      btn.addEventListener("click", (function (r, b) {
        return function (e) {
          e.preventDefault();
          e.stopPropagation();  // don't toggle the SIS accordion
          open(r, b);
        };
      })(row, btn));
      head.appendChild(btn);
    }
  }

  // ---- Seat Pulse: forward a slim copy of every SIS search result ----------
  // SIS loads results as JSONP through jQuery (IScript_getSearchresultsAll3).
  // We wrap jQuery.ajax, and when that call succeeds we post just the section
  // statuses to the backend, which keeps a history of Open/Waitlist/Closed.
  function currentTerm() {
    var m = /\/term\/(\d{4})/.exec(location.hash || "");
    return m ? m[1] : "";
  }
  function slimSections(data) {
    var out = [];
    ((data && data.searchResults) || []).forEach(function (c) {
      var code = normCode(c.course_num || "");
      (c.sections || []).forEach(function (s) {
        (s.components || []).forEach(function (k) {
          var loc = (k.locations || [])[0] || {};
          out.push({ class_num: String(k.class_num || ""), course: code,
                     section: k.section_num || "", component: k.component || "",
                     status: k.status || "", instructor: loc.instructor || "" });
        });
      });
    });
    return out;
  }
  function observe(data, term) {
    var sections = slimSections(data);
    if (!sections.length || !term) return;
    fetch("/__copilot/enrich?action=observe&term=" + encodeURIComponent(term), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ term: term, sections: sections }),
      credentials: "omit",
    }).catch(function () {});
  }
  // SIS keeps its own jQuery copy as window.a_$ (the search uses
  // a_$.getJSON), so wrap that one and window.jQuery if they differ.
  function hookJquery(tries) {
    var found = false;
    [window.a_$, window.jQuery].forEach(function (jq) {
      if (jq && jq.ajax) { found = true; hookOne(jq); }
    });
    if (!found && tries > 0) setTimeout(function () { hookJquery(tries - 1); }, 250);
  }
  function hookOne(jq) {
    if (jq.ajax.__copilotHooked) return;
    var orig = jq.ajax;
    var wrapped = function (url, opts) {
      var o = typeof url === "object" ? url : (opts || {});
      var u = typeof url === "string" ? url : (o.url || "");
      var xhr = orig.apply(this, arguments);
      if (u.indexOf("getSearchresultsAll3") >= 0 && xhr && xhr.done) {
        var d = o.data || {};
        var term = (typeof d === "object" && d.term) ||
          ((/[?&]term=(\d{4})/.exec(typeof d === "string" ? d : u) || [])[1]) || currentTerm();
        xhr.done(function (data) { observe(data, String(term || "")); });
      }
      return xhr;
    };
    wrapped.__copilotHooked = true;
    jq.ajax = wrapped;
  }
  hookJquery(40);

  var pending = false;
  new MutationObserver(function () {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; decorate(); }, 150);
  }).observe(document.documentElement, { childList: true, subtree: true });
  decorate();
})();
