"""/miss-report — what the vocabulary fails to find, in a browser.

The CLI (tools/search_miss_report.py) is the regression guard: a fixed corpus,
an exit code, run before a deploy. This is the other half — a page for trying
phrases the moment you think of them, without a terminal.

Same origin as /mcp, so the browser can call the real search directly. Your
phrase list lives in localStorage, so it survives a reload and grows into your
own working corpus; the canonical regression corpus stays in the repo.
"""

DEFAULT_CORPUS = """\
# One phrase per line. Add `expect=<path fragment>` where it matters WHICH
# term wins. Lines starting with # are ignored.

business cards      expect=ordering/products/business-cards
flyers              expect=ordering/products/flyers
leaflets            expect=ordering/products/flyers
brochures           expect=ordering/products/brochures
roll-up banner      expect=ordering/products/rollups
pavement sign       expect=ordering/products/pavement-signs
correx              expect=board-materials/plastic
canvas print        expect=ordering/products/canvas-prints
perfect bound       expect=binding/perfect-binding
wiro                expect=binding/wire-o-binding
spot UV             expect=embellishments/spot-uv-varnish
Pantone             expect=color-matching-systems/pantone-matching-system
NCS                 expect=color-matching-systems/ncs
spot colour         expect=features/colors/spot-color
visittkort          expect=ordering/products/business-cards
kanalplast          expect=board-materials/plastic
Vierfarbdruck       expect=features/colors/cmyk
名刺
スミ                 expect=features/colors/black
"""

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>PTPGE — Search miss report</title>
<style>__FRAME_CSS__
:root{--paper:#faf9f6;--ink:#20261f;--mut:#5b5b54;--line:#e4e2dc;--card:#fff;--soft:#f6f5f1;
 --ok:#1b6a3d;--okbg:#e6f2ea;--weak:#6b4000;--weakbg:#fff3d6;
 --wrong:#8a4b00;--wrongbg:#fbeee0;--miss:#a3231d;--missbg:#fde8e8}
html.dark{--paper:#141512;--ink:#f2f3ef;--mut:#9a9a92;--line:rgba(255,255,255,.13);--card:#1e201c;--soft:#1e201c;
 --okbg:#16301f;--ok:#7fd3a0;--weakbg:#3a2c0c;--weak:#f0c468;--wrongbg:#3a2710;--wrong:#f0b070;--missbg:#3a1614;--miss:#f09a94}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.7 var(--pf-sans);-webkit-font-smoothing:antialiased}
.wrap{max-width:1140px;margin:0 auto;padding:56px 24px 24px}
.eyebrow{font:600 11px/1.4 var(--pf-sans);letter-spacing:.18em;text-transform:uppercase;margin:0 0 14px}
h1{font:italic 600 clamp(30px,4.6vw,48px)/1.12 var(--pf-serif);margin:0 0 18px;letter-spacing:.005em}
.sub{font-size:17px;line-height:1.78;opacity:.94;max-width:760px;margin:0 0 26px}
.sub a,.note a{color:inherit}
textarea{width:100%;min-height:230px;padding:16px 18px;border:1px solid var(--line);
 border-radius:10px;font:13px/1.65 var(--pf-mono);background:var(--card);color:var(--ink);resize:vertical}
textarea:focus{outline:none;border-color:var(--ink)}
.bar{display:flex;gap:10px;align-items:center;margin:14px 0 26px;flex-wrap:wrap}
button.b{border:1px solid var(--ink);background:var(--ink);color:var(--paper);font:600 13px/1 var(--pf-sans);
 letter-spacing:.04em;padding:11px 20px;border-radius:999px;cursor:pointer}
button.b.ghost{background:transparent;color:var(--ink)}
button.b:disabled{opacity:.4;cursor:default}
.count{font-size:12.5px;color:var(--mut)}
.sum{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}
.pill,.v{display:inline-block;font:600 11px/1 var(--pf-sans);letter-spacing:.08em;text-transform:uppercase;
 border:1px solid;border-radius:999px;padding:5px 10px;white-space:nowrap}
.pill.ok,.v.OK{color:var(--ok);background:var(--okbg)}
.pill.weak,.v.WEAK{color:var(--weak);background:var(--weakbg)}
.pill.wrong,.v.WRONG{color:var(--wrong);background:var(--wrongbg)}
.pill.miss,.v.MISS{color:var(--miss);background:var(--missbg)}
table{width:100%;border-collapse:collapse;font-size:14px;margin:0 0 8px}
th{text-align:left;font:600 12px/1.4 var(--pf-sans);text-transform:uppercase;letter-spacing:.08em;color:var(--mut);padding:10px 14px 10px 0}
td{padding:12px 14px 12px 0;border-top:1px solid var(--line);vertical-align:top}
code{font-family:var(--pf-sans);background:var(--soft);padding:1px 6px;border-radius:4px;font-size:13px}
td code{background:none;padding:0}
.exp{color:var(--mut);font-size:12.5px}
.note{color:var(--mut);font-size:12.5px;line-height:1.7;margin-top:22px;max-width:820px}
.note b{color:var(--ink)}
</style></head><body>
__FRAME_HEADER__
<div class="wrap">
<div class="eyebrow">PTPGE · Tools</div>
<h1>Search miss report</h1>
<p class="sub">What the vocabulary fails to find: type or paste buyer phrases and run them
against the live search. Your list is kept in this browser.
Try single words in the <a href="/playground">playground</a>.</p>

<textarea id="corpus" spellcheck="false"></textarea>
<div class="bar">
  <button class="b" id="run">Run</button>
  <button class="b ghost" id="reset">Reset to default list</button>
  <button class="b ghost" id="copy" disabled>Copy failures</button>
  <span class="count" id="status"></span>
</div>

<div class="sum" id="sum"></div>
<div id="out"></div>

<p class="note"><b>MISS</b> — nothing came back: the word exists in the trade and not in the
vocabulary. <b>WRONG</b> — something came back, but not the term you pinned with
<code>expect=</code>: usually two terms competing for one word. <b>WEAK</b> — the right term,
but barely; it will lose the moment a competitor appears. What you find is a word the trade
uses and the vocabulary does not know yet: propose it at
<a href="https://ptpge.org/contribute/">ptpge.org/contribute</a>, with the term it belongs to
if you know it. <b>Copy failures</b> gives you the list to paste.</p>
</div>

<script>
const KEY = "ptpge-miss-corpus";
const DEFAULT = __DEFAULT__;
const ta = document.getElementById("corpus");
ta.value = localStorage.getItem(KEY) || DEFAULT;
ta.addEventListener("input", () => { try { localStorage.setItem(KEY, ta.value); } catch (e) {} });
document.getElementById("reset").onclick = () => {
  ta.value = DEFAULT; try { localStorage.setItem(KEY, DEFAULT); } catch (e) {}
};

function parse(text) {
  return text.split("\\n").map(l => l.trim())
    .filter(l => l && !l.startsWith("#"))
    .map(l => {
      let expect = null, q = l;
      const i = l.indexOf("expect=");
      if (i > -1) { expect = l.slice(i + 7).trim(); q = l.slice(0, i).trim(); }
      return { q, expect };
    }).filter(r => r.q);
}

async function search(query) {
  const r = await fetch("/mcp", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call",
      params: { name: "ptpge_search_terms", arguments: { query, limit: 3 } } })
  });
  const j = await r.json();
  const txt = j?.result?.content?.[0]?.text;
  if (!txt) return [];
  const d = JSON.parse(txt);
  return d.results || d.terms || [];
}

let failures = [];

document.getElementById("run").onclick = async () => {
  const rows = parse(ta.value);
  const btn = document.getElementById("run"), st = document.getElementById("status");
  btn.disabled = true; failures = [];
  const counts = { OK: 0, WEAK: 0, WRONG: 0, MISS: 0 };
  const body = [];
  for (let i = 0; i < rows.length; i++) {
    st.textContent = `${i + 1} / ${rows.length}…`;
    let hits = [];
    try { hits = await search(rows[i].q); } catch (e) {}
    const top = hits[0];
    const got = top ? (top.id || "").replace("https://ptpge.org/v1/", "") : "";
    const score = top ? top.score : null;
    let v = "OK";
    if (!top) v = "MISS";
    else if (rows[i].expect && !got.includes(rows[i].expect)) v = "WRONG";
    else if (score !== null && score < 0.55) v = "WEAK";
    counts[v]++;
    if (v !== "OK") failures.push(`${rows[i].q}  →  ${got || "nothing"}${
      rows[i].expect ? "  (expected " + rows[i].expect + ")" : ""}`);
    body.push(`<tr>
      <td><span class="v ${v}">${v}</span></td>
      <td>${rows[i].q.replace(/</g, "&lt;")}</td>
      <td><code>${score === null ? "—" : score}</code></td>
      <td><code>${got || "nothing found"}</code>${
        v === "WRONG" ? `<div class="exp">expected ${rows[i].expect}</div>` : ""}</td>
    </tr>`);
  }
  document.getElementById("sum").innerHTML =
    `<span class="pill ok">${counts.OK} ok</span>` +
    (counts.WEAK ? `<span class="pill weak">${counts.WEAK} weak</span>` : "") +
    (counts.WRONG ? `<span class="pill wrong">${counts.WRONG} wrong</span>` : "") +
    (counts.MISS ? `<span class="pill miss">${counts.MISS} missing</span>` : "");
  document.getElementById("out").innerHTML =
    `<table><thead><tr><th></th><th>Phrase</th><th>Score</th><th>Top result</th></tr></thead>
     <tbody>${body.join("")}</tbody></table>`;
  st.textContent = `${rows.length} phrases`;
  btn.disabled = false;
  document.getElementById("copy").disabled = failures.length === 0;
};

document.getElementById("copy").onclick = () => {
  navigator.clipboard.writeText(failures.join("\\n"));
  document.getElementById("copy").textContent = "Copied";
  setTimeout(() => document.getElementById("copy").textContent = "Copy failures", 1400);
};
</script>
__FRAME_FOOTER__
</body></html>
"""


def page_html() -> str:
    """The page in the frame of ptpge.org (header, typography, footer) — the same frame as /check and /playground."""
    import json as _json
    try:
        from ._frame import FRAME_CSS, FRAME_HEADER, FRAME_FOOTER
    except Exception:  # pragma: no cover
        FRAME_CSS, FRAME_HEADER, FRAME_FOOTER = "", "", ""
    return (PAGE.replace("__FRAME_CSS__", FRAME_CSS).replace("__FRAME_HEADER__", FRAME_HEADER)
            .replace("__FRAME_FOOTER__", FRAME_FOOTER).replace("__DEFAULT__", _json.dumps(DEFAULT_CORPUS)))
