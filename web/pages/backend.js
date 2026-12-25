// Same api() as web/static/backend.js, answered by Python running in a web worker.
const worker = new Worker("worker.js", { type: "module" });
const pending = new Map();
let nextId = 0;

worker.onmessage = ({ data: { id, result, error } }) => {
    const { resolve, reject } = pending.get(id);
    pending.delete(id);
    if (error) reject(new Error(error));
    else resolve(JSON.parse(result));
};
worker.onerror = e => {
    for (const { reject } of pending.values()) reject(new Error(e.message || "The game failed to load"));
    pending.clear();
};

function api(path, body) {
    return new Promise((resolve, reject) => {
        pending.set(nextId, { resolve, reject });
        worker.postMessage({ id: nextId++, path, body: JSON.stringify(body ?? null) });
    });
}
