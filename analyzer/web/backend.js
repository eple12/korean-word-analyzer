// 로컬 서버(web.py)에 묻는다
window.analyzeWord = async (word) => (await fetch(`api?word=${encodeURIComponent(word)}`)).json();
