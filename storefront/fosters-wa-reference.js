// Shopify asset. Set data-collector on this script; add data-fosters-wa-ref to tested WhatsApp anchors.
(() => {
  "use strict";
  const script = document.currentScript;
  const collector = script && script.dataset.collector;
  const businessNumber = script?.dataset.waNumber;
  if (!collector || !/^\d{8,15}$/.test(businessNumber || "") ||
      !window.crypto?.randomUUID || !navigator.sendBeacon) return;
  try { if (new URL(collector).protocol !== "https:") return; } catch { return; }
  const sessionKey = "fosters-wa-source-v1";
  const clickIdRE = /^[A-Za-z0-9_-]{8,512}$/;
  const adIdRE = /^\d{5,30}$/;
  const allow = () => {
    try { return window.Shopify?.customerPrivacy?.marketingAllowed() === true; }
    catch { return false; }
  };
  function capture() {
    try {
      if (!allow()) { sessionStorage.removeItem(sessionKey); return; }
      const url = new URL(location.href);
      const raw = url.searchParams.get("fbclid") || "";
      const ad = url.searchParams.get("fst_ad") || "";
      // Do not combine an old campaign ID with a new click or read a stale cookie.
      if (!clickIdRE.test(raw)) return;
      const previous = JSON.parse(sessionStorage.getItem(sessionKey) || "null");
      if (previous?.raw === raw && previous.ad === ad) return;
      sessionStorage.setItem(sessionKey, JSON.stringify({
        raw, ad, time: Date.now(), landingPath: url.pathname.slice(0, 256)
      }));
    } catch { /* The original WhatsApp link is always available. */ }
  }
  function loadPrivacy() {
    if (window.Shopify?.loadFeatures && !window.Shopify.customerPrivacy) {
      window.Shopify.loadFeatures([{name: "consent-tracking-api", version: "0.1"}], (err) => {
        if (!err) capture();
      });
    } else capture();
  }
  document.addEventListener("visitorConsentCollected", capture);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", loadPrivacy, {once: true});
  else loadPrivacy();
  document.addEventListener("click", (event) => {
    try {
      const anchor = event.target.closest?.("a[data-fosters-wa-ref]");
      if (!anchor || !allow() || event.defaultPrevented || event.button !== 0) return;
      const destination = new URL(anchor.href);
      if (destination.protocol !== "https:" || !["wa.me", "api.whatsapp.com"].includes(destination.hostname)) return;
      const original = anchor.getAttribute("href");
      const number = destination.hostname === "wa.me" ? destination.pathname.slice(1) :
        (destination.pathname === "/send" ? destination.searchParams.get("phone") : null);
      if (number !== businessNumber) return;
      const message = destination.searchParams.get("text") || "";
      // An incorrectly marked purchase, pack, support case or review must still be left alone.
      const key = message.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
      if (!/\b(consulta|consultar|agente|dudas|ayuda para elegir mi talle)\b/.test(key) ||
          /\b(pedido|pago|envios?|cambios?|garantia|reclamo|resenas?|seguimiento)\b/.test(key) ||
          /(?:^|\n)\s*(?:total|subtotal)\s*:/.test(key)) return;
      if (!message || /(?:^|[\s:])FST-[A-F0-9]{32}\b/i.test(message)) return;
      const source = JSON.parse(sessionStorage.getItem(sessionKey) || "null");
      const age = Date.now() - source?.time;
      if (!source || !clickIdRE.test(source.raw) || !Number.isFinite(age) || age < 0 || age > 7 * 86400000) return;
      const ref = "FST-" + crypto.randomUUID().replace(/-/g, "").toUpperCase();
      const payload = new URLSearchParams({ref, fbclid: source.raw, clicked_at_ms: String(source.time),
        landing_path: source.landingPath, ad_id: adIdRE.test(source.ad) ? source.ad : ""});
      if (!navigator.sendBeacon(collector, payload)) return;
      destination.searchParams.set("text", message + "\nRef: " + ref);
      anchor.href = destination.href;
      // Let the browser use the augmented link; retain original CTA for subsequent taps.
      setTimeout(() => {
        if (anchor.href === destination.href) anchor.setAttribute("href", original);
      }, 0);
    } catch { /* Do not block checkout, payment, or conversation. */ }
  }, true);
})();
