/* Small DOM helpers. All dynamic text goes through esc()/textContent so user data can never inject markup. */
(function () {
  "use strict";

  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  var toastTimer = null;
  function toast(message, kind) {
    var el = document.getElementById("toast");
    el.textContent = message;
    el.className = "toast " + (kind || "info");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.hidden = true; }, 4500);
  }

  function badge(status) {
    var cls = String(status || "").toLowerCase().replace(/[^a-z]+/g, "-");
    return '<span class="pill pill-' + esc(cls) + '">' + esc(status) + "</span>";
  }

  function fieldError(form, fields) {
    form.querySelectorAll(".field-error").forEach(function (n) { n.remove(); });
    form.querySelectorAll(".invalid").forEach(function (n) { n.classList.remove("invalid"); });
    Object.keys(fields || {}).forEach(function (name) {
      var input = form.querySelector('[name="' + name + '"]');
      if (!input) { return; }
      input.classList.add("invalid");
      var span = document.createElement("span");
      span.className = "field-error";
      span.textContent = fields[name];
      input.insertAdjacentElement("afterend", span);
    });
  }

  function formData(form) {
    var out = {};
    new FormData(form).forEach(function (value, key) {
      if (!(value instanceof File)) { out[key] = value; }
    });
    return out;
  }

  /* Wire a form: onSubmit(form) returns a promise; shows field errors / toast and disables the button meanwhile. */
  function handleForm(form, onSubmit) {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var btn = form.querySelector('button[type="submit"]');
      if (btn) { btn.disabled = true; }
      fieldError(form, {});
      Promise.resolve(onSubmit(form)).catch(function (err) {
        if (err && err.fields) { fieldError(form, err.fields); }
        toast(err && err.message ? err.message : "Something went wrong.", "error");
      }).then(function () { if (btn) { btn.disabled = false; } });
    });
  }

  function fmtDate(s) { return s ? esc(String(s).slice(0, 16)) : ""; }

  function table(headers, rows, empty) {
    if (!rows.length) { return '<p class="muted">' + esc(empty || "Nothing to show.") + "</p>"; }
    var head = headers.map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("");
    return '<div class="table-wrap"><table><thead><tr>' + head + "</tr></thead><tbody>" +
      rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>"; }).join("") +
      "</tbody></table></div>";
  }

  window.UI = { esc: esc, toast: toast, badge: badge, fieldError: fieldError, formData: formData,
                handleForm: handleForm, fmtDate: fmtDate, table: table };
})();
