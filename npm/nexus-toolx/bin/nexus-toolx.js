#!/usr/bin/env node
"use strict";

// Thin launcher: finds the NEXUS TOOLX checkout and the Python interpreter,
// then runs `main.py <command> ...` with inherited stdio.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

function isRoot(dir) {
  const pyproject = path.join(dir, "pyproject.toml");
  if (!fs.existsSync(path.join(dir, "main.py")) || !fs.existsSync(pyproject)) {
    return false;
  }
  try {
    const text = fs.readFileSync(pyproject, "utf8");
    return /name\s*=\s*"nexus-toolx"/.test(text);
  } catch {
    return false;
  }
}

function findRoot() {
  const fromEnv = (process.env.NEXUS_TOOLX_ROOT || "").trim();
  if (fromEnv && isRoot(fromEnv)) {
    return path.resolve(fromEnv);
  }
  let current = process.cwd();
  for (let i = 0; i < 8; i += 1) {
    if (isRoot(current)) {
      return current;
    }
    const parent = path.dirname(current);
    if (parent === current) {
      break;
    }
    current = parent;
  }
  return null;
}

function pythonCandidates(root) {
  const list = [];
  if ((process.env.NEXUS_PYTHON || "").trim()) {
    list.push({ command: process.env.NEXUS_PYTHON.trim(), prefix: [] });
  }
  const venv =
    process.platform === "win32"
      ? path.join(root, ".venv", "Scripts", "python.exe")
      : path.join(root, ".venv", "bin", "python");
  if (fs.existsSync(venv)) {
    list.push({ command: venv, prefix: [] });
  }
  if (process.platform === "win32") {
    list.push({ command: "py", prefix: ["-3"] });
  }
  list.push({ command: "python3", prefix: [] });
  list.push({ command: "python", prefix: [] });
  return list;
}

const root = findRoot();
if (!root) {
  process.stderr.write(
    "Error: could not find a NEXUS TOOLX checkout.\n" +
      "Run this command inside the repository, or set NEXUS_TOOLX_ROOT to the repository path.\n"
  );
  process.exit(1);
}

const args = process.argv.slice(2);
let lastError = "";
for (const candidate of pythonCandidates(root)) {
  const probe = spawnSync(candidate.command, [...candidate.prefix, "--version"], {
    encoding: "utf8",
  });
  if (probe.error || probe.status !== 0) {
    lastError = probe.error ? probe.error.message : `exit ${probe.status}`;
    continue;
  }
  const result = spawnSync(
    candidate.command,
    [...candidate.prefix, path.join(root, "main.py"), ...args],
    { stdio: "inherit", cwd: process.cwd(), env: process.env }
  );
  if (result.error) {
    process.stderr.write(`Error: failed to start Python: ${result.error.message}\n`);
    process.exit(1);
  }
  if (result.signal) {
    process.kill(process.pid, result.signal);
  }
  process.exit(typeof result.status === "number" ? result.status : 1);
}

process.stderr.write(
  "Error: no working Python 3.12+ interpreter was found. Set NEXUS_PYTHON to a Python executable.\n"
);
if (lastError) {
  process.stderr.write(`Last error: ${lastError}\n`);
}
process.exit(1);
