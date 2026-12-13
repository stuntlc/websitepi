const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
const source = page.slice(page.indexOf("let outputRequest = 0;"), page.indexOf("function rotatePhonePhoto"));
const classes = new Set();
const elements = {
  outputPanel: { classList: {
    add: value => classes.add(value),
    remove: value => classes.delete(value),
    contains: value => classes.has(value),
  } },
  outputContent: { innerText: "" },
  "media-container": { style: {} },
};
let resolveFetch;
const context = vm.createContext({
  document: { getElementById: id => elements[id] },
  fetch: () => new Promise(resolve => { resolveFetch = resolve; }),
});
vm.runInContext(source, context);

async function settle() {
  await new Promise(resolve => setImmediate(resolve));
}

(async () => {
  context.runAction("meteo.cgi");
  assert(classes.has("active"), "panel opens before the response");
  assert.equal(elements.outputContent.innerText, "Loading weather...");
  resolveFetch({ ok: true, text: async () => "Sunny & warm\n" });
  await settle();
  assert.equal(elements.outputContent.innerText, "Sunny & warm");

  context.runAction("meteo.cgi");
  resolveFetch({ ok: false, status: 502, text: async () => "Weather unavailable: timeout" });
  await settle();
  assert.match(elements.outputContent.innerText, /Weather unavailable: timeout/);

  context.runAction("meteo.cgi");
  context.closeOutputPanel();
  resolveFetch({ ok: true, text: async () => "stale forecast" });
  await settle();
  assert(!classes.has("active"));
  assert.notEqual(elements.outputContent.innerText, "stale forecast");

  context.runAction("netcheck.sh");
  resolveFetch({ ok: true, text: async () => "<pre>NETWORK STATUS</pre>" });
  await settle();
  assert.equal(elements.outputContent.innerText, "NETWORK STATUS");
  console.log("Weather panel tests passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
