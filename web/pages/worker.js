// Runs the Python game and bots with Pyodide, and AlphaFlip's network with ONNX Runtime Web
// (PyTorch is not available in Pyodide). Being a worker keeps the page responsive during a search.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";
import * as ort from "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/ort.wasm.min.mjs";

ort.env.wasm.wasmPaths = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/";
ort.env.wasm.numThreads = 1;    // threads need response headers that GitHub Pages cannot set

const FILES = ["engine.py", "puct.py", "mcts.py", "minimax.py", "shared.py", "browser.py"];

async function load(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(`Could not load ${path}: ${res.status}`);
    return new Uint8Array(await res.arrayBuffer());
}

async function start() {
    const [py, session] = await Promise.all([
        loadPyodide({ packages: ["numpy"] }),
        load("model.onnx").then(model => ort.InferenceSession.create(model)),
    ]);
    await Promise.all(FILES.map(async name => py.FS.writeFile(name, await load(`py/${name}`))));
    const browser = py.pyimport("browser");
    browser.set_network(async x => {
        const { logits, value } = await session.run({ x: new ort.Tensor("float32", x, [1, 3, 8, 8]) });
        return [logits.data, value.data[0]];
    });
    return browser;
}

const ready = start();
ready.catch(() => {});      // reported by the requests below

onmessage = async ({ data: { id, path, body } }) => {
    try {
        postMessage({ id, result: await (await ready).handle(path, body) });
    } catch (e) {
        postMessage({ id, error: e.message });
    }
};
