import assert from "node:assert/strict";
import os from "node:os";
import process from "node:process";

// Upstream fixed uptime in alpha 28; keep it covered.
assert.ok(process.uptime() > 0 && os.uptime() > 0);

const timeout = setTimeout(() => assert.fail("SIGTERM was not delivered"), 5000);
process.once("SIGTERM", () => {
  clearTimeout(timeout);
  console.log("Native signal delivery and uptime checks passed");
});
setTimeout(() => process.kill(process.pid, "SIGTERM"), 20);
