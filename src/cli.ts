import { readFile, writeFile, mkdir } from "node:fs/promises";
import { spawn } from "node:child_process";
import { dirname, resolve } from "node:path";

import peggy from "peggy";

import { buildIR, type BatteryAst } from "../ir.js";
import { generatePybamm } from "./generatePybamm.js";

type CliOptions = {
  input: string;
  irOutput?: string;
  pybammOutput?: string;
  output?: string;
  pythonBin: string;
};

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const source = await readFile(options.input, "utf8");
  const grammar = await readFile(resolve("grammar.peggy"), "utf8");
  const parser = peggy.generate(grammar);
  const ast = parser.parse(source) as BatteryAst;
  const ir = buildIR(ast);
  const pybamm = generatePybamm(ir);
  const irOutput = options.irOutput ?? (options.output ? defaultIrOutput(ir.name) : undefined);

  if (irOutput) {
    await writeText(irOutput, `${JSON.stringify(ir, null, 2)}\n`);
  } else {
    console.log(JSON.stringify(ir, null, 2));
  }

  if (options.pybammOutput) {
    await writeText(options.pybammOutput, pybamm.script);
  }

  if (options.output) {
    if (!irOutput) {
      throw new Error("PyBaMM実行にはIR JSONの出力先が必要です。");
    }
    await runPybammApi(options.pythonBin, irOutput, options.output);
  }
}

function parseArgs(args: string[]): CliOptions {
  let input: string | undefined;
  let irOutput: string | undefined;
  let pybammOutput: string | undefined;
  let output: string | undefined;
  let pythonBin = process.env.PYTHON ?? "python3";

  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index];
    if (arg === "--ir" || arg === "-i") {
      irOutput = requireValue(args, (index += 1), arg);
    } else if (arg === "--pybamm" || arg === "-p") {
      pybammOutput = requireValue(args, (index += 1), arg);
    } else if (arg === "--output" || arg === "-o") {
      output = requireValue(args, (index += 1), arg);
    } else if (arg === "--python-bin") {
      pythonBin = requireValue(args, (index += 1), arg);
    } else if (arg === "--help" || arg === "-h") {
      printHelp();
      process.exit(0);
    } else if (arg.startsWith("-")) {
      throw new Error(`未知のオプションです: ${arg}`);
    } else if (!input) {
      input = arg;
    } else {
      throw new Error(`入力ファイルは1つだけ指定してください: ${arg}`);
    }
  }

  if (!input) {
    printHelp();
    throw new Error("入力DSLファイルを指定してください。");
  }

  return {
    input,
    irOutput,
    pybammOutput,
    output,
    pythonBin,
  };
}

function requireValue(args: string[], index: number, option: string) {
  const value = args[index];
  if (!value || value.startsWith("-")) {
    throw new Error(`${option} にはファイルパスが必要です。`);
  }
  return value;
}

async function writeText(path: string, contents: string) {
  await mkdir(dirname(path), { recursive: true });
  await writeFile(path, contents, "utf8");
}

async function runPybammApi(pythonBin: string, irPath: string, outputPath: string) {
  await mkdir(dirname(outputPath), { recursive: true });
  const apiPath = resolve("python/pybamm_api.py");
  const child = spawn(pythonBin, [apiPath, "--ir", irPath, "--output", outputPath], {
    stdio: "inherit",
  });

  const exitCode = await new Promise<number | null>((resolveProcess, reject) => {
    child.on("error", reject);
    child.on("close", resolveProcess);
  });

  if (exitCode !== 0) {
    throw new Error(`PyBaMM APIの実行に失敗しました。終了コード: ${exitCode}`);
  }
}

function defaultIrOutput(name: string) {
  const safe = name.replace(/[^\w.-]+/g, "_").replace(/^_+|_+$/g, "");
  return `build/${safe || "battery"}.ir.json`;
}

function printHelp() {
  console.log(`Usage:
  npm run compile -- sample.bry --ir build/sample.ir.json --output results/sample.csv
  npm run compile -- sample.bry --ir build/sample.ir.json --pybamm build/sample.py

Options:
  -i, --ir <path>       IR JSONを書き出す
  -p, --pybamm <path>   PyBaMM Pythonスクリプトを書き出す
  -o, --output <path>   Python APIでPyBaMMを実行してCSVを書き出す
      --python-bin <cmd> Python実行コマンドを指定する（既定: PYTHONまたはpython3）
`);
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
});
