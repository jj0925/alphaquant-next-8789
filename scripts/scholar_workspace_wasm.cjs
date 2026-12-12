"use strict";
// Generic execution workspace. The interpreted program receives text inputs only.
const fs = require("node:fs");

async function main() {
  const [, , engine] = process.argv;
  const {code, files} = JSON.parse(fs.readFileSync(0,"utf8"));
  const {getQuickJS, shouldInterruptAfterDeadline} = require(engine);
  const vm = (await getQuickJS()).newContext();
  try {
    vm.runtime.setMemoryLimit(512 * 1024 * 1024);
    vm.runtime.setInterruptHandler(shouldInterruptAfterDeadline(Date.now() + 90000));
    const inputs = vm.newString(JSON.stringify(files));
    vm.setProp(vm.global,"workspaceInputs",inputs);
    inputs.dispose();
    const result = vm.evalCode(code + "\nJSON.stringify(main(JSON.parse(workspaceInputs)));","workspace.js");
    if (result.error) {
      const error = vm.dump(result.error);
      result.error.dispose();
      throw new Error(String(error.message || "JavaScript failed"));
    }
    const output = vm.getString(result.value);
    result.value.dispose();
    if (Buffer.byteLength(output) > 1024 * 1024) throw new Error("Result exceeds 1 MiB. Export a focused report.");
    JSON.parse(output);
    process.stdout.write(output);
  } finally {
    vm.dispose();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
