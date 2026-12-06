/* Show the RBAC link only after the current session confirms admin membership. */
(function () {
  "use strict";

  var links = [
    document.getElementById("role-management-link"),
    document.getElementById("audit-link")
  ].filter(Boolean);
  if (links.length === 0) return;
  fetch("/m2/auth/me", { credentials: "same-origin", cache: "no-store" })
    .then(function (response) {
      if (!response.ok) return null;
      return response.json();
    })
    .then(function (identity) {
      if (identity && Array.isArray(identity.roles) && identity.roles.indexOf("admin") >= 0) {
        links.forEach(function (link) { link.hidden = false; });
      }
    })
    .catch(function () {});
})();
