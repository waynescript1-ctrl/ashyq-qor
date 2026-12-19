/* Installable page (docs/DEVICES.md): registers web/sw.js and offers "Install app".
   Android and desktop Chrome / Edge: the browser's own install prompt, behind one button.
   iPhone and iPad (no such prompt): one line on how to add the page from Safari's Share menu.
   Nothing is shown when the page already runs as an installed app, or after "Not now" on this device.
   The worker is registered only over http(s): a snapshot opened as a file works as before, without it. */
(function () {
  "use strict";

  const OFF = "aq-install-off";
  const bar = document.getElementById("install-bar");
  const text = document.getElementById("install-text");
  const go = document.getElementById("install-go");
  const off = document.getElementById("install-off");
  let deferred = null;
  let mode = "";  // "prompt" | "ios" | ""

  if ("serviceWorker" in navigator && /^https?:$/.test(location.protocol)) {
    addEventListener("load", () => { navigator.serviceWorker.register("sw.js", { scope: "./" }).catch(() => {}); });
  }

  const installed = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const dismissed = () => { try { return localStorage.getItem(OFF) === "1"; } catch (e) { return false; } };
  const ios = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const word = (key) => {
    const all = window.I18N || {};
    const lang = document.documentElement.lang;
    return (all[lang] && all[lang][key]) || (all.en && all.en[key]) || "";
  };

  function paint() {
    if (!bar) return;
    bar.hidden = !mode || installed() || dismissed();
    if (bar.hidden) return;
    text.textContent = word(mode === "ios" ? "install_ios" : "install_prompt");
    go.hidden = mode !== "prompt";
    go.textContent = word("install_go");
    off.textContent = word("install_off");
  }

  addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e; mode = "prompt"; paint(); });
  addEventListener("appinstalled", () => { deferred = null; mode = ""; paint(); });
  go?.addEventListener("click", async () => {
    if (!deferred) return;
    const d = deferred;
    deferred = null; mode = ""; paint();
    try { await d.prompt(); } catch (e) { /* the browser declined to show it: nothing to do */ }
  });
  off?.addEventListener("click", () => {
    try { localStorage.setItem(OFF, "1"); } catch (e) { /* private mode: hidden until reload */ }
    mode = ""; paint();
  });
  if (ios() && !installed()) mode = "ios";
  paint();
  // the page's language switch rewrites <html lang>: follow it
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
})();
