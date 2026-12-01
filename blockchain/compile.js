// Compiles contracts/Voting.sol with solc-js and writes build/Voting.json
// (ABI + bytecode) consumed by the FastAPI backend.
// Usage:  cd blockchain && npm install && npm run compile
const fs = require("fs");
const path = require("path");
const solc = require("solc");

const source = fs.readFileSync(path.join(__dirname, "contracts", "Voting.sol"), "utf8");
const input = {
  language: "Solidity",
  sources: { "Voting.sol": { content: source } },
  settings: {
    optimizer: { enabled: true, runs: 200 },
    evmVersion: "paris", // widest compatibility (Anvil, Ganache, py-evm tester)
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } },
  },
};

const output = JSON.parse(solc.compile(JSON.stringify(input)));
const errors = (output.errors || []).filter((e) => e.severity === "error");
(output.errors || []).forEach((e) => console.error(e.formattedMessage));
if (errors.length) process.exit(1);

const c = output.contracts["Voting.sol"].Voting;
const outDir = path.join(__dirname, "build");
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(
  path.join(outDir, "Voting.json"),
  JSON.stringify({ contractName: "Voting", compiler: solc.version(), abi: c.abi, bytecode: "0x" + c.evm.bytecode.object }, null, 2)
);
console.log("Compiled Voting.sol ->", path.join(outDir, "Voting.json"));
