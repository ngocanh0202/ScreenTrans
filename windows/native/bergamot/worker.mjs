import {createInterface} from 'node:readline';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
import {Worker as NodeWorker} from 'node:worker_threads';
import {BatchTranslator, TranslatorBacking} from '@browsermt/bergamot-translator/translator.js';

// The published worker uses CommonJS globals inside an ES module. Supply them in an isolated thread.
globalThis.Worker = class LocalWorker {
    constructor(url) {
        this.thread = new NodeWorker(new URL('./node-worker.mjs', import.meta.url), {workerData: url.href});
    }
    addEventListener(name, callback) {
        this.thread.on(name, data => callback({data}));
    }
    postMessage(message) {
        this.thread.postMessage(message);
    }
    terminate() {
        return this.thread.terminate();
    }
};

const directory = process.argv[2];
const options = {workers: 1, batchSize: 8, pivotLanguage: null, useNativeIntGemm: false};
class LocalBacking extends TranslatorBacking {
    async loadModelRegistery() {
        return [{from: 'en', to: 'vi'}];
    }

    async loadTranslationModel() {
        async function buffer(filename) {
            const view = await readFile(join(directory, filename));
            return view.buffer.slice(view.byteOffset, view.byteOffset + view.byteLength);
        }
        const [model, vocab, shortlist] = await Promise.all([
            buffer('model.envi.intgemm.alphas.bin'),
            buffer('vocab.envi.spm'),
            buffer('lex.50.50.envi.s2t.bin'),
        ]);
        return {model, vocabs: [vocab], shortlist, config: {'gemm-precision': 'int8shiftAlphaAll'}};
    }
}

const translator = new BatchTranslator(options, new LocalBacking(options));
const lines = createInterface({input: process.stdin, crlfDelay: Infinity});
try {
    for await (const line of lines) {
        let id;
        try {
            const request = JSON.parse(line);
            id = request.id;
            const results = await Promise.all(request.texts.map(async text => {
                if (text.trim() === '') return '';
                const response = await translator.translate({from: 'en', to: 'vi', text, html: false});
                return response.target.text;
            }));
            process.stdout.write(JSON.stringify({id, results}) + '\n');
        } catch (error) {
            process.stderr.write(String(error) + '\n');
            process.stdout.write(JSON.stringify({id, error: 'Bergamot translation failed'}) + '\n');
        }
    }
} finally {
    await translator.delete();
}
