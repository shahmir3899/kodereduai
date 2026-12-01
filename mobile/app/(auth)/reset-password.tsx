import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, KeyboardAvoidingView, Platform, ScrollView, TouchableOpacity } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { authApi } from '../../services/api';
import { resetErrorMessage, resetLinkFromParams, resetPasswordProblem } from '../../services/passwordReset';
import Input from '../../components/ui/Input';
import Button from '../../components/ui/Button';
import Icon from '../../components/ui/Icon';
import Spinner from '../../components/ui/Spinner';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

type Stage = 'checking' | 'bad' | 'form' | 'done';

// Opened by the email's reset link (Android App Links) or from "Paste the link" on Forgot password.
// The URL path matches the web's /reset-password, so the same link works in the app and the browser.
export default function ResetPasswordScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ uid?: string; token?: string }>();
  const link = resetLinkFromParams(params);
  const [stage, setStage] = useState<Stage>(link ? 'checking' : 'bad');
  const [badMessage, setBadMessage] = useState('This link is not complete. Ask for a new one.');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [show, setShow] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  // Check the link first, so an old one says so before anyone types a new password.
  useEffect(() => {
    if (!link) return;
    let alive = true;
    authApi.validateResetToken(link.uid, link.token).then(
      () => alive && setStage('form'),
      (e) => {
        if (!alive) return;
        const r = resetErrorMessage(e);
        // An old link stops here; a dropped connection still lets them try (the save checks again).
        if (r.expired) { setBadMessage(r.message); setStage('bad'); } else { setError(r.message); setStage('form'); }
      },
    );
    return () => { alive = false; };
  }, [link?.uid, link?.token]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async () => {
    if (!link) return;
    const problem = resetPasswordProblem(password, confirm);
    if (problem) return setError(problem);
    setError('');
    setSaving(true);
    try {
      await authApi.confirmPasswordReset({ uid: link.uid, token: link.token, new_password: password, confirm_password: confirm });
      setStage('done');
    } catch (e) {
      const r = resetErrorMessage(e);
      if (r.expired) { setBadMessage(r.message); setStage('bad'); } else setError(r.message);
    } finally {
      setSaving(false);
    }
  };

  const toLogin = () => router.replace('/');
  const eye = <Icon name={show ? 'eye-off-outline' : 'eye-outline'} size={22} color={Colors.textSecondary} />;

  return (
    <KeyboardAvoidingView style={styles.container} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
      <ScrollView contentContainerStyle={styles.scrollContent} keyboardShouldPersistTaps="handled">
        <View style={styles.form}>
          {stage === 'checking' ? <Spinner message="Checking the link..." /> : null}
          {stage === 'bad' ? (
            <>
              <Text style={styles.title}>Link not valid</Text>
              <Text style={styles.body}>{badMessage}</Text>
              <Button title="Send a new link" onPress={() => router.replace('/(auth)/forgot-password')} fullWidth size="lg" />
              <TouchableOpacity accessibilityRole="button" onPress={toLogin} style={styles.backLink}>
                <Text style={styles.backText}>Back to sign in</Text>
              </TouchableOpacity>
            </>
          ) : null}
          {stage === 'form' ? (
            <>
              <Text style={styles.title}>Choose a new password</Text>
              <Text style={styles.body}>At least 8 characters. You will sign in with it on the app and the website.</Text>
              <Input label="New password" value={password} onChangeText={setPassword} secureTextEntry={!show} autoCapitalize="none" autoCorrect={false}
                rightIcon={eye} rightIconLabel={show ? 'Hide password' : 'Show password'} onRightIconPress={() => setShow(!show)} />
              <Input label="Confirm new password" value={confirm} onChangeText={setConfirm} secureTextEntry={!show} autoCapitalize="none" autoCorrect={false}
                returnKeyType="done" onSubmitEditing={submit} error={error || undefined} />
              <Button title="Set new password" onPress={submit} loading={saving} disabled={saving} fullWidth size="lg" />
            </>
          ) : null}
          {stage === 'done' ? (
            <>
              <Text style={styles.title}>Password changed</Text>
              <Text style={styles.body}>Sign in with your new password.</Text>
              <Button title="Sign in" onPress={toLogin} fullWidth size="lg" />
            </>
          ) : null}
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  scrollContent: { flexGrow: 1, justifyContent: 'center', padding: Spacing.xxl },
  form: {
    backgroundColor: Colors.surface, borderRadius: BorderRadius.lg, padding: Spacing.xxl,
    shadowColor: Colors.shadow, shadowOffset: { width: 0, height: 2 }, shadowOpacity: 0.08, shadowRadius: 8, elevation: 3,
  },
  title: { fontSize: FontSize.xl, fontWeight: '700', color: Colors.text, marginBottom: Spacing.sm },
  body: { fontSize: FontSize.sm, color: Colors.textSecondary, marginBottom: Spacing.xl },
  backLink: { marginTop: Spacing.lg, alignItems: 'center' },
  backText: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600' },
});
