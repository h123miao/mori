// Run from a clean checkout with Node. No network, key or database required.
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const root = __dirname + "/src/main/assets/";
const app = {}, saved = new Map();
const context = vm.createContext({
  document: {querySelector: () => app}, setInterval: () => {}, scrollTo: () => {}, scrollY: 0,
  localStorage: {getItem: k => saved.get(k), setItem: (k, v) => saved.set(k, v)}
});
const run = code => vm.runInContext(code, context);
for (const file of ["cast.js", "ui.js"]) run(fs.readFileSync(root + file, "utf8"));
assert.equal(run("new Set(cast.map(c=>c.id)).size"),16);
assert.equal(run("cast.map(c=>c.id).join(' ')"),"01 04 09 12 02 05 10 13 06 08 14 15 03 07 11 16");
assert(run("cast.every(c=>c.grade==='大一' && c.age===18 && c.nodes.length>=6)"));
assert.equal(run("cast.reduce((s,c)=>s+c.nodes.length,0)"),98);
for(let i=0;i<16;i++){
  run("nav('bio',"+i+")");
  assert(app.innerHTML.includes(run("cast["+i+"].name")));
  run("nav('edit',"+i+")");
  assert(app.innerHTML.includes("node5"));
}
for(let i=0;i<5;i++){
  run("nav('scene',"+i+")");
  assert(app.innerHTML.includes(run("regions["+i+"]")));
  run("nav('dialog',"+i+")");
  assert(!app.innerHTML.includes('同一刻，两本日记'));
  run("setView(true)");
  assert(app.innerHTML.includes('同一刻，两本日记'));
  run("setView(false)");
}
run("setView(true);nav('sim');days=365;render()");
assert(app.innerHTML.includes("11,680"));
run("nav('pair');role=0;choose(4)");
assert(JSON.parse([...saved.values()][0]).pair[0]===4);
console.log("OK: public node data, portraits, edit forms, scenes, view switch, budget, local pair");
