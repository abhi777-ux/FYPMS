/* Thin fetch wrapper around the FYPMS JSON API. Handles the CSRF token, JSON/multipart bodies and errors. */
(function () {
  "use strict";
  var csrfToken = null;

  function ApiError(status, message, fields) {
    this.name = "ApiError";
    this.status = status;
    this.message = message;
    this.fields = fields || {};
  }
  ApiError.prototype = Object.create(Error.prototype);

  function refreshCsrf() {
    return fetch("/api/auth/csrf", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) { csrfToken = d.csrf; return csrfToken; });
  }

  function request(method, url, body) {
    var opts = { method: method, credentials: "same-origin", headers: {} };
    if (method !== "GET") {
      opts.headers["X-CSRF-Token"] = csrfToken || "";
      if (body instanceof FormData) {
        opts.body = body;                       // browser sets the multipart boundary
      } else if (body !== undefined) {
        opts.headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(body);
      }
    }
    return fetch(url, opts).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        if (!resp.ok || data.ok === false) {
          if (resp.status === 403 && /CSRF/i.test(data.error || "")) {
            return refreshCsrf().then(function () { throw new ApiError(403, data.error, data.fields); });
          }
          throw new ApiError(resp.status, data.error || ("Request failed (" + resp.status + ")"), data.fields);
        }
        if (data.csrf) { csrfToken = data.csrf; }
        return data;
      });
    }, function () {
      throw new ApiError(0, "Cannot reach the server. Check your connection.");
    });
  }

  window.Api = {
    ApiError: ApiError,
    init: refreshCsrf,
    get: function (u) { return request("GET", u); },
    post: function (u, b) { return request("POST", u, b === undefined ? {} : b); },
    put: function (u, b) { return request("PUT", u, b); },
    patch: function (u, b) { return request("PATCH", u, b); },
    del: function (u) { return request("DELETE", u); }
  };
})();
