// Stops early, with a clear message, when Node is too old for this project's tools
// (Vitest 5 needs Node 22.12+). Runs before dev, build and test.
const [major, minor] = process.versions.node.split(".").map(Number);
const ok = major > 22 || (major === 22 && minor >= 12);

if (!ok) {
  console.error(
    `\nNode ${process.versions.node} is too old for this project.\n` +
      "Please install Node 22 LTS (22.12 or newer) from https://nodejs.org, then run the command again.\n",
  );
  process.exit(1);
}
