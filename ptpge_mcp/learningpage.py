"""/learning — what real requests could not resolve, accumulated.

The miss report is something you drive: you type phrases and see how they do.
This is the opposite — it fills itself from whatever actually happens. A word
an agent looked for and did not find, a phrase that only just matched, a colour
count a template could not settle: they land here whether the request came from
us, from the playground, or from somebody's integration.

Nothing identifies a caller. Phrases, scores and counts only.
"""

from __future__ import annotations

import html as _html
import json

from .learning import language_hint


def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


try:
    from ._frame import FRAME_CSS, FRAME_HEADER, FRAME_FOOTER
except Exception:  # pragma: no cover
    FRAME_CSS, FRAME_HEADER, FRAME_FOOTER = "", "", ""

# The page in the frame and the typography of ptpge.org (as /check, /playground and /miss-report).
CSS = FRAME_CSS + """
:root{--paper:#faf9f6;--ink:#20261f;--mut:#5b5b54;--line:#e4e2dc;--card:#fff;--soft:#f6f5f1;
 --ok:#1b6a3d;--okbg:#e6f2ea;--miss:#a3231d;--missbg:#fde8e8;--weak:#6b4000;--weakbg:#fff3d6;--q:#3f3f8a;--qbg:#ecebfa}
html.dark{--paper:#141512;--ink:#f2f3ef;--mut:#9a9a92;--line:rgba(255,255,255,.13);--card:#1e201c;--soft:#1e201c;
 --ok:#7fd3a0;--okbg:#16301f;--miss:#f09a94;--missbg:#3a1614;--weak:#f0c468;--weakbg:#3a2c0c;--q:#b9b8f2;--qbg:#25244a}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.7 var(--pf-sans);-webkit-font-smoothing:antialiased}
.wrap{max-width:1140px;margin:0 auto;padding:56px 24px 24px}
.eyebrow{font:600 11px/1.4 var(--pf-sans);letter-spacing:.18em;text-transform:uppercase;margin:0 0 14px}
h1{font:italic 600 clamp(30px,4.6vw,48px)/1.12 var(--pf-serif);margin:0 0 18px;letter-spacing:.005em}
.sub{font-size:17px;line-height:1.78;opacity:.94;max-width:760px;margin:0 0 26px}
.sub a,.note a{color:inherit}
h2{font:italic 600 24px/1.25 var(--pf-serif);margin:44px 0 6px}
h2 .tag{vertical-align:middle;margin-right:8px;font-style:normal}
h2 span:not(.tag){display:block;font:400 12.5px/1.7 var(--pf-sans);color:var(--mut);margin-top:6px}
table{width:100%;border-collapse:collapse;font-size:14px;margin:10px 0 6px}
th{text-align:left;font:600 12px/1.4 var(--pf-sans);text-transform:uppercase;letter-spacing:.08em;color:var(--mut);padding:10px 14px 10px 0}
td{padding:12px 14px 12px 0;border-top:1px solid var(--line);vertical-align:top}
td.n{font-weight:700;width:64px}
code{font-family:var(--pf-sans);background:var(--soft);padding:1px 6px;border-radius:4px;font-size:13px}
.tag,.lang{display:inline-block;font:600 11px/1 var(--pf-sans);letter-spacing:.08em;text-transform:uppercase;
 border:1px solid;border-radius:999px;padding:5px 10px;white-space:nowrap}
.tag.miss{color:var(--miss);background:var(--missbg)}
.tag.weak{color:var(--weak);background:var(--weakbg)}
.tag.q{color:var(--q);background:var(--qbg)}
.lang{font-size:10.5px;padding:4px 8px;border-color:var(--line);color:var(--mut)}
.lang.sure{background:var(--okbg);color:var(--ok);border-color:var(--ok)}
td.lg{width:96px}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:0 0 8px}
.card{display:flex;flex-direction:column;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.card b{font:italic 600 27px/1.15 var(--pf-serif)}
.card span{font:600 10.5px/1.4 var(--pf-sans);color:var(--mut);text-transform:uppercase;letter-spacing:.14em;order:-1}
.empty{color:var(--mut);font-size:13.5px;border:1px dashed var(--line);border-radius:10px;padding:16px 18px;margin-top:10px}
.note{color:var(--mut);font-size:12.5px;line-height:1.7;margin-top:34px;max-width:820px}
.note b{color:var(--ink)}
.btn{border:1px solid var(--line);background:transparent;color:var(--mut);font:600 11px/1 var(--pf-sans);
 letter-spacing:.04em;padding:6px 11px;border-radius:999px;cursor:pointer;white-space:nowrap}
.btn:hover{border-color:var(--miss);color:var(--miss)}
.btn.undo:hover{border-color:var(--ok);color:var(--ok)}
td.act{width:210px;text-align:right;white-space:nowrap}
details.ign{margin-top:34px}
details.ign summary{cursor:pointer;font-size:13.5px;color:var(--mut)}
details.ign summary b{color:var(--ink)}
.gloss{color:var(--mut);font:italic 400 14px/1.45 var(--pf-serif);margin-top:3px}
.ask{border:0;background:none;color:var(--mut);font:12px/1.4 var(--pf-sans);cursor:pointer;padding:3px 0 0;
 display:block;text-decoration:underline dotted}
.ask:hover{color:var(--ink)}
.ro{background:var(--soft);border:1px solid var(--line);border-radius:10px;
 padding:12px 16px;color:var(--mut);font-size:13px;margin-bottom:18px}
.off{background:var(--missbg);border:1px solid var(--miss);border-radius:10px;padding:12px 16px;
 color:var(--miss);font-size:13.5px;margin-bottom:18px}
.door{max-width:520px;margin:0 auto;padding:110px 24px 90px}
.door p{color:var(--mut);font-size:15px;margin:0 0 22px}
.door input{width:100%;padding:13px 16px;border:1px solid var(--line);border-radius:10px;font:14px/1.4 var(--pf-sans);
 background:var(--card);color:var(--ink)}
.door input:focus{outline:none;border-color:var(--ink)}
.door button{margin-top:14px;border:1px solid var(--ink);background:var(--ink);color:var(--paper);
 font:600 13px/1 var(--pf-sans);letter-spacing:.04em;padding:11px 22px;border-radius:999px;cursor:pointer}
"""


_READONLY = (
    '<div class="ro">You are reading with view-only access: everything is here, '
    'but setting a word aside as out of scope stays with the curator, so scope '
    'is never quietly redefined by two people at once.</div>')


def _language_of(row: dict, settled=None) -> tuple[str, bool]:
    """Which language a recorded phrase is in, and whether we actually know.

    Three sources, strongest first:

    1. The vocabulary. Once the word exists as a label or altLabel, the
       standard itself has settled the question — no detector needed. This is
       what makes a row heal: add "Fahnen" as a German altLabel, and the row
       that used to shrug stops guessing and says `de`.
    2. What the caller declared in `query_language`. They know what they typed.
    3. The characters, which only decide non-Latin scripts; for Latin ones it
       is marked a guess, because "fahnen" and "banner" give nothing away.

    Returns (tag, certain). An empty tag means we do not know, and the table
    says so rather than filling the column with plausible fiction.
    """
    phrase = row.get("key") or ""
    if settled:
        found = settled(phrase)
        if found:
            return found, True
    said = row.get("lang")
    if said:
        return said, True
    hint = row.get("hint") or language_hint(phrase)
    if hint:
        return hint.rstrip("?"), not hint.endswith("?")
    return "", False


def _rows(rows: list[dict], kind: str, curatable: bool = False, settled=None) -> str:
    if not rows:
        return ('<div class="empty">Nothing recorded yet — either everything asked for was '
                'found, or no one has asked since this was last cleared.</div>')
    out = []
    for r in rows[:120]:
        if kind == "colour":
            what = (f'<code>{esc(r.get("product"))}</code> · surface '
                    f'<b>{esc(r.get("surface"))}</b> · count <b>{esc(r.get("count"))}</b>')
            extra = f'{esc(r.get("candidates"))} readings open'
        else:
            what = esc(r.get("key"))
            if r.get("gloss"):
                # Read once, kept for good — the meaning of チラシ does not change.
                what += f'<div class="gloss">{esc(r["gloss"])}</div>'
            elif curatable:
                # Asking costs a model call, so it belongs to the curator.
                what += (f'<button class="ask" onclick="gloss(this,\''
                         f'{esc(r.get("key"))}\')" title="What does this mean?">'
                         f'what is this?</button>')
            extra = (f'<code>{esc(r.get("got"))}</code> at {esc(r.get("score"))}'
                     if r.get("got") else "nothing found")
        act = ""
        if curatable and kind in ("miss", "weak"):
            # two ways off the list, and they mean different things: the cause is fixed, or the word is
            # outside what the specification covers
            act = (f'<td class="act"><button class="btn undo" title="The cause is fixed: remove the row. '
                   f'It comes back from zero if it fails again." '
                   f'onclick="curate(this,\'{esc(r.get("key"))}\',0,1)">Solved</button> '
                   f'<button class="btn" title="Outside the specification: set aside, still counted." '
                   f'onclick="curate(this,\'{esc(r.get("key"))}\')">Out of scope</button></td>')
        elif curatable and kind == "ignored":
            act = (f'<td class="act"><button class="btn undo" '
                   f'onclick="curate(this,\'{esc(r.get("key"))}\',1)">Restore</button></td>')
        elif curatable:
            act = "<td class=\"act\"></td>"
        if kind == "colour":
            lg = ""
        else:
            # Decided at render time, not read from store: the key IS the
            # phrase, so history gets a language too, and a row improves by
            # itself the moment the vocabulary learns the word.
            tag, sure = _language_of(r, settled)
            lg = (f'<span class="lang{" sure" if sure else ""}">'
                  f'{esc(tag if sure else tag + "?")}</span>'
                  if tag else '<span style="color:#c9c4b8">—</span>')
        lgcell = "" if kind == "colour" else f'<td class="lg">{lg}</td>'
        out.append(f'<tr><td class="n">{esc(r.get("n"))}×</td>{lgcell}<td>{what}</td>'
                   f'<td>{extra}</td><td><code>{esc(r.get("first"))} → {esc(r.get("last"))}</code></td>'
                   f'{act}</tr>')
    head = ('<th>Seen</th>'
            + ("" if kind == "colour" else "<th>Lang</th>")
            + '<th>What was asked</th><th>What came back</th><th>First → last</th>'
            + ("<th></th>" if curatable else ""))
    return f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(out)}</tbody></table>' 


def page_html(snap: dict, curatable: bool = False, settled=None, login: bool = False) -> str:
    t = snap.get("totals") or {}
    off = "" if snap.get("enabled") else (
        '<div class="off">The recorder is switched off on this server — nothing is being '
        'collected. Set <code>PTPGE_LEARNING_FILE</code> to a writable path to enable it.</div>')
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>PTPGE — What the vocabulary is learning</title>
<style>{CSS}</style></head><body>
{FRAME_HEADER}
<div class="wrap">
<div class="eyebrow">PTPGE · Tools · internal</div>
<h1>What the vocabulary is learning</h1>
<p class="sub">Lookups that failed, collected from real requests — ours, the playground's,
anybody's agent. No caller is identified: phrases, scores and counts only.
See also the <a href="/miss-report">miss report</a> and the <a href="/playground">playground</a>.</p>
{off}{"" if curatable else _READONLY}
<div class="cards">
  <div class="card"><b>{t.get('misses', 0)}</b><span>found nothing</span></div>
  <div class="card"><b>{t.get('weak', 0)}</b><span>barely matched</span></div>
  <div class="card"><b>{t.get('colour', 0)}</b><span>colour questions</span></div>
</div>

<h2><span class="tag miss">FOUND NOTHING</span> &nbsp;<span>words the trade uses and the vocabulary does not</span></h2>
{_rows(snap.get('misses') or [], 'miss', curatable, settled)}

<h2><span class="tag weak">BARELY MATCHED</span> &nbsp;<span>an answer came back, but it would lose to the next competing term</span></h2>
{_rows(snap.get('weak') or [], 'weak', curatable, settled)}

<h2><span class="tag q">COLOUR QUESTIONS</span> &nbsp;<span>where a count like 4/1 could not be settled by the template (SD-0071)</span></h2>
{_rows(snap.get('colour') or [], 'colour', curatable)}

{_ignored_block(snap, curatable, settled)}

<p class="note"><b>How to use this.</b> A phrase at the top of the first table is the
vocabulary's most expensive blind spot: people keep asking and keep getting nothing. Add it as
a synonym on the term that should own it, then add it to the Editor's regression list
so it can never come back unnoticed. The colour table says something different — it shows which
products force the shorthand to ask, which is a signal about the templates rather than the words.
<br><br><b>What is not here.</b> Successful lookups are never stored; there is nothing to learn
from them. Neither is anything about who asked — no user, no key, no address, no time of day.
Phrases that look like they carry personal data are discarded rather than counted.</p>
</div>
{_script(curatable, login)}
{FRAME_FOOTER}
</body></html>
"""


def _ignored_block(snap: dict, curatable: bool, settled=None) -> str:
    """Out of scope on purpose — hidden, but still counted.

    Merchandise, apparel, 3D and POS sit outside the 54 product templates by
    decision. Their absence is not a gap, so they should not clutter the list —
    but the hits keep accumulating, so the size of the demand is measured if
    the scope is ever revisited.
    """
    rows = snap.get("ignored") or []
    if not rows:
        return ""
    hits = (snap.get("totals") or {}).get("ignored", 0)
    return (f'<details class="ign"><summary><b>{len(rows)} phrases set aside as out of scope</b>'
            f' — {hits} requests, still counted but not listed above</summary>'
            f'{_rows(rows, "ignored", curatable, settled)}</details>')


def _script(curatable: bool, login: bool = False) -> str:
    """`login`: the curator came in with the dashboard's login — the browser sends it along by itself, so no
    key is asked for and none is kept in the browser."""
    if not curatable:
        return ""
    return _SCRIPT.replace("__LOGIN__", "true" if login else "false")


_SCRIPT = """<script>
const KEY = "ptpge-learning-key";
const LOGIN = __LOGIN__;
function headers() {
  const h = { "Content-Type": "application/json" };
  if (LOGIN) return h;
  const key = askKey();
  if (!key) return null;
  h["X-Learning-Key"] = key;
  return h;
}
function askKey() {
  let key = localStorage.getItem(KEY);
  if (!key) {
    key = prompt("Curation key (stored in this browser only):");
    if (key) localStorage.setItem(KEY, key);
  }
  return key;
}
async function gloss(btn, phrase) {
  const h = headers();
  if (!h) return;
  btn.disabled = true; btn.textContent = "reading…";
  const r = await fetch("/learning/gloss", {
    method: "POST",
    headers: h,
    body: JSON.stringify({ phrase: phrase })
  });
  if (!r.ok) {
    if (r.status === 401) localStorage.removeItem(KEY);
    btn.disabled = false;
    btn.textContent = r.status === 401 ? (LOGIN ? "not allowed" : "wrong key") : "could not read it";
    return;
  }
  const d = await r.json();
  const el = document.createElement("div");
  el.className = "gloss";
  el.textContent = d.gloss || "";
  btn.replaceWith(el);
}
async function curate(btn, phrase, undo, solved) {
  const h = headers();
  if (!h) return;
  btn.disabled = true; btn.textContent = "…";
  const r = await fetch("/learning/curate", {
    method: "POST",
    headers: h,
    body: JSON.stringify({ phrase: phrase, undo: undo ? 1 : 0, solved: solved ? 1 : 0 })
  });
  if (r.status === 401) {
    localStorage.removeItem(KEY);
    btn.disabled = false; btn.textContent = LOGIN ? "Not allowed" : "Wrong key";
    return;
  }
  const row = btn.closest("tr");
  if (row) row.style.display = "none";
}
</script>"""


LOCKED = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>PTPGE — What the vocabulary is learning</title>
<style>__CSS__</style></head><body>
__FRAME_HEADER__
<div class="door">
<div class="eyebrow">PTPGE · Tools · internal</div>
<h1>__TITLE__</h1>
<p>__BODY__</p>
__FORM__
</div>
__FRAME_FOOTER__
</body></html>""".replace("__CSS__", CSS).replace("__FRAME_HEADER__", FRAME_HEADER).replace("__FRAME_FOOTER__", FRAME_FOOTER)


def locked_html(unconfigured: bool = False, login: bool = False, key: bool = True) -> str:
    """Shown instead of the data when neither a valid login nor a valid key is presented.

    Nothing about the vocabulary's weaknesses is served here — the page is a
    door, not a preview. `login`: the dashboard's login opens it (the browser has
    already asked); `key`: a key opens it too.
    """
    if unconfigured:
        return (LOCKED.replace("__TITLE__", "Not available")
                      .replace("__BODY__", "This server does not keep a learning record.")
                      .replace("__FORM__", ""))
    form = ('<form method="get"><input name="key" type="password" autofocus '
            'placeholder="Key" autocomplete="off"><button>Open</button></form>') if key else ""
    body = "What the vocabulary is learning is an internal record. "
    if login:
        body += ("It opens with the user name and password of the dashboard: reload the page and the browser asks for them."
                 + (" A key opens it too." if key else ""))
    else:
        body += "Enter the key to open it."
    return LOCKED.replace("__TITLE__", "Locked").replace("__BODY__", body).replace("__FORM__", form)
