const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const javascript = fs.readFileSync("storefront/fosters-wa-reference.js", "utf8");
const base = "https://store.test/products/short?fbclid=fixture_click_123&fst_ad=123456";
const short = "https://wa.me/15555550123?text=Hola%2C+quiero+consultar";
const ref = "FST-AAAAAAAAAAAA4AAAAAAAAAAAAAAAAAAA";

function fixture(allowed = true, url = base, shortConsults = false) {
  const storage = new Map(), hooks = new Map(), timers = new Map();
  const sent = [], visits = [], popups = [];
  let next = 0;
  const crypto = {randomUUID: () => "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa"};
  const ctx = {
    document:{currentScript:{dataset:{collector:"https://collector.test/capture", waNumber:"15555550123", shortConsults:shortConsults ? "1" : ""}},
      addEventListener:(name, fn) => hooks.set(name, fn)},
    window:{crypto, Shopify:{customerPrivacy:{marketingAllowed:() => allowed}},
      fetch:(target, init) => new Promise((resolve, reject) => sent.push({target, init, resolve, reject})),
      open:(url, target) => {
        const popup = {url, target, opener:{}, location:{replace:href => visits.push(href)}};
        popups.push(popup); return popup;
      }},
    location:{href:url, assign:href => visits.push(href)}, URL, URLSearchParams, Date, AbortController,
    sessionStorage:{setItem:(k,v)=>storage.set(k,v),getItem:k=>storage.get(k),removeItem:k=>storage.delete(k)},
    setTimeout:cb => {timers.set(++next, cb); return next;},
    clearTimeout:id => timers.delete(id),
  };
  vm.runInNewContext(javascript, ctx);
  return {storage, hooks, sent, visits, popups,
    consent: value=>{allowed=value; hooks.get("visitorConsentCollected")();},
    changePage: value=>{ctx.location.href=value;},
    click(href=short, target="", overrides={}, oldAnchor=null) {
      const a=oldAnchor ?? {href, target, hasAttribute: name=>name==="data-fosters-wa-ref", closest:()=>null};
      const event = {target:{closest:()=>a}, button:0,
        preventDefault(){this.defaultPrevented=true;},
        stopImmediatePropagation(){this.stopped=true;}, ...overrides};
      hooks.get("click")(event);
      return {event, a};
    },
    expire() {for (const cb of [...timers.values()]) cb();},
  };
}
const flush = () => new Promise(resolve=>setImmediate(resolve));
(async () => {
  const page=fixture(false);
  assert.equal(page.click().event.defaultPrevented, undefined);
  assert.equal(page.sent.length, 0);
  page.consent(true);
  page.changePage("https://store.test/collections/all");
  const click=page.click();
  assert.ok(click.event.defaultPrevented);
  assert.equal(click.event.stopped,undefined,"preserve theme and analytics listeners");
  await flush();
  assert.equal(page.visits.length,0,"must wait for persistence");
  page.click(short,"",{},click.a);
  await flush();
  assert.equal(page.sent.length,1,"single capture during double tap");
  assert.equal(page.sent[0].init.body.get("fbclid"), "fixture_click_123");
  assert.equal(page.sent[0].init.body.get("landing_path"), "/products/short");
  assert.equal(page.sent[0].init.redirect,"error");
  assert.equal(page.sent[0].init.credentials,"omit");
  page.sent[0].resolve({status:204});
  await flush();
  assert.equal(new URL(page.visits[0]).searchParams.get("text"),"Hola, quiero consultar\nRef: "+ref);
  assert.ok(!page.visits[0].includes("fixture_click_123"));
  assert.equal(click.a.href, short);
  for (const [number, msg] of [
    ["15555550123","Hola Foster, quiero comprar este pedido.\nTotal: Bs 500"],
    ["15555550123","Tengo una consulta sobre envíos o cambios."],
    ["15555550123","Hola Fosters, quiero dejar mi reseña del Short."],
    ["15555550124","Hola Foster, quiero consultar por un short."],
  ]) assert.equal(page.click("https://wa.me/"+number+"?text="+encodeURIComponent(msg)).event.defaultPrevented, undefined);
  for (const modifier of ["metaKey","ctrlKey","shiftKey","altKey"]) assert.equal(page.click(short,"",{[modifier]:true}).event.defaultPrevented, undefined);
  const noClick=fixture(true, "https://store.test/products/short");
  assert.equal(noClick.click().event.defaultPrevented, undefined);
  for(const mode of ["rejected","timeout","revoked","badStatus","not204"]) {
    const fail=fixture();
    fail.click();
    await flush();
    const req=fail.sent[0];
    if(mode==="rejected") req.reject(new Error("offline"));
    if(mode==="timeout") {fail.expire(); assert.ok(req.init.signal.aborted); req.resolve({status:204});}
    if(mode==="revoked") {fail.consent(false); req.resolve({status:204}); assert.equal(fail.storage.size,0);}
    if(mode==="badStatus") req.resolve({status:503});
    if(mode==="not204") req.resolve({status:200});
    await flush();
    assert.deepEqual(fail.visits,[short],mode);
  }
  // Published template uses unmarked anchors, all with target=_blank.
  const plain=(section, href=short)=>({href, target:"_blank", hasAttribute:()=>false,
    closest:selector=>selector.split(",").includes(section) ? {} : null});
  const live=fixture(true,base,true);
  for (const section of ["#fst-wa","#fst-pq","#fst-tl","#fst-footer","#fst-mm"]) {
    assert.ok(live.click(short,"_blank",{},plain(section)).event.defaultPrevented);
  }
  assert.equal(live.click(short,"_blank",{},plain("#fst-rv")).event.defaultPrevented,undefined);
  assert.equal(live.click(short,"_blank",{},plain("#fst-footer","https://wa.me/15555550123")).event.defaultPrevented,undefined);
  assert.equal(page.click(short,"_blank",{},plain("#fst-wa")).event.defaultPrevented,undefined);
  await flush();
  assert.equal(live.sent.length,5);
  for (const req of live.sent) req.resolve({status:204});
  await flush();
  const blank=fixture();
  blank.click(short,"_blank");
  assert.equal(blank.popups.length,1,"reserve inside original user gesture");
  assert.equal(blank.popups[0].opener,null);
  await flush();
  blank.sent[0].resolve({status:204});
  await flush();
  assert.ok(blank.visits[0].includes(ref));
  console.log("PASS: committed ACK, double tap, opt-out, checkout isolation, wrong destination, no click, modifiers, HTTP/offline/timeout fallback, synchronous new-tab reservation.");
})().catch(err=>{console.error(err);process.exitCode=1;});
