const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "sensors.html"), "utf8");
assert.doesNotMatch(page, /ACCELEROMETER|chart-accel|accel-raw/);
const dashboard = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
assert.doesNotMatch(dashboard, /runAction\('(sensor\.sh|read_light\.py)'\)/);
const source = page.split("<script>")[1].split('pauseBtn.addEventListener("click"')[0];
const elements = {};
const packPoints = [];
function element(id) {
  if (!elements[id]) {
    const classes = new Set();
    elements[id] = {
      textContent: "", style: {}, width: 600, height: 120,
      setAttribute(name, value) { this[name] = value; },
      classList: {
        add(name) { classes.add(name); },
        remove(name) { classes.delete(name); },
        toggle(name, on) { if (on) classes.add(name); else classes.delete(name); },
        contains(name) { return classes.has(name); },
      },
      getContext() {
        return { clearRect() { if (id === "chart-pack") packPoints.length = 0; },
          fillText() {}, fillRect() {}, beginPath() {}, moveTo(x, y) { if (id === "chart-pack") packPoints.push([x, y]); },
          lineTo(x, y) { if (id === "chart-pack") packPoints.push([x, y]); }, stroke() {} };
      },
    };
  }
  return elements[id];
}
let payload;
const context = vm.createContext({
  document: { getElementById: element },
  fetch: async () => ({ ok: true, json: async () => payload }),
});
vm.runInContext(source, context);

(async () => {
  payload = {
    ok: true, timestamp: 1, proximity: "0.5", light: "0.00", light_last_event: "15:59:39.173",
    proximity_max_range: 1, sensor_warnings: ["accelerometer: no reading"],
  };
  await context.updateSensors();
  assert.equal(element("prox-indicator").textContent, "NEAR");
  assert.equal(element("status").textContent, "LIVE");
  assert.equal(element("light-val").textContent, "0 lx");
  assert.equal(element("light-event").textContent, "15:59:39.173");
  payload.proximity = "1";
  await context.updateSensors();
  assert.equal(element("prox-indicator").textContent, "FAR");
  payload.proximity = "";
  payload.light = "";
  payload.light_last_event = "";
  payload.sensor_warnings = ["no reading"];
  await context.updateSensors();
  assert.equal(element("prox-indicator").textContent, "UNKNOWN");
  assert.equal(element("prox-indicator").classList.contains("on"), false);
  assert.equal(element("light-val").textContent, "-- lx");
  assert.equal(element("light-event").textContent, "--");
  assert.equal(vm.runInContext("history.light.length", context), 0);
  assert.match(element("status").textContent, /light: no reading/);
  assert.match(element("status").textContent, /^PARTIAL:/);
  payload = {
    ok: true, light: { voltage: 0.125, level: "Dark" },
    pack: { voltage: 16.28, timestamp: 2, boot: "a", uptime: 2 },
    battery: {
      voltage: 16.28, timestamp: 1, fresh: true, monitoring_seconds: 3660,
      samples: [{ boot: "a", uptime: 1, voltage: 0 }],
    },
  };
  await context.updatePiSensors();
  assert.equal(element("pi-light-val").textContent, "0.125 V");
  assert.equal(element("pack-voltage").textContent, "16.28 V");
  assert.equal(element("pack-elapsed").textContent, "1h 1m");
  assert.equal(element("pack-status").textContent, "RECENT SAMPLE");
  assert.equal(element("pack-logged").textContent, "16.28 V");
  assert.equal(element("pack-count").textContent, "1");
  assert.equal(element("pack-scale").textContent, "16.23 - 16.33 V");
  assert.equal(element("pack-range").textContent, "16.28 - 16.28 V");
  context.drawPackChart([
    { boot: "a", uptime: 1, voltage: 16.34 },
    { boot: "a", uptime: 2, voltage: 16.05 },
  ]);
  assert.ok(packPoints[1][1] - packPoints[0][1] > 80, "zoom must show a visible downward slope");
  context.togglePackScale();
  assert.equal(element("pack-scale").textContent, "0.00 - 16.80 V");
  assert.equal(element("pack-scale-toggle")["aria-pressed"], "true");
  context.drawPackChart([
    { boot: "a", uptime: 1, voltage: 0 },
    { boot: "a", uptime: 2, voltage: 17.1 },
  ]);
  assert.equal(element("pack-scale").textContent, "0.00 - 17.10 V");
  assert.equal(element("pack-range").textContent, "0.00 - 17.10 V");
  context.togglePackScale();
  assert.equal(element("pack-scale-toggle")["aria-pressed"], "false");
  payload.pack = { voltage: 0.003, timestamp: 3, boot: "a", uptime: 3 };
  await context.updatePiSensors();
  assert.equal(element("pack-voltage").textContent, "0.00 V");
  assert.equal(element("pack-live-status").textContent, "NO VOLTAGE // CHECK CONNECTION");
  assert.equal(element("pack-count").textContent, "2");
  payload.battery.samples.push({ boot: "a", uptime: 3, voltage: 0.003 });
  payload.battery.fresh = false;
  await context.updatePiSensors();
  assert.equal(element("pack-count").textContent, "3");
  assert.match(element("pack-status").textContent, /STALE/);
  payload = { ok: true, light: null, light_error: "ADC unavailable", pack: null,
    pack_error: "Pack unavailable", battery: null, battery_error: "Logger stopped" };
  await context.updatePiSensors();
  assert.equal(element("pi-light-status").textContent, "ADC unavailable");
  assert.equal(element("pack-status").textContent, "Logger stopped");
  assert.equal(element("pack-live-status").textContent, "Pack unavailable");
  assert.equal(element("pack-voltage").textContent, "-- V");
  vm.runInContext("history.livePack = Array.from({length: 1440}, (_, i) => ({boot: 'a', uptime: i * 10, voltage: 16}))", context);
  payload = { ok: true, pack: { boot: "a", uptime: 14400, voltage: 15.9 } };
  await context.updatePiSensors();
  assert.equal(element("pack-count").textContent, "1441");
  console.log("Sensor dashboard tests passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
