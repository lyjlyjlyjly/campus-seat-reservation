/* Show the RBAC link only after the shared session confirms admin membership. */
(function () {
  "use strict";

  var links = [
    document.getElementById("role-management-link"),
    document.getElementById("audit-link")
  ].filter(Boolean);
  if (links.length === 0) return;
  var siteShell = window.SiteShell;
  if (!siteShell || typeof siteShell.whenAuthorized !== "function") return;
  siteShell.whenAuthorized()
    .then(function (identity) {
      if (identity && Array.isArray(identity.roles) && identity.roles.indexOf("admin") >= 0) {
        links.forEach(function (link) { link.hidden = false; });
      }
    });
})();
