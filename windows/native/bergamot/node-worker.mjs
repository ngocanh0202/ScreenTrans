import {readFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {workerData} from 'node:worker_threads';

const script = new URL(workerData);
globalThis.__filename = fileURLToPath(script);
globalThis.__dirname = dirname(globalThis.__filename);
globalThis.require = createRequire(script);
console.log = console.debug = console.error.bind(console);
await import(script.href);

// Loading the pinned WASM is the only fetch the worker ever needs.
Object.defineProperty(globalThis.self, 'location', {value: script});
globalThis.self.fetch = async url => {
    if (url.protocol !== 'file:') throw new Error('Bergamot uses local assets only');
    const bytes = await readFile(url);
    return new Response(bytes, {headers: {'Content-Type': 'application/wasm'}});
};
