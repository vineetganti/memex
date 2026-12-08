// Sign in, with the email and password of the one user made in the Supabase dashboard (sign-ups are off, so no one else
// can make an account). No email is sent: Supabase's built-in mail cannot send codes without your own SMTP server.
// Shown by app/_layout.tsx whenever no one is signed in; the session is then kept on the phone.
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { Txt } from "@/components/Txt";
import { configured, supabase } from "@/lib/supabase";
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE } from "@/theme/type";

export default function SignIn() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signIn() {
    setBusy(true);
    setError(null);
    const { error: failed } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
    setBusy(false);
    if (failed) setError(failed.message === "Invalid login credentials" ? "That email and password don't match." : failed.message);
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.paper }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.page, { paddingTop: insets.top + SPACE.xxl, paddingBottom: insets.bottom + SPACE.xl }]}
      >
        <Txt variant="screenTitle" color="strong" accessibilityRole="header">Memex</Txt>
        <Txt color="muted">Ten articles a day, picked from how you read.</Txt>
        {configured ? (
          <>
            <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email"
              keyboardType="email-address" textContentType="username" returnKeyType="next" />
            <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password"
              textContentType="password" returnKeyType="go" onSubmitEditing={signIn} />
            {error ? <Txt color="risk" accessibilityLiveRegion="polite">{error}</Txt> : null}
            <Button title={busy ? "Signing in…" : "Sign in"} onPress={busy ? () => {} : signIn} />
          </>
        ) : (
          <Txt color="risk">
            The app has no Supabase settings yet. Fill in EXPO_PUBLIC_SUPABASE_URL and EXPO_PUBLIC_SUPABASE_KEY in app/.env,
            then restart with npx expo start --clear.
          </Txt>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  page: { paddingHorizontal: SPACE.l, gap: SPACE.l },
});
