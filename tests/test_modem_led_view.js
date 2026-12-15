const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "modem-led.html"), "utf8");
const source = page.split("<script>")[1].split("</script>")[0];
const elements = {};
for (const name of ["status", "test", "power", "downstream", "upstream", "online", "link",
  "voice1", "voice2", "battery", "downstream_blue", "upstream_blue", "link_blue", "led", "mode",
  "slow", "fast"]) {
  elements[name] = {
    value: "", disabled: false, textContent: "",
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(event, callback) { this.callback = callback; },
  };
}
elements.led.value = "all";
elements.mode.value = "on";
let posted;
let fail = false;
const context = vm.createContext({
  document: { getElementById: name => elements[name] },
  URLSearchParams, Date, setInterval: () => 1, clearInterval() {},
  fetch: async (url, options) => {
    if (options.method === "POST") {
      posted = options.body;
      if (fail) return { ok: false, json: async () => ({ ok: false, error: "Modem unavailable" }) };
      return { ok: true, json: async () => ({ ok: true, message: "Physical state not verified." }) };
    }
    return { ok: true, json: async () => ({ ok: true }) };
  },
});
vm.runInContext(source, context);

(async () => {
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(elements.test.disabled, false);
  await elements.test.callback();
  assert.equal(posted.get("led"), "all");
  assert.equal(posted.get("mode"), "on");
  elements.led.value = "downstream_blue";
  elements.led.callback();
  assert.equal(elements.slow.disabled, false);
  elements.mode.value = "slow";
  await elements.test.callback();
  assert.equal(posted.get("led"), "downstream_blue");
  assert.equal(posted.get("mode"), "slow");
  elements.led.value = "all";
  elements.led.callback();
  assert.equal(elements.slow.disabled, true);
  assert.equal(elements.mode.value, "on");
  assert.match(elements.status.textContent, /not verified/);
  fail = true;
  await elements.test.callback();
  assert.equal(elements.status.textContent, "Modem unavailable");
  console.log("Modem LED view tests passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
