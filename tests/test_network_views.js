const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "network.html"), "utf8");
const script = page.split("<script>")[1].split("</script>")[0];
const source = script.split("function updatePager() {")[1].split('\ndocument.getElementById("transport-note")')[0];
function control(extra = {}) {
  return Object.assign({ listeners: {}, addEventListener(type, handler) { this.listeners[type] = handler; } }, extra);
}
const frames = ["map", "wifi", "reports"].map(view => control({
  dataset: { view }, clientWidth: 100, scrollWidth: 300, scrollLeft: 0, hidden: view !== "map"
}));
const buttons = frames.map(frame => control({
  dataset: { viewButton: frame.dataset.view },
  setAttribute(name, value) { this[name] = value; }
}));
const previous = control();
const next = control();
const count = {};
const tools = { dataset: {}, open: true };
let wifiLoads = 0;
const context = {
  activeView: "map", frames, viewButtons: buttons, previousPage: previous, nextPage: next,
  pageCount: count, pagerPending: false, statusElement: {},
  document: {
    getElementById(id) { return id === "tools-menu" ? tools : control(); },
    querySelector() { return {}; }
  },
  MutationObserver: function () { this.observe = () => {}; },
  window: { addEventListener() {} },
  requestAnimationFrame(callback) { callback(); },
  loadWifiLog() { wifiLoads++; }
};
vm.runInNewContext("function updatePager() {" + source, context);
assert.equal(count.textContent, "1 / 3");
assert.equal(previous.disabled, true);
next.listeners.click();
assert.equal(count.textContent, "2 / 3");
next.listeners.click();
assert.equal(next.disabled, true);
frames[0].scrollWidth = 100;
context.updatePager();
assert.equal(count.textContent, "1 / 1");
assert.equal(frames[0].scrollLeft, 0);
context.selectView("wifi");
assert.equal(wifiLoads, 1);
assert.equal(tools.dataset.active, "true");
assert.equal(frames[0].hidden, true);
assert.equal(frames[1].hidden, false);
assert.equal(buttons[1]["aria-pressed"], "true");
context.selectView("reports");
assert.equal(tools.dataset.active, "true");
assert.equal(tools.open, false);
assert.equal(count.textContent, "1 / 3");
const reconSource = script.split("async function runRecon(button, requests) {")[1].split("\ndrawConnectionMap(")[0];
const reconControls = {
  arpwalk: control(), webwalk: control(), "network-check-output": {
    replaceChildren(...children) { this.lines = children.map(child => child.textContent); }
  }
};
const calls = [];
const reconContext = {
  document: {
    getElementById(id) { return reconControls[id]; },
    createElement() { return {}; }
  },
  URLSearchParams,
  fetch: async (url, options) => {
    calls.push([options.body.get("target"), options.body.get("command")]);
    return { ok: true, text: async () => "RESULT" };
  }
};
vm.runInNewContext("async function runRecon(button, requests) {" + reconSource, reconContext);
(async () => {
  await reconControls.arpwalk.listeners.click({ currentTarget: reconControls.arpwalk });
  assert.deepEqual(calls.splice(0), [["modem", "arp -n"], ["phone", "ip -4 neigh"]]);
  assert.ok(reconControls["network-check-output"].lines.includes("MODEM // ARP"));
  await reconControls.webwalk.listeners.click({ currentTarget: reconControls.webwalk });
  assert.equal(calls.length, 2);
  assert.ok(calls.every(call => call[0] === "phone"));
  assert.match(calls[1][1], /traceroute.*www\.google\.com/);
  console.log("RECON actions passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
console.log("SEC view selection and pagination passed.");
