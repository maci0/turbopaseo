import perfHooks, { monitorEventLoopDelay } from "node:perf_hooks";
import process from "node:process";

const startingUptime = process.uptime();
const monitor = monitorEventLoopDelay({ resolution: 5 });
if (perfHooks.monitorEventLoopDelay !== monitorEventLoopDelay || !monitor.enable() || monitor.enable()) {
  throw new Error("Could not enable the event-loop delay monitor");
}
setTimeout(() => {
  const until = performance.now() + 45;
  while (performance.now() < until) {}
}, 12);
setTimeout(() => {
  if (monitor.count < 2 || monitor.max < 35e6 || monitor.percentile(50) <= 0 ||
      monitor.percentile(100) !== monitor.max) {
    throw new Error("The histogram did not capture the event-loop stall");
  }
  if (!monitor.disable() || monitor.disable()) throw new Error("Could not disable the monitor");
  monitor.reset();
  if (monitor.count !== 0 || monitor.max !== 0) throw new Error("The histogram did not reset");
  if (!(startingUptime >= 0 && process.uptime() - startingUptime >= 0.035)) {
    throw new Error("Process uptime did not advance");
  }
  console.log("Native event-loop delay and process uptime checks passed");
}, 110);
