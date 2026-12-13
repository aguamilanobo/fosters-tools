const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const javascript = fs.readFileSync("storefront/fosters-wa-reference.js", "utf8");
const storage = new Map();
const hooks = new Map();
const pending = [];
const sent = [];
const original = "https://wa.me/15555550123?text=Hola%2C+quiero+consultar";
const base = "https://store.test/products/short?fbclid=fixture_click_123&fst_ad=123456";
let consent = false;
let beaconOk = true;
const doc = {currentScript: {dataset: {collector: "https://collector.test/capture", waNumber: "15555550123"}},
  addEventListener: (name, callback) => hooks.set(name, callback)};
const c = {document: doc, navigator:{sendBeacon: (url, body) => {if (beaconOk) sent.push([url, body]); return beaconOk;}},
  window: {Shopify: {customerPrivacy: {marketingAllowed: () => consent}}},
  crypto: {randomUUID: () => "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa"},
  location: {href:base}, URL, URLSearchParams, Date,
  sessionStorage:{setItem:(k,v)=>storage.set(k,v),getItem:k=>storage.get(k),removeItem:k=>storage.delete(k)},
  setTimeout:(cb) => pending.push(cb)};
c.window.crypto = c.crypto;
vm.runInNewContext(javascript, c);
const a = {href: original, getAttribute: () => original, setAttribute: (_, v) => {a.href = v;}};
const event = {target:{closest:() => a}, button:0};
hooks.get("click")(event);
assert.equal(a.href, original);
assert.equal(sent.length, 0);
consent = true;
hooks.get("visitorConsentCollected")();
c.location.href = "https://store.test/collections/all";
hooks.get("click")(event);
assert.equal(sent.length, 1);
assert.equal(new URL(a.href).searchParams.get("text"), "Hola, quiero consultar\nRef: FST-AAAAAAAAAAAA4AAAAAAAAAAAAAAAAAAA");
assert.equal(sent[0][1].get("fbclid"),"fixture_click_123");
assert.equal(sent[0][1].get("landing_path"),"/products/short");
assert.ok(!a.href.includes("fixture_click_123"));
pending.shift()();
assert.equal(a.href, original);
for (const [number, text] of [
  ["15555550123", "Hola Foster, quiero comprar este pedido.\nTotal: Bs 500"],
  ["15555550123", "Tengo una consulta sobre envíos o cambios."],
  ["15555550123", "Hola Fosters, quiero dejar mi reseña del Short."],
  ["15555550124", "Hola Foster, quiero consultar por un short."],
]) {
  a.href = "https://wa.me/" + number + "?text=" + encodeURIComponent(text);
  const before = a.href;
  hooks.get("click")(event);
  assert.equal(a.href, before);
  assert.equal(sent.length, 1);
}
for (const text of ["Hola Fosters, quiero consultar por el Short.",
  "Hola Fosters, quiero ayuda para elegir mi talle de short.", "Hola Foster, quiero consultar por un agente"]) {
  a.href = "https://wa.me/15555550123?text=" + encodeURIComponent(text);
  hooks.get("click")(event);
  assert.ok(new URL(a.href).searchParams.get("text").startsWith(text + "\nRef: "));
  pending.shift()();
}
assert.equal(sent.length, 4);
beaconOk = false;
hooks.get("click")(event);
assert.equal(a.href, original);
consent = false;
hooks.get("visitorConsentCollected")();
assert.equal(storage.size, 0);
console.log("WhatsApp link preserves the original CTA; consent, reference, and failure path passed.");
