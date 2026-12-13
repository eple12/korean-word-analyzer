// analyze.py 를 Pyodide(브라우저용 Python)로 그대로 실행한다
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const DB_VERSION = "__DB_VERSION__";
const CODE_VERSION = "__CODE_VERSION__";
const DB_BYTES = __DB_BYTES__;
const report = (text, ratio) => postMessage({ type: "progress", text, ratio });

async function download(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const reader = response.body.getReader();
  const chunks = [];
  let received = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    received += value.length;
    const ratio = Math.min(1, received / DB_BYTES);
    report(`사전 내려받는 중 ${Math.round(ratio * 100)}%`, ratio);
  }
  return new Blob(chunks);
}

// 한 번 받은 사전은 브라우저 저장소에 두고 다시 쓴다
async function database() {
  const url = new URL(`stdict.db.gz?v=${DB_VERSION}`, self.location).href;
  let cache = null;
  try { cache = await caches.open("stdict"); } catch { /* 저장소를 못 쓰는 환경 */ }
  let blob = await (await cache?.match(url))?.blob();
  if (!blob) {
    blob = await download(url);
    try {
      for (const old of await cache.keys()) await cache.delete(old);
      await cache.put(url, new Response(blob));
    } catch { /* 저장 공간 부족 등: 이번 방문에만 사용 */ }
  }
  report("사전 푸는 중", 1);
  const head = new Uint8Array(await blob.slice(0, 2).arrayBuffer());
  const gzipped = head[0] === 0x1f && head[1] === 0x8b;
  const stream = gzipped ? blob.stream().pipeThrough(new DecompressionStream("gzip")) : blob.stream();
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function source(name) {
  const response = await fetch(`py/${name}?v=${CODE_VERSION}`);
  if (!response.ok) throw new Error(`${name}: ${response.status}`);
  return response.text();
}

async function start() {
  const bytes = await database();
  report("분석기 켜는 중", 1);
  const python = await loadPyodide();
  await python.loadPackage("sqlite3").catch(() => {});  // 판에 따라 기본 포함
  const home = "/home/pyodide";
  python.FS.writeFile(`${home}/stdict.db`, bytes, { canOwn: true });
  for (const name of ["analyze.py", "view.py"]) python.FS.writeFile(`${home}/${name}`, await source(name));
  const view = python.pyimport("view");
  postMessage({ type: "ready" });
  return view;
}

const ready = start();
ready.catch((error) => {
  console.error(error);
  postMessage({ type: "failed", message: "분석기를 불러오지 못했습니다" });
});

onmessage = async ({ data: { id, word } }) => {
  let result;
  try {
    const view = await ready;
    result = JSON.parse(view.respond_json(word));
  } catch (error) {
    console.error(error);
    result = { word, error: "분석하지 못했습니다", candidates: [] };
  }
  postMessage({ type: "result", id, result });
};
