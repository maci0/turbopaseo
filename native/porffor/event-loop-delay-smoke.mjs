import perfHooks, { monitorEventLoopDelay } from "node:perf_hooks";
const monitor = monitorEventLoopDelay({ resolution: 5 });
if (perfHooks.monitorEventLoopDelay !== monitorEventLoopDelay || !monitor.enable() || monitor.enable()) process.exit(1);
setTimeout(() => {
  const until = performance.now() + 45;
  while (performance.now() < until) {}
}, 12);
setTimeout(() => {
  if (monitor.count < 2 || monitor.max < 35e6 || monitor.percentile(50) <= 0 || monitor.percentile(100) !== monitor.max) process.exit(2);
  if (!monitor.disable() || monitor.disable()) process.exit(3);
  monitor.reset();
  if (monitor.count !== 0 || monitor.max !== 0) process.exit(4);
  console.log("Native event-loop delay monitor captured a real stall and reset");
}, 110);
