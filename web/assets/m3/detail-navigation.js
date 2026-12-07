"use strict";
(() => {
  const destinations = {
    dispatch: { href: "/m3/dispatch", label: "管理派单" },
    assigned: { href: "/m3/assigned", label: "我受理的工单" },
    escalations: { href: "/m3/escalations", label: "超时升级记录" },
    report: { href: "/m3/report", label: "新建报修" },
  };
  const fallback = { href: "/m3/my-orders", label: "我的工单" };

  function returnDestination(search) {
    const source = new URLSearchParams(search).get("from");
    return Object.prototype.hasOwnProperty.call(destinations, source) ? destinations[source] : fallback;
  }

  function mountDetailNavigation(doc, search) {
    const link = doc.getElementById("order-back-link");
    if (!link) return;
    const destination = returnDestination(search);
    link.href = destination.href;
    link.textContent = `← 返回${destination.label}`;
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { returnDestination, mountDetailNavigation };
  else mountDetailNavigation(document, window.location.search);
})();
