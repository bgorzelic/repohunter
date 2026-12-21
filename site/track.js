// RepoHunter launch counts. No cookies, no visitor ID, no repository names.
// Each event is: a name, the page, an optional creator code from the link (?via=name), and one
// fixed detail word. Browsers that send Do Not Track or Global Privacy Control send nothing.
(function () {
  var ENDPOINT = "https://img.repohunter.dev/e";
  var off = navigator.doNotTrack === "1" || navigator.globalPrivacyControl === true;
  var via = "";
  try {
    var q = new URLSearchParams(location.search);
    via = (q.get("via") || q.get("utm_source") || "").toLowerCase().replace(/[^a-z0-9_-]/g, "").slice(0, 32);
    if (via) sessionStorage.setItem("rh_via", via);
    else via = sessionStorage.getItem("rh_via") || "";
  } catch (e) {}
  var page = location.pathname.toLowerCase().replace(/\.html$/, "").replace(/\/index$/, "/") || "/";
  // Report pages are never counted: the address holds a repository name, and that page's own
  // policy lets it talk to GitHub and the package indexes only.
  if (/^\/r(\/|$)/.test(page)) off = true;
  function send(event, detail) {
    if (off) return;
    try {
      var body = JSON.stringify({ e: event, p: page, v: via, d: detail || "" });
      if (navigator.sendBeacon) navigator.sendBeacon(ENDPOINT, body);
      else fetch(ENDPOINT, { method: "POST", body: body, keepalive: true, mode: "no-cors" });
    } catch (e) {}
  }
  window.rhTrack = send;
  send("view");
  // <a data-track="door:free"> counts a click as event "door" with detail "free".
  document.addEventListener("click", function (ev) {
    var el = ev.target && ev.target.closest ? ev.target.closest("[data-track]") : null;
    if (!el) return;
    var parts = el.getAttribute("data-track").split(":");
    send(parts[0], parts[1]);
  }, true);
})();
