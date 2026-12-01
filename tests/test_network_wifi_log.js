const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "network.html"), "utf8");
const script = page.split("<script>")[1].split("</script>")[0];
new vm.Script(script);

const summarySource = script.split("function summarizeWifiLog(events) {")[1].split("\nasync function loadWifiLog()")[0];
const summarize = vm.runInNewContext("(function summarizeWifiLog(events) {" + summarySource + ")");
const event = (mac, message) => ({ mac, message, time: "Mar 12 02:22:12", radio: "wlan1" });
const rows = summarize([
  event("02:11:22:33:44:55", "STA - 02:11:22:33:44:55 is associated to TEST. Authentication successful."),
  event("02:11:22:33:44:55", "A wireless client is deauthenticated - 02:11:22:33:44:55"),
  event("02:11:22:33:44:55", "STA - 02:11:22:33:44:55 is associated to TEST. Authentication successful."),
  event("02:11:22:33:44:55", "Authentication rejected for 02:11:22:33:44:55"),
  event("02:11:22:33:44:66", "A wireless client is deauthenticated - 02:11:22:33:44:66")
]);
assert.equal(rows.length, 2);
assert.deepEqual([rows[0].connected, rows[0].disconnected, rows[0].other], [2, 1, 1]);
assert.equal(rows[0].events.length, 4);
assert.deepEqual([rows[1].connected, rows[1].disconnected, rows[1].other], [0, 1, 0]);
assert.equal(summarize([]).length, 0);
assert.throws(() => summarize([{ mac: "invalid" }]), /Invalid router log event/);

const mapSource = script.split("function drawConnectionMap(data) {")[1].split("\nfunction showDevice(key)")[0];
const connectionMap = { innerHTML: "" };
const context = {
  connectionMap,
  selectedDevice: { textContent: "" },
  selectedKey: "",
  mapDevices: new Map(),
  document: { getElementById: () => ({ textContent: "" }) },
  escapeHtml: value => String(value)
};
vm.runInNewContext("function drawConnectionMap(data) {" + mapSource + "\ndrawConnectionMap({devices: [], wifi_traffic: {ok: true, stations: []}});", context);
const portNames = ["PORT 1 // PI 2", "PORT 2 // SPARE", "PORT 3 // WINDOWS PC", "PORT 4 // PI 5"];
let previous = -1;
for (const name of portNames) {
  const index = connectionMap.innerHTML.indexOf(name);
  assert.ok(index > previous, name + " is missing or out of order");
  previous = index;
}
const handlers = {};
const interaction = {
  connectionMap: { addEventListener: (type, callback) => { handlers[type] = callback; } },
  showDevice: key => { interaction.selected = key; }
};
const listeners = script.split('connectionMap.addEventListener("click", event => {')[1].split("\nfunction renderLeases")[0];
vm.runInNewContext('connectionMap.addEventListener("click", event => {' + listeners, interaction);
const target = { closest: () => ({ dataset: { mapKey: "pc" }, contains: () => false }) };
handlers.pointerover({ target, pointerType: "mouse", relatedTarget: null });
assert.equal(interaction.selected, "pc");
handlers.focusin({ target });
assert.equal(interaction.selected, "pc");
assert.ok(page.indexOf('id="sim-progress"') < page.indexOf('id="connection-map"'));
assert.ok(!page.includes('id="topology"'));

const elements = { "wifi-log-status": {}, "wifi-log-events": {
  querySelectorAll: () => [{ dataset: { wifiMac: "02:11:22:33:44:55" } }]
} };
const escapeSource = script.split("function escapeHtml(value) {")[1].split("\nfunction drawConnectionMap")[0];
const escapeHtml = vm.runInNewContext("(function escapeHtml(value) {" + escapeSource + ")");
const logSource = script.split("async function loadWifiLog() {")[1].split('\ndocument.getElementById("wifi-log-panel")')[0];
const logContext = {
  document: { getElementById: id => elements[id] },
  secAuthorized: true,
  summarizeWifiLog: summarize,
  escapeHtml,
  window: { networkData: { devices: [{ mac: "02:11:22:33:44:55", label: "<Device>" }] } },
  fetch: async () => ({ ok: true, json: async () => ({ ok: true, events: [
    event("02:11:22:33:44:55", "STA - 02:11:22:33:44:55 is associated to TEST. Authentication successful."),
    event("02:11:22:33:44:55", "A wireless client is deauthenticated - 02:11:22:33:44:55")
  ] }) })
};
vm.runInNewContext("async function loadWifiLog() {" + logSource + "\nloadWifiLog();", logContext).then(() => {
  assert.equal((elements["wifi-log-events"].innerHTML.match(/<summary>/g) || []).length, 1);
  assert.ok(elements["wifi-log-events"].innerHTML.includes('data-wifi-mac="02:11:22:33:44:55" open'));
  assert.ok(elements["wifi-log-events"].innerHTML.includes("CONNECTED 1 // DISCONNECTED 1"));
  assert.ok(elements["wifi-log-events"].innerHTML.includes("&lt;Device&gt;"));
  assert.ok(!elements["wifi-log-events"].innerHTML.includes("<Device>"));
  console.log("Wi-Fi summaries, rendering and SEC map layout passed.");
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
