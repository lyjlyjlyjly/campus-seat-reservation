/* Show the RBAC link only after the current session confirms admin membership. */
(function () {
  "use strict";

  var link = document.getElementById("role-management-link");
  if (!link) return;
  fetch("/m2/auth/me", { credentials: "same-origin", cache: "no-store" })
    .then(function (response) {
      if (!response.ok) return null;
      return response.json();
    })
    .then(function (identity) {
      if (identity && Array.isArray(identity.roles) && identity.roles.indexOf("admin") >= 0) {
        link.hidden = false;
      }
    })
    .catch(function () {});
})();
