import { compare, compareSync, genSaltSync, hashSync } from "bcryptjs";

const salt = "$2b$12$abcdefghijklmnopqrstuu";
const vectors = [
  ["synthetic local authentication probe", salt + "XB1WjtLezG1jAxKKaC6bpR4t.mRRSbG"],
  ["Paseo café 😀", salt + "a9Tby60wH7JJ4RCL.bpPl9MH9zibC/K"],
  ["first\0second", salt + "T65xlZ4zZlj7Tht7F28zHVNvJ7YY4n."],
];

for (const [password, expected] of vectors) {
  if (hashSync(password, salt) !== expected) throw new Error("Native bcrypt hash mismatch");
}
if (compareSync("first", vectors[2][1])) throw new Error("Native bcrypt accepted a truncated password");

const [password] = vectors[0];
const generated = hashSync(password, genSaltSync(12));
if (!await compare(password, generated)) throw new Error("Native bcrypt verification failed");
console.log("Native bcrypt cost-12 interoperability and verification checks passed");
