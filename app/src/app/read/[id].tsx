// The Reader: the original page in a WebView, with a toolbar (back, progress, save, share, open in Safari). It records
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
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE, TAP } from "@/theme/type";

const IDLE_MS = 45_000; // no scroll or touch for this long: the time stops
const RECORD_EVERY_MS = 10_000;
const END_DEPTH = 0.8;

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
type WebViewHandle = { goBack: () => void };
const WebView = RNWebView as unknown as React.ComponentType<IOSWebViewProps & { ref?: React.Ref<WebViewHandle> }>;

function samePage(a: string, b: string): boolean {
  return a.split("#")[0] === b.split("#")[0];
}

export default function Reader() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const articleId = Number(id);
  const [item, setItem] = useState<Item | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [depth, setDepth] = useState(0);
  const [saved, setSavedState] = useState(false);
  const [away, setAway] = useState(false);
  const [offlineHtml, setOfflineHtml] = useState<string | null>(null);
  const web = useRef<WebViewHandle>(null);

  const reading = useRef({ id: newId(), opened_at: new Date().toISOString(), active_ms: 0, max_depth: 0, saved: false, shared: false });
  const lastActivity = useRef(Date.now());
  const active = useRef(AppState.currentState === "active");
  const onArticle = useRef(true);
  const articleUrl = useRef<string | null>(null);

  useEffect(() => {
    loadArticle(articleId).then((a) => { setItem(a); setSavedState(!!a.saved); }).catch((e) => setFailed(String(e?.message ?? e)));
  }, [articleId]);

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
    let m: { a?: number; d?: number };
    try {
      m = JSON.parse(e.nativeEvent.data);
    } catch {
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
    setAway(!onArticle.current);
  }

  async function onLoadError(description: string) {
    const html = offlineHtml === null ? await keptPage(articleId) : null;
    if (html) {
      articleUrl.current = null; // the kept copy is the article's page now
      setOfflineHtml(html);
    } else {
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

      {away ? (
        <View style={[styles.away, { backgroundColor: colors.accentTint }]}>
          <Txt variant="summary" style={styles.fill}>Away from the article: time and progress are paused.</Txt>
          <Button kind="plain" title="Back to it" onPress={() => web.current?.goBack()} />
        </View>
      ) : null}

      {failed ? (
        <View style={styles.message}><Txt color="risk">{failed}</Txt></View>
      ) : item ? (
        <WebView
          ref={web}
          style={styles.fill}
          source={offlineHtml ? { html: offlineHtml, baseUrl: item.url } : { uri: item.url }}
          originWhitelist={["https://*"]}
          injectedJavaScript={TRACK}
          onMessage={onMessage}
          onNavigationStateChange={onNavigation}
          allowsBackForwardNavigationGestures
          webviewDebuggingEnabled={__DEV__}
          startInLoadingState
          renderLoading={() => <ActivityIndicator style={styles.loading} color={colors.muted} />}
          onError={(e) => onLoadError(e.nativeEvent.description)}
        />
      ) : (
        <ActivityIndicator style={styles.loading} color={colors.muted} />
      )}

      <View style={[styles.bottom, { paddingBottom: insets.bottom, backgroundColor: colors.card, borderColor: colors.rule }]}>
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
});
