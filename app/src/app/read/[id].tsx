// The Reader: the article in a WebView, with a toolbar (back, progress, Memex view, save, share, open in Safari).
// Memex view (lib/readerView.ts) lays the original page out in the app's colours once it has loaded; Aa switches
// between it and the original, and the choice is kept per site. It records
// one reading (a row in reads, sent by lib/events.ts): active time, which pauses after 45 s without a scroll or a touch,
// while the app is in the background and while a link has taken you off the article; and the furthest point reached on
// the article's own page. The script put into the page reports only scroll position and touches, never its content.
// Safari View Controller is not used because it hides scroll and time from the app. When the page cannot load (offline),
// the copy kept by lib/offline.ts opens instead, and the reading is recorded the same way.
import Ionicons from "@expo/vector-icons/Ionicons";
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Alert, AppState, Linking, Pressable, Share, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { WebView as RNWebView, type WebViewMessageEvent, type WebViewNavigation } from "react-native-webview";
import type { IOSWebViewProps } from "react-native-webview/lib/WebViewTypes";

import { Button } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { type Item, loadArticle, setSaved } from "@/lib/data";
import { flush, newId, noteDepth, record } from "@/lib/events";
import { keptPage } from "@/lib/offline";
import { readerScript, readerViewFor, setReaderViewFor } from "@/lib/readerView";
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE, TAP } from "@/theme/type";

const IDLE_MS = 45_000; // no scroll or touch for this long: the time stops
const RECORD_EVERY_MS = 10_000;
const END_DEPTH = 0.8;
const VEIL_MS = 6_000; // the longest the page stays covered while Memex view is tried
const NOTE_MS = 5_000;

// Put into the article's page: posts {a: 1} on a scroll or a touch (activity) and {d: 0..1} for how far down the page
// the bottom of the screen is. Pages that scroll inside an element are measured on that element.
const TRACK = `(function () {
  if (window.__memex) return; window.__memex = true;
  function send(m) { try { window.ReactNativeWebView.postMessage(JSON.stringify(m)); } catch (e) {} }
  function pageDepth() {
    var d = document.documentElement, b = document.body;
    var h = Math.max(d.scrollHeight, b ? b.scrollHeight : 0);
    return h > 0 ? Math.min(1, (window.scrollY + window.innerHeight) / h) : 0;
  }
  var lastScroll = 0, lastTouch = 0;
  document.addEventListener('scroll', function (e) {
    var now = Date.now(); if (now - lastScroll < 400) return; lastScroll = now;
    var d = pageDepth(), t = e && e.target;
    if (t && t.nodeType === 1 && t.scrollHeight > window.innerHeight * 1.5) {
      d = Math.max(d, Math.min(1, (t.scrollTop + t.clientHeight) / t.scrollHeight));
    }
    send({ a: 1, d: d });
  }, { capture: true, passive: true });
  window.addEventListener('touchstart', function () {
    var now = Date.now(); if (now - lastTouch < 1000) return; lastTouch = now; send({ a: 1 });
  }, { passive: true });
  send({ d: pageDepth() });
})(); true;`;

// react-native-webview 14's own typings intersect the iOS, Android and Windows props, which TypeScript 6 reduces to
// never; iOS is what this app targets, so it is typed with the iOS props.
type WebViewHandle = { goBack: () => void; injectJavaScript: (script: string) => void };
const WebView = RNWebView as unknown as React.ComponentType<IOSWebViewProps & { ref?: React.Ref<WebViewHandle> }>;

function samePage(a: string, b: string): boolean {
  return a.split("#")[0] === b.split("#")[0];
}

export default function Reader() {
  const { colors, dark } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const articleId = Number(id);
  const [item, setItem] = useState<Item | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [depth, setDepth] = useState(0);
  const [saved, setSavedState] = useState(false);
  const [away, setAway] = useState(false);
  const [offlineHtml, setOfflineHtml] = useState<string | null>(null);
  const [view, setView] = useState<"original" | "memex">("original");
  const [veil, setVeil] = useState(true); // covers the original page while Memex view is tried, so it does not flash
  const [note, setNote] = useState<string | null>(null);
  const [pageKey, setPageKey] = useState(0); // a new key loads the original again
  const web = useRef<WebViewHandle>(null);
  const wantMemex = useRef<boolean | null>(null); // null until the site's choice is read
  const loaded = useRef(false);
  const tried = useRef(false);

  const reading = useRef({ id: newId(), opened_at: new Date().toISOString(), active_ms: 0, max_depth: 0, saved: false, shared: false });
  const lastActivity = useRef(Date.now());
  const active = useRef(AppState.currentState === "active");
  const onArticle = useRef(true);
  const articleUrl = useRef<string | null>(null);

  useEffect(() => {
    loadArticle(articleId).then((a) => { setItem(a); setSavedState(!!a.saved); }).catch((e) => setFailed(String(e?.message ?? e)));
  }, [articleId]);

  useEffect(() => {
    if (!item) return;
    let gone = false;
    readerViewFor(item.host).then((on) => {
      if (gone) return;
      wantMemex.current = on;
      if (on) tryMemex();
      else setVeil(false);
    });
    const timer = setTimeout(() => setVeil(false), VEIL_MS);
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [item]); // the site's choice is read once per article; tryMemex reads refs

  useEffect(() => {
    if (!note) return;
    const timer = setTimeout(() => setNote(null), NOTE_MS);
    return () => clearTimeout(timer);
  }, [note]);

  /** Lay the loaded article page out in Memex view, once per load, if the site's choice is on. */
  function tryMemex(here = onArticle.current) {
    if (!item || !wantMemex.current || !loaded.current || tried.current || !here) return;
    tried.current = true;
    web.current?.injectJavaScript(readerScript({ title: item.title, site: item.source, host: item.host, colors, dark }, TRACK));
  }

  function onLoadEnd(e: { nativeEvent: { url: string } }) {
    // decided by the URL that loaded, not by onNavigation, which may come before or after this
    const here = articleUrl.current === null || samePage(e.nativeEvent.url, articleUrl.current);
    if (!here) return;
    loaded.current = true;
    if (wantMemex.current === false) setVeil(false);
    tryMemex(here);
  }

  async function toggleView() {
    if (!item) return;
    const on = view !== "memex";
    wantMemex.current = on;
    setReaderViewFor(item.host, on);
    setNote(null);
    if (on) {
      tried.current = false;
      setVeil(true);
      setTimeout(() => setVeil(false), VEIL_MS);
      if (away) {
        loaded.current = false; // Memex view is for the article itself: it is laid out when the article loads again
        web.current?.goBack();
      } else tryMemex();
    } else {
      loaded.current = false;
      tried.current = false;
      setView("original");
      setPageKey((k) => k + 1); // load the original page again
    }
  }

  useEffect(() => {
    const row = (closed: boolean) => ({ article_id: articleId, ...reading.current, ...(closed ? { closed_at: new Date().toISOString() } : {}) });
    const tick = setInterval(() => {
      if (active.current && onArticle.current && Date.now() - lastActivity.current < IDLE_MS) reading.current.active_ms += 1000;
    }, 1000);
    const save = setInterval(() => record("reads", row(false)), RECORD_EVERY_MS);
    const appState = AppState.addEventListener("change", (state) => {
      active.current = state === "active";
      if (active.current) lastActivity.current = Date.now(); // coming back to the app is a touch
      else {
        record("reads", row(false));
        flush();
      }
    });
    return () => {
      clearInterval(tick);
      clearInterval(save);
      appState.remove();
      record("reads", row(true));
      flush();
    };
  }, [articleId]);

  function onMessage(e: WebViewMessageEvent) {
    let m: { a?: number; d?: number; reader?: "on" | "none" };
    try {
      m = JSON.parse(e.nativeEvent.data);
    } catch {
      return;
    }
    if (m.reader) {
      setVeil(false);
      setView(m.reader === "on" ? "memex" : "original");
      if (m.reader === "none") setNote("Memex view cannot lay out this page, so this is the original.");
      return;
    }
    if (m.a) lastActivity.current = Date.now();
    if (typeof m.d === "number" && onArticle.current && m.d > reading.current.max_depth) {
      reading.current.max_depth = Math.min(1, Math.max(0, m.d));
      noteDepth(articleId, reading.current.max_depth);
      setDepth(reading.current.max_depth);
    }
  }

  function onNavigation(nav: WebViewNavigation) {
    if (nav.loading) return;
    if (articleUrl.current === null) articleUrl.current = nav.url; // after any redirects: the article's own page
    onArticle.current = samePage(nav.url, articleUrl.current);
    if (!onArticle.current) {
      loaded.current = false; // coming back may load the original again: Memex view is tried again then
      tried.current = false;
    }
    setAway(!onArticle.current);
  }

  async function onLoadError(description: string) {
    const html = offlineHtml === null ? await keptPage(articleId) : null;
    if (html) {
      articleUrl.current = null; // the kept copy is the article's page now
      loaded.current = false;
      tried.current = false;
      setOfflineHtml(html);
    } else {
      setVeil(false);
      setFailed(`The page did not load (${description}). Try Safari.`);
    }
  }

  async function toggleSave() {
    const next = !saved;
    setSavedState(next);
    if (next) reading.current.saved = true;
    try {
      await setSaved(articleId, next);
    } catch (err) {
      setSavedState(!next);
      Alert.alert("Could not save", err instanceof Error ? err.message : undefined);
    }
  }

  async function share() {
    if (!item) return;
    const result = await Share.share({ message: `${item.title} ${item.url}`, url: item.url });
    if (result.action === Share.sharedAction) reading.current.shared = true;
  }

  const progress = Math.min(1, depth / END_DEPTH);
  const tool = (icon: React.ComponentProps<typeof Ionicons>["name"], label: string, onPress: () => void) => (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={styles.tool} hitSlop={4}>
      <Ionicons name={icon} size={24} color={colors.accent} />
    </Pressable>
  );

  return (
    <View style={[styles.fill, { backgroundColor: colors.paper }]}>
      <View style={[styles.top, { paddingTop: insets.top, backgroundColor: colors.card, borderColor: colors.rule }]}>
        <View style={styles.topRow}>
          {tool("chevron-back", "Back", () => router.back())}
          <Txt variant="meta" color="muted" numberOfLines={1} style={styles.fill}>{item ? `${item.source} · ${item.host}` : ""}</Txt>
          <Txt variant="meta" color="muted" accessibilityLabel={`${Math.round(progress * 100)} percent read`}>
            {Math.round(progress * 100)}%
          </Txt>
        </View>
        <View style={[styles.track, { backgroundColor: colors.rule }]}>
          <View style={[styles.track, { backgroundColor: colors.accent, width: `${Math.round(progress * 100)}%` }]} />
        </View>
      </View>

      {offlineHtml ? (
        <View style={[styles.away, { backgroundColor: colors.accentTint }]}>
          <Txt variant="summary" style={styles.fill}>Offline copy, kept on this phone. Images may be missing.</Txt>
        </View>
      ) : null}

      {note ? (
        <View style={[styles.away, { backgroundColor: colors.accentTint }]} accessibilityLiveRegion="polite">
          <Txt variant="summary" style={styles.fill}>{note}</Txt>
        </View>
      ) : null}

      {away ? (
        <View style={[styles.away, { backgroundColor: colors.accentTint }]}>
          <Txt variant="summary" style={styles.fill}>Away from the article: time and progress are paused.</Txt>
          <Button kind="plain" title="Back to it" onPress={() => web.current?.goBack()} />
        </View>
      ) : null}

      {failed ? (
        <View style={styles.message}><Txt color="risk">{failed}</Txt></View>
      ) : item ? (
        <View style={styles.fill}>
        <WebView
          key={pageKey}
          ref={web}
          style={styles.fill}
          source={offlineHtml ? { html: offlineHtml, baseUrl: item.url } : { uri: item.url }}
          originWhitelist={["https://*"]}
          injectedJavaScript={TRACK}
          onMessage={onMessage}
          onNavigationStateChange={onNavigation}
          onLoadEnd={onLoadEnd}
          allowsBackForwardNavigationGestures
          webviewDebuggingEnabled={__DEV__}
          startInLoadingState
          renderLoading={() => <ActivityIndicator style={styles.loading} color={colors.muted} />}
          onError={(e) => onLoadError(e.nativeEvent.description)}
        />
        {veil ? (
          <View style={[StyleSheet.absoluteFill, styles.veil, { backgroundColor: colors.paper }]}>
            <ActivityIndicator color={colors.muted} />
          </View>
        ) : null}
        </View>
      ) : (
        <ActivityIndicator style={styles.loading} color={colors.muted} />
      )}

      <View style={[styles.bottom, { paddingBottom: insets.bottom, backgroundColor: colors.card, borderColor: colors.rule }]}>
        {tool(view === "memex" ? "text" : "text-outline", view === "memex" ? "Show the original page" : "Show in Memex view", toggleView)}
        {tool(saved ? "bookmark" : "bookmark-outline", saved ? "Remove from Saved" : "Save", toggleSave)}
        {tool("share-outline", "Share", share)}
        {tool("compass-outline", "Open in Safari", () => item && Linking.openURL(item.url))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  top: { borderBottomWidth: StyleSheet.hairlineWidth },
  topRow: { flexDirection: "row", alignItems: "center", gap: SPACE.s, paddingRight: SPACE.l },
  track: { height: 3 },
  tool: { width: TAP, height: TAP, alignItems: "center", justifyContent: "center" },
  bottom: { flexDirection: "row", justifyContent: "space-around", borderTopWidth: StyleSheet.hairlineWidth },
  away: { flexDirection: "row", alignItems: "center", paddingHorizontal: SPACE.l, gap: SPACE.s },
  message: { padding: SPACE.l },
  loading: { flex: 1 },
  veil: { alignItems: "center", justifyContent: "center" },
});
