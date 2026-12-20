// Reuse the native explorer with scoped styles. Keep the linked image if loading fails.
async function mountPreview() {
  const host = document.getElementById("map-preview");
  const response = await fetch("/explorer/");
  if (!response.ok) throw Error("Explorer unavailable");
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  const root = host.attachShadow({ mode: "open" });
  const styles = document.createElement("link");
  styles.rel = "stylesheet";
  styles.href = "/explorer/style.css";
  const ready = new Promise((resolve, reject) => {
    styles.onload = resolve;
    styles.onerror = reject;
  });
  root.append(styles, document.getElementById("preview-controls").content.cloneNode(true));
  root.prepend(page.querySelector(".masthead"), page.querySelector("#release-diff"), page.querySelector("main"));
  host.addEventListener("map-ready", () => {
    host.hidden = false;
    document.getElementById("map-fallback").hidden = true;
  }, { once: true });
  await ready;
  await import("/explorer/app.js");
}

mountPreview().catch(() => console.warn("Using the linked explorer preview."));
