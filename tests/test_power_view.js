const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "power.html"), "utf8");
const source = page.split("<script>")[1].split("</script>")[0];
const status = { textContent: "" };
const connection = { textContent: "" };
const button = {
  dataset: { action: "global-off" }, textContent: "SHUT DOWN ALL", disabled: true,
  addEventListener(name, callback) { this.callback = callback; },
};
let confirmResult = false;
let posts = 0;
let failStatus = false;
let failPost = false;
const context = vm.createContext({
  document: {
    querySelectorAll: () => [button],
    getElementById: id => id === "power-status" ? status : connection,
  },
  URLSearchParams,
  confirm: () => confirmResult,
  prompt: () => "POWER",
  setInterval() {},
  fetch: async (url, options = {}) => {
    if (options.method === "POST") {
      posts++;
      assert.equal(options.body.get("action"), "global-off");
      if (failPost) return { ok: false, json: async () => ({ ok: false, error: "busy" }) };
      return { ok: true, json: async () => ({ ok: true }) };
    }
    if (failStatus) throw new Error("offline");
    return { ok: true, json: async () => ({
      ok: true, status: { running: false, message: "Ready" },
    }) };
  },
});
vm.runInContext(source, context);

(async () => {
  await context.refreshPowerStatus();
  assert.equal(button.disabled, false);
  await context.startPowerAction(button);
  assert.equal(posts, 0, "canceling must not send a power request");
  confirmResult = true;
  await context.startPowerAction(button);
  assert.equal(posts, 1);
  failPost = true;
  await context.startPowerAction(button);
  assert.match(connection.textContent, /busy/, "request errors must survive status refresh");
  status.textContent = "Last warning";
  failStatus = true;
  await context.refreshPowerStatus();
  assert.equal(status.textContent, "Last warning");
  assert.match(connection.textContent, /not proof/);
  assert.equal(button.disabled, true);
  console.log("Power menu tests passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
