import assert from "node:assert/strict";

const wide = new RegExp("｜/\n");
assert.equal(wide.source, "｜\\/\\n");
assert.equal(new RegExp(wide.source).test("｜/\n"), true);

const bytePattern = new RegExp("x/\n");
assert.equal(bytePattern.source, "x\\/\\n");
assert.equal(new RegExp(bytePattern.source).test("x/\n"), true);

const combined = new RegExp("(" + wide.source + ")|(" + bytePattern.source + ")");
assert.equal(combined.test("x/\n"), true);
assert.equal(combined.test("｜/\n"), true);
console.log("Byte and UTF-16 regex sources round-tripped");
