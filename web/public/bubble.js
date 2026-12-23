/* Cited Answers chat button. Usage: <script src="https://YOUR-SITE/bubble.js" defer></script> */
(() => {
  if (document.getElementById("cited-answers-bubble")) return;
  const src = new URL("/bubble", document.currentScript ? document.currentScript.src : location.href).href;
  const host = document.createElement("div");
  host.id = "cited-answers-bubble";
  const root = host.attachShadow({ mode: "open" }); // the website's own styles can't reach in
  root.innerHTML = `<style>
    button{position:fixed;right:20px;bottom:20px;z-index:2147483000;min-height:52px;padding:0 22px;border:0;border-radius:16px;
      background:#1a1f4a;color:#fff;font:600 17px/1 system-ui,sans-serif;cursor:pointer;box-shadow:0 10px 26px #0000003d}
    button:focus-visible{outline:3px solid #1a1f4a;outline-offset:3px;box-shadow:0 0 0 3px #fff}
    div{position:fixed;right:20px;bottom:84px;z-index:2147483000;width:min(400px,calc(100vw - 40px));height:min(640px,calc(100dvh - 104px));
      border-radius:22px;overflow:hidden;box-shadow:0 18px 50px #00000047;background:#ff9584}
    div[hidden]{display:none}
    iframe{width:100%;height:100%;border:0;display:block}
    @media(prefers-color-scheme:dark){button{background:#ffb95c;color:#13233f}button:focus-visible{outline-color:#ffb95c;box-shadow:0 0 0 3px #13233f}div{background:#13233f}}
  </style><div hidden></div><button type="button" aria-expanded="false">Ask us</button>`;
  const panel = root.querySelector("div"), button = root.querySelector("button");
  const toggle = (open) => {
    if (open && !panel.firstChild) { // loaded on the first press, so it costs the website nothing before
      const f = document.createElement("iframe");
      f.src = src; f.title = "Support chat";
      panel.append(f);
    }
    panel.hidden = !open;
    button.textContent = open ? "Close" : "Ask us";
    button.setAttribute("aria-expanded", String(open));
  };
  button.onclick = () => toggle(panel.hidden);
  root.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) { toggle(false); button.focus(); } });
  document.body.append(host);
})();
