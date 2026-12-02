"use strict";

const fs = require("node:fs");
const path = require("node:path");

function argument(name) {
  const index = process.argv.indexOf(name);
  if (index < 2 || !process.argv[index + 1]) throw new Error("Missing " + name);
  return process.argv[index + 1];
}

const request = JSON.parse(fs.readFileSync(argument("--request"), "utf8"));
const result = {
  protocol: request.protocol, requestId: request.requestId, success: false,
  state: "failed", message: "", restartRequired: [], contributions: [],
  environment: {}, arguments: []
};

try {
  if (request.protocol !== "evejs_launcher_mod_v1" || request.mod.id !== "example.orbit-counter") {
    throw new Error("Unsupported request.");
  }
  switch (request.action) {
    case "install":
    case "verify":
    case "recover": {
      const format = JSON.parse(fs.readFileSync(path.join(__dirname, "counter-format.json"), "utf8"));
      if (format.schemaVersion !== 1) throw new Error("Unsupported counter format.");
      break;
    }
    case "prepare_disable":
    case "prepare_remove":
      // This example installs no companion files and owns no external state.
      break;
    default:
      throw new Error("Unsupported lifecycle action.");
  }
  result.success = true;
  result.state = "ready";
} catch (error) {
  result.message = error.message;
}
fs.writeFileSync(argument("--result"), JSON.stringify(result));
