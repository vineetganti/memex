// Memex view: the script lays a real article page out in the app's colours with credit to the site, escapes what it
// puts in itself, keeps the original when there is too little text, and the vendored Readability is the installed one.
import { readFileSync } from "node:fs";

import { describe, expect, it, jest } from "@jest/globals";
import { JSDOM } from "jsdom";

import { SCHEMES } from "@/theme/schemes";

import { READABILITY_SOURCE, READABILITY_VERSION } from "./readability.vendored";
import { MIN_CHARS, readerScript, readerViewFor, setReaderViewFor } from "./readerView";

jest.mock("@react-native-async-storage/async-storage", () => require("@react-native-async-storage/async-storage/jest/async-storage-mock"));

const page = { title: "Why <b>Postgres</b> \"vacuums\"", site: "Example Blog", host: "blog.example.com", colors: SCHEMES.slate.light, dark: false };
const TRACK = "window.__tracked = (window.__tracked || 0) + 1; true;";
const para = "Postgres keeps old row versions until vacuum removes them, which is why long transactions hold space. ";

type Page = { messages: unknown[]; html: () => string; body: () => string; win: Record<string, unknown> };

/** The article page in a browser-like window, with the script run as the Reader would. */
function run(body: string): Page {
  const dom = new JSDOM(`<!doctype html><html><head><title>x</title></head><body>${body}</body></html>`,
    { url: "https://blog.example.com/post", runScripts: "outside-only" });
  const win = dom.window as unknown as Record<string, unknown> & { eval: (js: string) => unknown };
  const messages: unknown[] = [];
  win.ReactNativeWebView = { postMessage: (m: string) => messages.push(JSON.parse(m)) };
  win.__tracked = 0;
  win.scrollTo = () => {};
  win.eval(readerScript(page, TRACK));
  return { messages, win, html: () => dom.window.document.documentElement.outerHTML, body: () => dom.window.document.body.innerHTML };
}

describe("Memex view", () => {
  it("lays out the article with its credit line and runs the tracker again", () => {
    const article = `<nav>Home · About · Subscribe</nav><article><h1>Vacuum</h1>${`<p>${para.repeat(3)}</p>`.repeat(6)}
      <p><img src="https://blog.example.com/a.png" onerror="window.__evil = 1"><a href="javascript:alert(1)">x</a></p></article>
      <footer>Comments (42)</footer><script>window.__pageScript = 1</script>`;
    const { messages, html: outer, win } = run(article);
    expect(messages).toContainEqual({ reader: "on" });
    const html = outer();
    expect(html).toContain("Postgres keeps old row versions");
    expect(html).toContain("Text and images from Example Blog (blog.example.com)");
    expect(html).toContain("<h1 class=\"mx-title\">Why &lt;b&gt;Postgres&lt;/b&gt;"); // the title is text, not markup
    expect(html).not.toContain("onerror");
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("Subscribe");
    expect(html).toContain(SCHEMES.slate.light.paper);
    expect(win.__tracked).toBe(1);
    expect(win.__evil).toBeUndefined();
  });

  it("keeps the original page when there is too little text", () => {
    const { messages, body, win } = run(`<article><p>${"Subscribe to keep reading. ".repeat(5)}</p></article>`);
    expect("Subscribe to keep reading. ".repeat(5).length).toBeLessThan(MIN_CHARS);
    expect(messages).toEqual([{ reader: "none" }]);
    expect(body()).toContain("Subscribe to keep reading.");
    expect(win.__tracked).toBe(0);
  });

  it("uses the installed Readability (npm run vendor-readability after an update)", () => {
    const installed = require("@mozilla/readability/package.json").version;
    const source = readFileSync(require.resolve("@mozilla/readability/Readability.js"), "utf8").replace(/\r\n/g, "\n");
    expect(READABILITY_VERSION).toBe(installed);
    expect(READABILITY_SOURCE).toBe(source);
  });

  it("remembers the choice per site, on for new sites", async () => {
    expect(await readerViewFor("a.example")).toBe(true);
    await setReaderViewFor("a.example", false);
    expect(await readerViewFor("a.example")).toBe(false);
    expect(await readerViewFor("b.example")).toBe(true);
  });
});
