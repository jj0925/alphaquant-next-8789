"use strict";
// Test-client process. Model-generated JS only sees the authorized data inside WebAssembly.
const fs = require("node:fs");

async function main() {
  const [, , engine, csv, source] = process.argv;
  const {getQuickJS, shouldInterruptAfterDeadline} = require(engine);
  const wasm = await getQuickJS();
  const vm = wasm.newContext();
  try {
    vm.runtime.setMemoryLimit(512 * 1024 * 1024);
    vm.runtime.setInterruptHandler(shouldInterruptAfterDeadline(Date.now() + 90000));
    const csvValue = vm.newString(fs.readFileSync(csv, "utf8"));
    vm.setProp(vm.global, "pairedCSV", csvValue);
    csvValue.dispose();
    const code = fs.readFileSync(source, "utf8");
    const result = vm.evalCode(code + "\nJSON.stringify(analyze(pairedCSV));", "luna-experiment.js");
    if (result.error) {
      const error = vm.dump(result.error);
      result.error.dispose();
      throw new Error(JSON.stringify(error));
    }
    const json = vm.getString(result.value);
    result.value.dispose();
    if (Buffer.byteLength(json) > 30 * 1024 * 1024) throw new Error("Experiment export exceeds 30 MiB.");
    JSON.parse(json);
    process.stdout.write(json);
  } finally {
    vm.dispose();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
