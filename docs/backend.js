// 서버 없이, 브라우저의 작업 스레드에서 분석한다 (GitHub Pages 용)
(() => {
  const status = document.getElementById("status");
  const waiting = new Map();
  let next = 0;
  let failure = "";

  function progress(text, ratio) {
    status.hidden = false;
    document.getElementById("status-text").textContent = text;
    document.getElementById("status-bar").style.width = `${Math.round(ratio * 100)}%`;
  }

  function fail(message) {
    failure = message;
    progress(message, 0);
    waiting.forEach(({ reject }) => reject(new Error(message)));
    waiting.clear();
  }

  const worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = ({ data }) => {
    if (data.type === "progress") progress(data.text, data.ratio);
    else if (data.type === "ready") status.hidden = true;
    else if (data.type === "failed") fail(data.message);
    else {
      waiting.get(data.id)?.resolve(data.result);
      waiting.delete(data.id);
    }
  };
  worker.onerror = () => fail("분석기를 불러오지 못했습니다");
  progress("불러오는 중", 0);

  window.analyzeWord = (word) => new Promise((resolve, reject) => {
    if (failure) return reject(new Error(failure));
    const id = ++next;
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, word });
  });
})();
