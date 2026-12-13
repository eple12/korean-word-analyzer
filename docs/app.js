const $ = (id) => document.getElementById(id);
let latest = 0;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// sure: "사전"(붙임표 그대로), 추정 퍼센트, 또는 null
function sureText(sure, guess) {
  if (sure === "사전") return "사전 100%";
  if (sure) return `추정 ${sure}%`;
  return guess ? "추정" : "";
}

function branch(data) {
  const item = element("li");
  const box = element("button", "", `node ${data.type}${data.guess ? " guessed" : ""}`);
  box.type = "button";
  if (data.form.length > 8) box.classList.add("long");
  box.setAttribute("aria-pressed", "false");
  box.append(element("b", data.form), element("span", data.verdict));
  const small = data.detail || data.pos;
  if (small) box.append(element("small", small));
  if (data.sure) box.append(element("em", sureText(data.sure)));
  box.addEventListener("click", () => {
    const pressed = box.getAttribute("aria-pressed") === "true";
    document.querySelectorAll(".node").forEach((n) => n.setAttribute("aria-pressed", "false"));
    box.setAttribute("aria-pressed", String(!pressed));
    $("note").textContent = pressed ? "" : data.note;
  });
  item.append(box);
  if (data.children.length) {
    const list = element("ul");
    data.children.forEach((child) => list.append(branch(child)));
    item.append(list);
  }
  return item;
}

function show(word, candidate) {
  $("title").textContent = word;
  const badges = $("badges");
  badges.replaceChildren(element("span", candidate.verdict, "badge main"));
  if (candidate.detail) badges.append(element("span", candidate.detail, "badge"));
  const sure = sureText(candidate.sure, candidate.guess);
  if (sure) badges.append(element("span", sure, candidate.sure === "사전" ? "badge" : "badge guessed"));

  $("bracket").textContent = candidate.tree ? candidate.bracket : "";
  $("tree").replaceChildren(...(candidate.tree ? [branch(candidate.tree)] : []));
  $("scroll").hidden = !candidate.tree;
  $("note").textContent = "";
  $("note").hidden = !candidate.tree;

  const rows = [];
  if (candidate.pos) rows.push(["품사", `${candidate.pos} (${candidate.wtype})`]);
  candidate.glosses.forEach((gloss, i) => rows.push([i ? "" : "뜻", gloss]));
  if (candidate.more) rows.push(["", `외 ${candidate.more}개`]);
  $("meaning").replaceChildren(...rows.flatMap(([k, v]) => [element("dt", k), element("dd", v)]));

  const scroll = $("scroll");
  scroll.scrollLeft = (scroll.scrollWidth - scroll.clientWidth) / 2;
}

function render(data) {
  $("result").hidden = false;
  const tabs = $("tabs");
  tabs.replaceChildren();
  if (data.error) {
    $("card").hidden = false;
    $("title").textContent = data.error;
    ["badges", "tree", "meaning"].forEach((id) => $(id).replaceChildren());
    $("bracket").textContent = "";
    $("scroll").hidden = $("note").hidden = true;
    return;
  }
  data.candidates.forEach((candidate, i) => {
    const tab = element("button", String(i + 1));
    tab.type = "button";
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-selected", String(i === 0));
    tab.title = candidate.bracket;
    tab.addEventListener("click", () => {
      [...tabs.children].forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
      show(data.word, candidate);
    });
    tabs.append(tab);
  });
  tabs.hidden = data.candidates.length < 2;
  show(data.word, data.candidates[0]);
}

async function search(word) {
  const ticket = ++latest;
  let data;
  try {
    data = await window.analyzeWord(word);
  } catch {
    data = { word, error: "분석기에 연결할 수 없습니다", candidates: [] };
  }
  if (ticket === latest) render(data);
}

// 주소의 #단어 를 기준으로 그려서 뒤로 가기와 새로 고침이 그대로 동작한다
function fromAddress() {
  const word = decodeURIComponent(location.hash.slice(1)).trim();
  $("word").value = word;
  if (word) search(word);
  else $("result").hidden = true;
}

function go(word) {
  if (!word) return;
  if (decodeURIComponent(location.hash.slice(1)) === word) search(word);
  else location.hash = encodeURIComponent(word);
}

$("search").addEventListener("submit", (event) => {
  event.preventDefault();
  go($("word").value.trim());
});
$("examples").addEventListener("click", (event) => {
  if (event.target.tagName === "BUTTON") go(event.target.textContent);
});
window.addEventListener("hashchange", fromAddress);
fromAddress();
