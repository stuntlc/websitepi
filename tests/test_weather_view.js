const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const page = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
const source = page.slice(page.indexOf("function renderWeatherChart"), page.indexOf("function rotatePhonePhoto"));
const classes = new Set();
class Element {
  constructor() { this.children = []; this.style = {}; this.value = ""; }
  appendChild(child) { this.children.push(child); }
  replaceChildren(child) { this.children = [child]; this.value = ""; }
  set textContent(value) { this.value = value; this.children = []; }
  get textContent() { return this.value + this.children.map(child => child.textContent).join(""); }
  getBoundingClientRect() {
    return { width: this.style.width ? parseFloat(this.style.width) * 10 : Array.from(this.textContent).length * 12 };
  }
}
const elements = {
  outputPanel: { classList: {
    add: value => classes.add(value),
    remove: value => classes.delete(value),
    contains: value => classes.has(value),
    toggle: (value, enabled) => enabled ? classes.add(value) : classes.delete(value),
  } },
  outputContent: { innerText: "" },
  weatherToolbar: { hidden: true },
  weatherGraph: { hidden: true },
  weatherChart: new Element(),
  "media-container": { style: {} },
};
let resolveFetch;
const context = vm.createContext({
  document: {
    getElementById: id => elements[id],
    createElement: () => new Element(),
    createDocumentFragment: () => new Element(),
    createTextNode: text => ({ textContent: text }),
  },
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
  assert(elements.weatherGraph.hidden, "unrecognized forecasts remain visible as text");

  context.runAction("meteo.cgi");
  resolveFetch({ ok: true, text: async () =>
    "┌─ forecast ─┐\n│ graph      │\n└────────────┘\nWeather: Sunny\nLocation: Brussels\n" });
  await settle();
  assert.equal(elements.weatherChart.textContent, "┌─ forecast ─┐\n│ graph      │\n└────────────┘");
  assert.equal(elements.outputContent.innerText, "Weather: Sunny\nLocation: Brussels");
  assert.equal(elements.weatherGraph.hidden, false);

  context.runAction("meteo.cgi");
  resolveFetch({ ok: true, text: async () => "┌────┐\n│⠀⠀🌒│\n└────┘\nWeather: clear" });
  await settle();
  const graphLines = elements.weatherChart.children[0].children;
  const cells = graphLines[2].children.filter(child => child.className === "weather-chart-glyph");
  assert.deepEqual(cells.map(cell => cell.style.width), ["2ch", "2ch"]);
  assert(cells.every(cell => cell.children[0].style.transform.startsWith("scaleX(")));
  assert.equal(elements.outputContent.innerText, "Weather: clear");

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
  assert(elements.weatherToolbar.hidden);
  assert(elements.weatherGraph.hidden);
  resolveFetch({ ok: true, text: async () => "<pre>NETWORK STATUS</pre>" });
  await settle();
  assert.equal(elements.outputContent.innerText, "NETWORK STATUS");
  console.log("Weather panel tests passed.");
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
