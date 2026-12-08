// Aura is on in every build; the server still decides per school and per role through /capabilities/.
// On is the default in code, not a build value: Metro reuses cached code when only an EXPO_PUBLIC_ value
// changes, which is how the 2026-12-01 APK shipped with Aura off. EXPO_PUBLIC_ASSISTANT_ENABLED=false
// (with Metro's cache cleared) turns a single build off.
export function assistantEnabled(): boolean {
  return String(process.env.EXPO_PUBLIC_ASSISTANT_ENABLED ?? 'true').toLowerCase() !== 'false';
}
