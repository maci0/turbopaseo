let callbackError;
const result = process.stdout.write("closed pipe\n", (error) => {
  callbackError = error;
});
process.stdout.once("error", (error) => {
  if (result !== false || error.code !== "EPIPE" || error !== callbackError)
    throw new Error("Closed stdout must report EPIPE to its callback and error listener");
  process.exitCode = 0;
});
process.exitCode = 1;
