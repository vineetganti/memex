// Memex view: the article laid out in the app's colours instead of the site's own design. The Reader (app/read/[id].tsx)
// still loads the original page from the publisher, so its images and the visit stay theirs; then this script, put
// into that page, finds the article with Mozilla's Readability (readability.vendored.ts) and replaces the page with it,
// credited to the site, on this phone only. Nothing is sent anywhere and nothing is stored. When Readability finds
// less than MIN_CHARS of text (a teaser, a login wall, a page of code or charts it cannot handle), the original stays.
// On or off is remembered per site; new sites start on. The Aa button in the Reader switches between the two.
import AsyncStorage from "@react-native-async-storage/async-storage";

import type { Tokens } from "@/theme/schemes";

import { READABILITY_SOURCE } from "./readability.vendored";

const KEY = "memex.readerView"; // {host: boolean}
export const MIN_CHARS = 800; // the pipeline's own floor for a real article page

type Prefs = Record<string, boolean>;

async function prefs(): Promise<Prefs> {
  try {
    return JSON.parse((await AsyncStorage.getItem(KEY)) ?? "{}") as Prefs;
  } catch {
    return {};
  }
}

/** Whether Memex view is on for this site (on unless it was switched off there). */
export async function readerViewFor(host: string): Promise<boolean> {
  return (await prefs())[host] ?? true;
}

export async function setReaderViewFor(host: string, on: boolean): Promise<void> {
  const all = await prefs();
  all[host] = on;
  await AsyncStorage.setItem(KEY, JSON.stringify(all)).catch(() => {});
}

export type ReaderPage = {
  title: string; // the card's title (Readability's often carries the site's name too)
  site: string; // the source's name
  host: string;
  colors: Tokens;
  dark: boolean;
};

function css(c: Tokens, dark: boolean): string {
  return `:root{color-scheme:${dark ? "dark" : "light"}}
html{background:${c.paper};-webkit-text-size-adjust:100%}
body{margin:0;background:${c.paper};color:${c.ink};font:19px/1.6 -apple-system,system-ui,sans-serif;overflow-wrap:break-word}
main{max-width:40rem;margin:0 auto;padding:20px 20px 56px}
.mx-site{font:13px/1.4 ui-monospace,Menlo,monospace;color:${c.muted};text-transform:uppercase;letter-spacing:.04em}
.mx-title{color:${c.strong};font-size:28px;line-height:1.2;margin:8px 0}
.mx-by{color:${c.muted};font-size:15px;margin:0 0 24px}
h1,h2,h3,h4,h5{color:${c.strong};line-height:1.25}
a{color:${c.accent}}
img,video,iframe,svg,canvas{max-width:100%;height:auto}
figure{margin:24px 0}
figcaption{color:${c.muted};font-size:15px}
pre{overflow-x:auto;background:${c.card};border:1px solid ${c.rule};border-radius:8px;padding:12px;font-size:15px;line-height:1.45}
code{font-family:ui-monospace,Menlo,monospace;font-size:.88em}
blockquote{margin:16px 0;padding-left:16px;border-left:3px solid ${c.accent};color:${c.ink}}
table{display:block;overflow-x:auto;border-collapse:collapse;font-size:16px}
td,th{border:1px solid ${c.rule};padding:6px 8px}
hr{border:0;border-top:1px solid ${c.rule}}
.mx-foot{margin-top:40px;padding-top:16px;border-top:1px solid ${c.rule};color:${c.muted};font-size:14px;line-height:1.5}`;
}

/** The script for the article's page: lays it out in Memex view and posts {reader: "on"}, or leaves it and posts
 * {reader: "none"}. `track` is the Reader's tracking script, run again on the new page (time and depth keep working,
 * and depth now measures the article itself, not the comments and footers around it). */
export function readerScript(page: ReaderPage, track: string): string {
  const settings = JSON.stringify({ title: page.title, site: page.site, host: page.host, css: css(page.colors, page.dark), min: MIN_CHARS });
  return `(function () {
  if (window.__memexReader) return;
  function send(m) { try { window.ReactNativeWebView.postMessage(JSON.stringify(m)); } catch (e) {} }
  var s = ${settings};
  function esc(t) { return String(t || '').replace(/[&<>"']/g, function (ch) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]; }); }
  try {
    ${READABILITY_SOURCE}
    var art = new Readability(document.cloneNode(true), { charThreshold: 500 }).parse();
    var text = art && art.textContent ? art.textContent.replace(/\\s+/g, ' ').trim() : '';
    if (!art || text.length < s.min) { send({ reader: 'none' }); return; }
    var box = document.createElement('div');
    box.innerHTML = art.content;
    box.querySelectorAll('script, style, link, noscript, form, button, input, select, textarea, object, embed')
      .forEach(function (n) { n.remove(); });
    box.querySelectorAll('*').forEach(function (el) {
      Array.prototype.slice.call(el.attributes).forEach(function (a) {
        var n = a.name.toLowerCase();
        if (n.indexOf('on') === 0 || n === 'style' || n === 'class' || n === 'id' || n === 'srcdoc'
          || ((n === 'href' || n === 'src') && /^\\s*javascript:/i.test(a.value))) el.removeAttribute(a.name);
      });
    });
    var when = art.publishedTime ? new Date(art.publishedTime) : null;
    var date = when && !isNaN(when) ? when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '';
    var by = [art.byline, date].filter(Boolean).map(esc).join(' · ');
    var html = '<!doctype html><html><head><meta charset="utf-8">'
      + '<meta name="viewport" content="width=device-width, initial-scale=1"><style>' + s.css + '</style>'
      + '<title>' + esc(s.title) + '</title></head><body><main>'
      + '<div class="mx-site">' + esc(s.site) + '</div><h1 class="mx-title">' + esc(s.title) + '</h1>'
      + (by ? '<p class="mx-by">' + by + '</p>' : '')
      + box.innerHTML
      + '<p class="mx-foot">Text and images from ' + esc(s.site) + ' (' + esc(s.host) + '). Memex view lays the page out'
      + ' on this phone; the Aa button shows the original.</p></main></body></html>';
    window.__memexReader = true;
    document.open(); document.write(html); document.close();
    window.scrollTo(0, 0);
    window.__memex = false;
    ${track}
    send({ reader: 'on' });
  } catch (e) {
    send({ reader: 'none' });
  }
})(); true;`;
}
