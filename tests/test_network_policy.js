const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "network.html"), "utf8");
const script = page.split("<script>")[1].split("</script>")[0];
const source = script.split("async function loadPolicies() {")[1].split("\nfunction summarizeWifiLog")[0];
const elements = {};
const handlers = {};
for (const id of ["policy-status", "policy-mac", "policy-ip", "policy-limit", "policy-wifi",
  "policy-selected", "policy-load", "policy-form"]) {
  elements[id] = { value: "", textContent: "", addEventListener: (type, callback) => {
    handlers[id + ":" + type] = callback;
  } };
}
const mac = "02:11:22:33:44:55";
let saved;
const context = {
  document: { getElementById: id => elements[id] },
  secAuthorized: true,
  policyDrafts: null,
  selectedKey: "device",
  mapDevices: new Map([["device", { device: { mac, ip: "10.0.0.77" } }]]),
  URLSearchParams,
  fetch: async (url, options) => {
    if (options.method === "POST") saved = options.body;
    return { ok: true, json: async () => ({ ok: true, enforced: false, policies: {
      [mac]: { ip: "10.0.0.77", limit_mb: 0, wifi: "block" }
    } }) };
  }
};
vm.runInNewContext("async function loadPolicies() {" + source, context);
(async () => {
  await context.loadPolicies();
  handlers["policy-selected:click"]();
  assert.equal(elements["policy-mac"].value, mac);
  assert.equal(elements["policy-limit"].value, 0);
  assert.equal(elements["policy-wifi"].value, "block");
  await handlers["policy-form:submit"]({ preventDefault() {} });
  assert.equal(saved.get("mac"), mac);
  assert.equal(saved.get("limit_mb"), "0");
  assert.match(elements["policy-status"].textContent, /not enforced/i);
  console.log("Policy draft UI passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
