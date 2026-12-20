import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { brotliCompressSync, brotliDecompressSync, constants, gzipSync, gunzipSync } from 'node:zlib';

const root = new URL('.', import.meta.url);
const output = new URL('oss/', root);
const build = process.argv[2] === '--build';
const variants = [
  { encoding: 'gzip', suffix: 'gz', encode: data => gzipSync(data, { level: 9 }), decode: gunzipSync },
  {
    encoding: 'br', suffix: 'br', decode: brotliDecompressSync,
    encode: data => brotliCompressSync(data, {
      params: {
        [constants.BROTLI_PARAM_QUALITY]: 11,
        [constants.BROTLI_PARAM_SIZE_HINT]: data.length
      }
    })
  }
];

function describe(bytes) {
  return { bytes: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') };
}

// Only these two assets are intended for the standalone Three.js integration.
const manifest = {};
for (const name of ['refined-equipment.glb', 'logistics-building.glb']) {
  const source = await readFile(new URL(name, root));
  assert.equal(source.toString('ascii', 0, 4), 'glTF', name);
  assert.equal(source.readUInt32LE(8), source.length, name);
  const entry = describe(source);
  manifest[name] = entry;
  for (const { encoding, suffix, encode, decode } of variants) {
    const file = `${encoding}/${name}.${suffix}`;
    const target = new URL(file, output);
    if (build) {
      await mkdir(new URL('.', target), { recursive: true });
      await writeFile(target, encode(source));
    }
    const compressed = await readFile(target);
    const restored = decode(compressed, { maxOutputLength: source.length });
    assert(restored.equals(source), `${file} differs from ${name}. Run npm run build:oss.`);
    entry[encoding] = {
      file, ...describe(compressed),
      headers: { 'Content-Encoding': encoding, 'Content-Type': 'model/gltf-binary' }
    };
    console.log(`Verified ${file} (${compressed.length} bytes)`);
  }
}

const manifestPath = new URL('manifest.json', output);
if (build) await writeFile(manifestPath, JSON.stringify(manifest, null, 2) + '\n');
else assert.deepEqual(manifest, JSON.parse(await readFile(manifestPath, 'utf8')), 'OSS manifest mismatch');
