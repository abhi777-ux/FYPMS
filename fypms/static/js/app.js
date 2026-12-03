/* FYPMS single-page front end: hash router + role-based views. Talks to the Flask JSON API through window.Api. */
(function () {
  "use strict";
  var esc = UI.esc, toast = UI.toast, badge = UI.badge;
  var app = document.getElementById("app");
  var state = { user: null };

  var NAV = {
    student: [["Dashboard", "#/dashboard"], ["My Proposals", "#/proposals"], ["New Proposal", "#/proposals/new"], ["Milestones", "#/milestones"], ["Profile", "#/profile"]],
    guide: [["Dashboard", "#/dashboard"], ["Proposals", "#/proposals"], ["Milestones", "#/milestones"], ["Profile", "#/profile"]],
    examiner: [["Dashboard", "#/dashboard"], ["Projects", "#/proposals"], ["Profile", "#/profile"]],
    admin: [["Dashboard", "#/dashboard"], ["Proposals", "#/proposals"], ["Milestones", "#/milestones"], ["Rubrics", "#/rubrics"], ["Users", "#/users"], ["Profile", "#/profile"]]
  };

  function html(markup) { app.innerHTML = markup; }
  function go(hash) { if (location.hash === hash) { route(); } else { location.hash = hash; } }
  function fail(err) {
    if (err && err.status === 401) { state.user = null; renderChrome(); go("#/login"); return; }
    html('<div class="card error-card"><h2>Something went wrong</h2><p>' + esc(err && err.message ? err.message : err) + '</p><p><a href="#/dashboard">Back to dashboard</a></p></div>');
  }

  /* ------------------------------------------------------------------ chrome */
  function renderChrome() {
    var bar = document.getElementById("topbar");
    if (!state.user) { bar.hidden = true; return; }
    bar.hidden = false;
    var items = NAV[state.user.role] || [];
    document.getElementById("nav").innerHTML = items.map(function (i) {
      return '<a href="' + i[1] + '" data-nav="' + esc(i[1]) + '">' + esc(i[0]) + "</a>";
    }).join("");
    document.getElementById("who").textContent = state.user.name + " (" + state.user.role + ")";
    markActive();
  }
  function markActive() {
    var cur = location.hash || "#/dashboard", best = null;
    document.querySelectorAll("#nav a").forEach(function (a) {
      a.classList.remove("active");
      var t = a.getAttribute("data-nav");
      if (cur === t || cur.indexOf(t + "/") === 0) { if (!best || t.length > best.getAttribute("data-nav").length) { best = a; } }
    });
    if (best) { best.classList.add("active"); }
  }
  function refreshBadge() {
    if (!state.user) { return; }
    Api.get("/api/notifications").then(function (d) {
      var b = document.getElementById("badge");
      b.textContent = d.unread;
      b.hidden = d.unread === 0;
    }).catch(function () {});
  }

  /* ------------------------------------------------------------------ auth views */
  function viewLogin() {
    html('<div class="auth-card card"><h1>Sign in</h1><p class="muted">Final-Year Project Management System</p>' +
      '<form id="login-form" novalidate>' +
      '<label>Email or Roll No / Employee ID<input name="login" autocomplete="username" required></label>' +
      '<label>Password<input name="password" type="password" autocomplete="current-password" required></label>' +
      '<button class="btn" type="submit">Sign in</button></form>' +
      '<p class="muted">New here? <a href="#/register">Create an account</a></p></div>');
    UI.handleForm(document.getElementById("login-form"), function (form) {
      return Api.post("/api/auth/login", UI.formData(form)).then(function (d) {
        state.user = d.user; renderChrome(); go("#/dashboard");
      });
    });
  }

  function viewRegister() {
    html('<div class="auth-card card wide"><h1>Create account</h1>' +
      '<form id="reg-form" novalidate><div class="grid2">' +
      '<label>Full name<input name="name" required></label>' +
      '<label>Email<input name="email" type="email" required></label>' +
      '<label>University Roll No / Employee ID<input name="identifier" required></label>' +
      '<label>Role<select name="role"><option value="student">Student</option><option value="guide">Guide</option><option value="examiner">Examiner</option></select></label>' +
      '<label>Department<input name="department" required></label>' +
      '<label>Contact number<input name="contact" inputmode="tel" required></label>' +
      '<label>Password<input name="password" type="password" autocomplete="new-password" required><small>Min 8 characters, with a letter and a digit.</small></label>' +
      '</div><button class="btn" type="submit">Register</button></form>' +
      '<p class="muted">Already registered? <a href="#/login">Sign in</a></p></div>');
    UI.handleForm(document.getElementById("reg-form"), function (form) {
      return Api.post("/api/auth/register", UI.formData(form)).then(function (d) {
        toast(d.message, "success"); go("#/login");
      });
    });
  }

  /* ------------------------------------------------------------------ dashboard */
  function viewDashboard() {
    Api.get("/api/dashboard").then(function (d) {
      var cards = Object.keys(d.stats).map(function (k) {
        return '<div class="stat"><div class="stat-value">' + esc(d.stats[k]) + '</div><div class="stat-label">' + esc(k) + "</div></div>";
      }).join("");
      var tips = {
        student: "Submit a proposal, then track milestones and upload reports once it is approved.",
        guide: "Review proposals addressed to you and evaluate your groups' milestone reports.",
        examiner: "Evaluate final reports using the rubrics set by the coordinator.",
        admin: "Manage milestones, rubrics and users, and allocate guides to proposals."
      };
      html("<h1>Welcome, " + esc(state.user.name) + "</h1><p class=\"muted\">" + esc(tips[state.user.role]) + "</p>" +
        '<div class="stats">' + cards + "</div>" +
        (d.unread ? '<p><a href="#/notifications">You have ' + esc(d.unread) + " unread notification(s).</a></p>" : ""));
    }).catch(fail);
  }

  /* ------------------------------------------------------------------ proposals list / new */
  function viewProposals() {
    var role = state.user.role;
    Api.get("/api/proposals").then(function (d) {
      var rows = d.proposals.map(function (p) {
        return ['<a href="#/proposals/' + p.id + '">' + esc(p.code) + "</a>", esc(p.title), esc(p.team_name), esc(p.domain),
          badge(p.status), esc(p.assigned_guide || "-"), p.similarity_alert ? '<span class="pill pill-warn">Similar ' + esc(p.similarity_score) + "%</span>" : esc(p.similarity_score) + "%"];
      });
      html('<div class="row-between"><h1>' + (role === "student" ? "My proposals" : "Proposals") + "</h1>" +
        (role === "student" ? '<a class="btn" href="#/proposals/new">New proposal</a>' : "") + "</div>" +
        '<div class="filters"><label>Status <select id="status-filter"><option value="">All</option><option>Pending</option><option>Approved</option><option>Rejected</option></select></label></div>' +
        '<div id="plist">' + UI.table(["Proposal ID", "Title", "Team", "Domain", "Status", "Guide", "Similarity"], rows, "No proposals yet.") + "</div>");
      document.getElementById("status-filter").addEventListener("change", function (ev) {
        var s = ev.target.value;
        Api.get(s ? "/api/proposals?status=" + encodeURIComponent(s) : "/api/proposals").then(function (r) {
          document.getElementById("plist").innerHTML = UI.table(["Proposal ID", "Title", "Team", "Domain", "Status", "Guide", "Similarity"],
            r.proposals.map(function (p) {
              return ['<a href="#/proposals/' + p.id + '">' + esc(p.code) + "</a>", esc(p.title), esc(p.team_name), esc(p.domain), badge(p.status), esc(p.assigned_guide || "-"), esc(p.similarity_score) + "%"];
            }), "No proposals match this filter.");
        }).catch(fail);
      });
    }).catch(fail);
  }

  function viewNewProposal() {
    if (state.user.role !== "student") { go("#/proposals"); return; }
    Api.get("/api/guides").then(function (d) {
      var opts = '<option value="">No preference</option>' + d.guides.map(function (g) {
        return '<option value="' + esc(g.id) + '">' + esc(g.name) + " (" + esc(g.department) + ", " + esc(g.load) + "/" + esc(g.max_groups) + " groups)</option>";
      }).join("");
      html('<h1>Submit project proposal</h1><div class="card"><form id="prop-form" novalidate>' +
        '<div class="grid2"><label>Group / team name<input name="team_name" required></label>' +
        '<label>Project title<input name="title" required></label>' +
        '<label>Domain<input name="domain" placeholder="e.g. Web Development, AI/ML" required></label>' +
        '<label>Preferred guide<select name="preferred_guide_id">' + opts + "</select></label></div>" +
        '<label>Other team members (roll numbers, comma separated; you are added automatically)<input name="members" placeholder="13000124146, 13000124147"></label>' +
        '<label>Synopsis / abstract<textarea name="abstract" rows="6" required></textarea></label>' +
        '<label>Synopsis document (pdf, doc, docx, txt - max 10 MB)<input name="document" type="file" accept=".pdf,.doc,.docx,.txt" required></label>' +
        '<button class="btn" type="submit">Submit proposal</button></form></div>');
      UI.handleForm(document.getElementById("prop-form"), function (form) {
        return Api.post("/api/proposals", new FormData(form)).then(function (r) {
          toast(r.message, "success"); go("#/proposals/" + r.proposal.id);
        });
      });
    }).catch(fail);
  }

  /* ------------------------------------------------------------------ proposal detail */
  function viewProposal(id) {
    var role = state.user.role, me = state.user;
    Api.get("/api/proposals/" + id).then(function (pr) {
      var p = pr.proposal;
      var calls = [Api.get("/api/milestones"), Api.get("/api/proposals/" + id + "/log"), Api.get("/api/proposals/" + id + "/final"),
        Api.get("/api/proposals/" + id + "/grade")];
      if (p.status === "Approved") { calls.push(Api.get("/api/proposals/" + id + "/progress"), Api.get("/api/proposals/" + id + "/reports")); }
      var needGuides = (role === "admin" || role === "guide") && (p.status === "Pending" || (role === "admin" && p.status === "Approved"));
      var extra = [needGuides ? Api.get("/api/guides") : Promise.resolve(null)];
      var canEvalView = role === "admin" || role === "guide" || role === "examiner";
      extra.push(canEvalView && p.has_final_report ? Api.get("/api/proposals/" + id + "/evaluations") : Promise.resolve(null));
      extra.push((role === "guide" || role === "examiner") && p.has_final_report ? Api.get("/api/proposals/" + id + "/evaluation-status") : Promise.resolve(null));
      extra.push((role === "guide" || role === "examiner") && p.has_final_report ? Api.get("/api/rubrics") : Promise.resolve(null));
      return Promise.all([Promise.all(calls), Promise.all(extra)]).then(function (res) {
        renderProposal(p, res[0], res[1]);
      });
    }).catch(fail);
  }

  function renderProposal(p, base, extra) {
    var role = state.user.role, me = state.user;
    var milestones = base[0].milestones, log = base[1].log, final = base[2].final, grade = base[3].grade;
    var progress = base[4] ? base[4].progress : [], reports = base[5] ? base[5].reports : [];
    var guides = extra[0] ? extra[0].guides : [], evals = extra[1] ? extra[1].evaluations : [], est = extra[2], rubrics = extra[3] ? extra[3].rubrics : [];
    var isMember = role === "student" && p.members.some(function (m) { return m.id === me.id; });
    var isAssignedGuide = role === "guide" && p.assigned_guide_id === me.id;
    var out = [];

    out.push('<p><a href="#/proposals">&larr; Back to proposals</a></p>');
    out.push('<div class="row-between"><h1>' + esc(p.title) + "</h1>" + badge(p.status) + "</div>");
    out.push('<div class="card"><dl class="dl">' +
      "<dt>Proposal ID</dt><dd>" + esc(p.code) + "</dd><dt>Team</dt><dd>" + esc(p.team_name) + "</dd>" +
      "<dt>Members</dt><dd>" + p.members.map(function (m) { return esc(m.name) + " (" + esc(m.identifier) + ")"; }).join(", ") + "</dd>" +
      "<dt>Domain</dt><dd>" + esc(p.domain) + "</dd><dt>Preferred guide</dt><dd>" + esc(p.preferred_guide || "-") + "</dd>" +
      "<dt>Assigned guide</dt><dd>" + esc(p.assigned_guide || "-") + "</dd><dt>Submitted</dt><dd>" + UI.fmtDate(p.submitted_at) + "</dd>" +
      "<dt>Similarity</dt><dd>" + esc(p.similarity_score) + "%" + (p.similarity_alert ? ' <span class="pill pill-warn">High similarity</span>' : "") +
      (p.similar_to ? " &mdash; closest: " + esc(p.similar_to.code) + " " + esc(p.similar_to.title) : "") + "</dd>" +
      (p.remarks ? "<dt>Remarks</dt><dd>" + esc(p.remarks) + "</dd>" : "") +
      "<dt>Document</dt><dd><a href=\"/api/proposals/" + p.id + '/document">' + esc(p.document_name) + "</a></dd></dl>" +
      "<h3>Abstract</h3><p class=\"prewrap\">" + esc(p.abstract) + "</p></div>");

    /* FR-4 review */
    var canReview = p.status === "Pending" && (role === "admin" || (role === "guide" && (!p.preferred_guide_id || p.preferred_guide_id === me.id)));
    if (canReview) {
      var gopts = guides.map(function (g) {
        return '<option value="' + esc(g.id) + '"' + (g.id === (p.preferred_guide_id || (role === "guide" ? me.id : 0)) ? " selected" : "") + ">" + esc(g.name) + " (" + esc(g.load) + "/" + esc(g.max_groups) + ")</option>";
      }).join("");
      out.push('<div class="card"><h2>Review proposal</h2><form id="review-form" novalidate><div class="grid2">' +
        '<label>Decision<select name="status"><option>Approved</option><option>Rejected</option></select></label>' +
        '<label>Assign guide<select name="assigned_guide_id">' + gopts + "</select></label></div>" +
        '<label>Remarks (required when rejecting)<textarea name="remarks" rows="3"></textarea></label>' +
        '<button class="btn" type="submit">Save decision</button></form></div>');
    }
    if (role === "admin" && p.status === "Approved") {
      out.push('<div class="card"><h2>Re-allocate guide</h2><form id="assign-form" class="inline" novalidate><select name="assigned_guide_id">' +
        guides.map(function (g) { return '<option value="' + esc(g.id) + '">' + esc(g.name) + " (" + esc(g.load) + "/" + esc(g.max_groups) + ")</option>"; }).join("") +
        '</select><button class="btn" type="submit">Assign</button></form></div>');
    }

    /* FR-5 progress */
    if (p.status === "Approved") {
      var done = progress.filter(function (m) { return m.status === "Approved"; }).length;
      out.push('<div class="card"><h2>Milestone progress (' + done + "/" + progress.length + ")</h2>" +
        '<progress class="bar" max="' + esc(progress.length || 1) + '" value="' + esc(done) + '"></progress>' +
        UI.table(["Milestone", "Due", "Status", "Marks"], progress.map(function (m) {
          return [esc(m.name), esc(m.due_date), badge(m.status) + (m.is_late ? ' <span class="pill pill-warn">Late</span>' : ""), m.marks === null ? "-" : esc(m.marks) + " / " + esc(m.max_marks)];
        }), "No milestones have been defined yet.") + "</div>");

      if (isMember) {
        var mopts = milestones.map(function (m) { return '<option value="' + esc(m.id) + '">' + esc(m.name) + " (due " + esc(m.due_date) + ")</option>"; }).join("");
        out.push('<div class="card"><h2>Upload progress report</h2><form id="report-form" novalidate><div class="grid2">' +
          '<label>Phase / milestone<select name="milestone_id">' + mopts + "</select></label>" +
          '<label>Report / code file (pdf, doc, docx, ppt, pptx, zip, txt)<input name="file" type="file" required></label>' +
          '<label>Source-code link (optional)<input name="source_link" placeholder="https://github.com/..."></label>' +
          '<label>Notes<input name="notes"></label></div><button class="btn" type="submit">Upload</button></form></div>');
      }

      out.push('<div class="card"><h2>Submitted reports</h2>' + UI.table(["Milestone", "File", "By", "Submitted", "Status", "Marks", "Guide remarks", ""],
        reports.map(function (r) {
          var action = "";
          if (isAssignedGuide && r.status === "Submitted") {
            action = '<form class="review-report inline" data-id="' + esc(r.id) + '" data-max="' + esc(r.max_marks) + '">' +
              '<select name="status"><option>Approved</option><option>Needs Revision</option></select>' +
              '<input name="marks" type="number" step="0.5" min="0" max="' + esc(r.max_marks) + '" placeholder="/' + esc(r.max_marks) + '" aria-label="Marks">' +
              '<input name="remarks" placeholder="Remarks" aria-label="Remarks"><button class="btn small" type="submit">Save</button></form>';
          }
          return [esc(r.milestone), '<a href="/api/reports/' + esc(r.id) + '/file">' + esc(r.file_name) + "</a>" + (r.source_link ? ' <a href="' + esc(r.source_link) + '" target="_blank" rel="noopener noreferrer">code</a>' : ""),
            esc(r.submitted_by), UI.fmtDate(r.submitted_at), badge(r.status) + (r.is_late ? ' <span class="pill pill-warn">Late</span>' : ""),
            r.marks === null ? "-" : esc(r.marks), esc(r.guide_remarks || ""), action];
        }), "No reports submitted yet.") + "</div>");

      /* FR-6 final report */
      out.push('<div class="card"><h2>Final report</h2>');
      if (final) {
        out.push('<p>Submitted ' + UI.fmtDate(final.submitted_at) + ' &mdash; <a href="/api/proposals/' + p.id + '/final/thesis">' + esc(final.thesis_name) + '</a>, <a href="/api/proposals/' + p.id + '/final/plagiarism">' +
          esc(final.plagiarism_name) + "</a>" + (final.plagiarism_percent !== null ? " (plagiarism " + esc(final.plagiarism_percent) + "%)" : "") + "</p>");
      } else if (isMember) {
        out.push('<form id="final-form" novalidate><div class="grid2"><label>Final thesis (PDF)<input name="thesis" type="file" accept=".pdf" required></label>' +
          '<label>Plagiarism report (PDF)<input name="plagiarism" type="file" accept=".pdf" required></label>' +
          '<label>Plagiarism % (optional)<input name="plagiarism_percent" type="number" min="0" max="100" step="0.1"></label></div>' +
          '<button class="btn" type="submit">Submit final report</button></form>');
      } else { out.push('<p class="muted">Not submitted yet.</p>'); }
      out.push("</div>");

      /* evaluation form */
      if (final && est && (isAssignedGuide || role === "examiner")) {
        var blockers = [];
        if (est.already_evaluated) { blockers.push("You have already submitted your evaluation."); }
        if (est.pending_milestones.length) { blockers.push("Pending milestone approvals: " + est.pending_milestones.join(", ")); }
        if (!est.rubrics_ready) { blockers.push("Evaluation rubrics are not configured yet (total weightage must be 100%)."); }
        out.push('<div class="card"><h2>' + (role === "guide" ? "Internal" : "External") + " evaluation</h2>");
        if (blockers.length) {
          out.push('<ul class="blockers">' + blockers.map(function (b) { return "<li>" + esc(b) + "</li>"; }).join("") + "</ul>");
        } else {
          out.push('<form id="eval-form" novalidate>' + rubrics.map(function (r) {
            return '<label>' + esc(r.name) + " (max " + esc(r.max_marks) + ", weight " + esc(r.weightage) + '%)<input type="number" step="0.5" min="0" max="' + esc(r.max_marks) + '" data-rubric="' + esc(r.id) + '" required></label>';
          }).join("") + '<label>Remarks<textarea name="remarks" rows="3"></textarea></label><button class="btn" type="submit">Submit evaluation</button></form>');
        }
        out.push("</div>");
      }
      if (evals.length) {
        out.push('<div class="card"><h2>Evaluations</h2>' + UI.table(["Evaluator", "Type", "Score %", "Rubric marks", "Remarks"], evals.map(function (e) {
          return [esc(e.evaluator), esc(e.type), esc(e.percent), e.scores.map(function (s) { return esc(s.name) + ": " + esc(s.marks) + "/" + esc(s.max_marks); }).join("<br>"), esc(e.remarks || "")];
        })) + "</div>");
      }
      if (grade) {
        out.push('<div class="card grade"><h2>Final grade</h2><div class="stats"><div class="stat"><div class="stat-value">' + esc(grade.grade) + '</div><div class="stat-label">Grade</div></div>' +
          '<div class="stat"><div class="stat-value">' + esc(grade.final_percent) + '%</div><div class="stat-label">Final (60% internal + 40% external)</div></div>' +
          '<div class="stat"><div class="stat-value">' + esc(grade.internal_percent) + '%</div><div class="stat-label">Internal</div></div>' +
          '<div class="stat"><div class="stat-value">' + esc(grade.external_percent) + '%</div><div class="stat-label">External</div></div></div></div>');
      }
    }

    out.push('<div class="card"><h2>Activity</h2>' + UI.table(["When", "Who", "Event", "Detail"], log.map(function (l) {
      return [UI.fmtDate(l.created_at), esc(l.actor || ""), esc(l.event), esc(l.detail)];
    }), "No activity yet.") + "</div>");
    html(out.join(""));
    bindProposalForms(p);
  }

  function bindProposalForms(p) {
    var reload = function () { route(); };
    var f = document.getElementById("review-form");
    if (f) {
      UI.handleForm(f, function (form) {
        var d = UI.formData(form);
        if (d.status === "Rejected") { delete d.assigned_guide_id; }
        return Api.post("/api/proposals/" + p.id + "/review", d).then(function (r) { toast(r.message, "success"); reload(); });
      });
    }
    f = document.getElementById("assign-form");
    if (f) { UI.handleForm(f, function (form) { return Api.post("/api/proposals/" + p.id + "/assign", UI.formData(form)).then(function (r) { toast(r.message, "success"); reload(); }); }); }
    f = document.getElementById("report-form");
    if (f) { UI.handleForm(f, function (form) { return Api.post("/api/proposals/" + p.id + "/reports", new FormData(form)).then(function (r) { toast(r.message, "success"); reload(); }); }); }
    f = document.getElementById("final-form");
    if (f) { UI.handleForm(f, function (form) { return Api.post("/api/proposals/" + p.id + "/final", new FormData(form)).then(function (r) { toast(r.message, "success"); reload(); }); }); }
    f = document.getElementById("eval-form");
    if (f) {
      UI.handleForm(f, function (form) {
        var scores = Array.prototype.map.call(form.querySelectorAll("[data-rubric]"), function (i) {
          return { rubric_id: Number(i.getAttribute("data-rubric")), marks: i.value };
        });
        return Api.post("/api/proposals/" + p.id + "/evaluate", { scores: scores, remarks: form.elements.remarks.value }).then(function (r) { toast(r.message, "success"); reload(); });
      });
    }
    document.querySelectorAll(".review-report").forEach(function (form) {
      UI.handleForm(form, function (fm) {
        var d = UI.formData(fm);
        if (d.status === "Needs Revision") { delete d.marks; }
        var reportId = fm.getAttribute("data-id");
        return Api.post("/api/reports/" + reportId + "/review", d).then(function () { toast("Report evaluated.", "success"); reload(); });
      });
    });
  }

  /* ------------------------------------------------------------------ milestones */
  function viewMilestones() {
    var isAdmin = state.user.role === "admin";
    Api.get("/api/milestones").then(function (d) {
      var rows = d.milestones.map(function (m) {
        var base = [esc(m.phase_order), esc(m.name), esc(m.description), esc(m.due_date) + (m.overdue ? ' <span class="pill pill-warn">Past</span>' : ""), esc(m.max_marks), m.allow_late ? "Yes" : "No"];
        if (isAdmin) { base.push('<button class="btn small ghost" data-edit="' + esc(m.id) + '">Edit</button> <button class="btn small danger" data-del="' + esc(m.id) + '">Delete</button>'); }
        return base;
      });
      var heads = ["#", "Milestone", "Description", "Due date", "Max marks", "Late allowed"].concat(isAdmin ? [""] : []);
      var form = isAdmin ? '<div class="card"><h2 id="mform-title">Add milestone</h2><form id="ms-form" novalidate><div class="grid3">' +
        '<label>Name<input name="name" required></label><label>Phase order<input name="phase_order" type="number" min="1" value="1" required></label>' +
        '<label>Due date<input name="due_date" type="date" required></label><label>Max marks<input name="max_marks" type="number" min="0.5" step="0.5" value="10" required></label>' +
        '<label>Description<input name="description"></label><label class="check"><input name="allow_late" type="checkbox" value="true"> Allow late submissions (flagged)</label></div>' +
        '<input type="hidden" name="id"><button class="btn" type="submit">Save milestone</button> <button class="btn ghost" type="button" id="ms-reset">Clear</button></form></div>' : "";
      html("<h1>Milestones</h1>" + '<div class="card">' + UI.table(heads, rows, "No milestones defined yet.") + "</div>" + form);
      if (!isAdmin) { return; }
      var f = document.getElementById("ms-form");
      var byId = {}; d.milestones.forEach(function (m) { byId[m.id] = m; });
      UI.handleForm(f, function (form) {
        var data = UI.formData(form), id = data.id; delete data.id;
        data.allow_late = form.elements.allow_late.checked;
        var req = id ? Api.put("/api/milestones/" + id, data) : Api.post("/api/milestones", data);
        return req.then(function () { toast("Milestone saved.", "success"); route(); });
      });
      document.getElementById("ms-reset").addEventListener("click", function () { f.reset(); f.elements.id.value = ""; document.getElementById("mform-title").textContent = "Add milestone"; });
      app.querySelectorAll("[data-edit]").forEach(function (b) {
        b.addEventListener("click", function () {
          var m = byId[b.getAttribute("data-edit")];
          ["name", "phase_order", "due_date", "max_marks", "description", "id"].forEach(function (k) { f.elements[k].value = m[k]; });
          f.elements.allow_late.checked = !!m.allow_late;
          document.getElementById("mform-title").textContent = "Edit milestone";
          f.scrollIntoView();
        });
      });
      app.querySelectorAll("[data-del]").forEach(function (b) {
        b.addEventListener("click", function () {
          if (!window.confirm("Delete this milestone?")) { return; }
          Api.del("/api/milestones/" + b.getAttribute("data-del")).then(function () { toast("Milestone deleted.", "success"); route(); }).catch(function (e) { toast(e.message, "error"); });
        });
      });
    }).catch(fail);
  }

  /* ------------------------------------------------------------------ rubrics (admin) */
  function viewRubrics() {
    Api.get("/api/rubrics").then(function (d) {
      var rows = d.rubrics.map(function (r) {
        return [esc(r.name), esc(r.max_marks), esc(r.weightage) + "%", '<button class="btn small danger" data-del="' + esc(r.id) + '">Delete</button>'];
      });
      var ok = Math.abs(d.total_weightage - 100) < 0.01;
      html("<h1>Evaluation rubrics</h1>" + '<div class="card">' + UI.table(["Criterion", "Max marks", "Weightage", ""], rows, "No rubrics yet.") +
        '<p class="' + (ok ? "ok" : "warn") + '">Total weightage: ' + esc(d.total_weightage) + "% " + (ok ? "(ready)" : "(must be exactly 100% before evaluations can start)") + "</p></div>" +
        '<div class="card"><h2>Add criterion</h2><form id="rub-form" novalidate><div class="grid3"><label>Name<input name="name" required></label>' +
        '<label>Max marks<input name="max_marks" type="number" min="0.5" step="0.5" required></label><label>Weightage (%)<input name="weightage" type="number" min="0.5" step="0.5" required></label></div>' +
        '<button class="btn" type="submit">Add</button></form></div>');
      UI.handleForm(document.getElementById("rub-form"), function (form) {
        return Api.post("/api/rubrics", UI.formData(form)).then(function () { toast("Rubric added.", "success"); route(); });
      });
      app.querySelectorAll("[data-del]").forEach(function (b) {
        b.addEventListener("click", function () {
          Api.del("/api/rubrics/" + b.getAttribute("data-del")).then(function () { toast("Rubric deleted.", "success"); route(); }).catch(function (e) { toast(e.message, "error"); });
        });
      });
    }).catch(fail);
  }

  /* ------------------------------------------------------------------ users (admin) */
  function viewUsers() {
    Api.get("/api/users").then(function (d) {
      var rows = d.users.map(function (u) {
        var actions = u.id === state.user.id ? "" :
          '<button class="btn small ghost" data-toggle="' + esc(u.id) + '" data-active="' + esc(u.is_active) + '">' + (u.is_active ? "Deactivate" : "Activate") + "</button>";
        if (u.role === "guide") {
          actions += ' <input class="quota" type="number" min="1" max="20" value="' + esc(u.max_groups) + '" data-quota="' + esc(u.id) + '" aria-label="Quota for ' + esc(u.name) + '">';
        }
        return [esc(u.name), esc(u.email), esc(u.identifier), esc(u.role), esc(u.department), u.is_active ? "Active" : "Inactive", actions];
      });
      html("<h1>Users</h1><div class=\"card\">" + UI.table(["Name", "Email", "ID", "Role", "Department", "Status", "Actions (guide quota = max groups)"], rows) + "</div>");
      app.querySelectorAll("[data-toggle]").forEach(function (b) {
        b.addEventListener("click", function () {
          Api.patch("/api/users/" + b.getAttribute("data-toggle"), { is_active: b.getAttribute("data-active") !== "1" })
            .then(function () { route(); }).catch(function (e) { toast(e.message, "error"); });
        });
      });
      app.querySelectorAll("[data-quota]").forEach(function (i) {
        i.addEventListener("change", function () {
          Api.patch("/api/users/" + i.getAttribute("data-quota"), { max_groups: i.value })
            .then(function () { toast("Quota updated.", "success"); }).catch(function (e) { toast(e.message, "error"); });
        });
      });
    }).catch(fail);
  }

  /* ------------------------------------------------------------------ notifications / profile */
  function viewNotifications() {
    Api.get("/api/notifications").then(function (d) {
      var items = d.notifications.map(function (n) {
        return '<li class="' + (n.is_read ? "" : "unread") + '"><span>' + (n.link ? '<a href="' + esc(n.link) + '" data-read="' + esc(n.id) + '">' + esc(n.message) + "</a>" : esc(n.message)) +
          '</span><small>' + UI.fmtDate(n.created_at) + "</small></li>";
      }).join("");
      html('<div class="row-between"><h1>Notifications</h1><button class="btn ghost" id="read-all" type="button">Mark all read</button></div>' +
        (items ? '<ul class="notes card">' + items + "</ul>" : '<p class="muted">No notifications.</p>'));
      document.getElementById("read-all").addEventListener("click", function () {
        Api.post("/api/notifications/read-all").then(function () { route(); });
      });
      app.querySelectorAll("[data-read]").forEach(function (a) {
        a.addEventListener("click", function () { Api.post("/api/notifications/" + a.getAttribute("data-read") + "/read"); });
      });
    }).catch(fail);
  }

  function viewProfile() {
    var u = state.user;
    html("<h1>My profile</h1>" + '<div class="card"><form id="prof-form" novalidate><div class="grid2">' +
      '<label>Name<input name="name" value="' + esc(u.name) + '" required></label><label>Email<input value="' + esc(u.email) + '" disabled></label>' +
      '<label>Roll No / Employee ID<input value="' + esc(u.identifier) + '" disabled></label><label>Role<input value="' + esc(u.role) + '" disabled></label>' +
      '<label>Department<input name="department" value="' + esc(u.department) + '" required></label><label>Contact<input name="contact" value="' + esc(u.contact) + '" required></label></div>' +
      '<button class="btn" type="submit">Update profile</button></form></div>' +
      '<div class="card"><h2>Change password</h2><form id="pw-form" novalidate><div class="grid2"><label>Current password<input name="current_password" type="password" autocomplete="current-password" required></label>' +
      '<label>New password<input name="new_password" type="password" autocomplete="new-password" required></label></div><button class="btn" type="submit">Change password</button></form></div>');
    UI.handleForm(document.getElementById("prof-form"), function (form) {
      return Api.put("/api/profile", UI.formData(form)).then(function (d) { state.user = d.user; renderChrome(); toast("Profile updated.", "success"); });
    });
    UI.handleForm(document.getElementById("pw-form"), function (form) {
      return Api.post("/api/profile/password", UI.formData(form)).then(function (d) { form.reset(); toast(d.message, "success"); });
    });
  }

  /* ------------------------------------------------------------------ router */
  function route() {
    var hash = location.hash || "#/dashboard";
    var path = hash.replace(/^#/, "");
    if (!state.user) {
      if (path === "/register") { viewRegister(); } else { viewLogin(); }
      return;
    }
    if (path === "/login" || path === "/register" || path === "/") { go("#/dashboard"); return; }
    var m;
    markActive();
    refreshBadge();
    document.getElementById("nav").classList.remove("open");
    if (path === "/dashboard") { viewDashboard(); }
    else if (path === "/proposals") { viewProposals(); }
    else if (path === "/proposals/new") { viewNewProposal(); }
    else if ((m = path.match(/^\/proposals\/(\d+)$/))) { viewProposal(m[1]); }
    else if (path === "/milestones") { viewMilestones(); }
    else if (path === "/rubrics" && state.user.role === "admin") { viewRubrics(); }
    else if (path === "/users" && state.user.role === "admin") { viewUsers(); }
    else if (path === "/notifications") { viewNotifications(); }
    else if (path === "/profile") { viewProfile(); }
    else { html('<div class="card"><h2>Page not found</h2><p><a href="#/dashboard">Go to dashboard</a></p></div>'); }
  }

  /* ------------------------------------------------------------------ boot */
  document.getElementById("logout-btn").addEventListener("click", function () {
    Api.post("/api/auth/logout").then(function () { state.user = null; renderChrome(); go("#/login"); });
  });
  document.getElementById("burger").addEventListener("click", function () {
    var nav = document.getElementById("nav");
    var open = nav.classList.toggle("open");
    this.setAttribute("aria-expanded", open ? "true" : "false");
  });
  window.addEventListener("hashchange", route);

  Api.init().then(function () { return Api.get("/api/auth/me"); }).then(function (d) {
    state.user = d.user;
    renderChrome();
    route();
  }).catch(function (e) { html('<div class="card error-card"><h2>Cannot start</h2><p>' + esc(e.message) + "</p></div>"); });
})();
