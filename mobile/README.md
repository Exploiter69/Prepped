# Prepped Android Wrapper (Capacitor)

Wrap Prepped's mobile-first PWA (including **Hands-Free Walk / Commute Mode** and **Audio-Only Podcast Revision**) into a lightweight Android APK for Play Store or direct campus sideloading.

## Quick Build Steps

```bash
cd mobile
npm init -y
npm install @capacitor/core @capacitor/cli @capacitor/android
npx cap add android
npx cap sync android
npx cap open android
```

### Android Permissions (Add to `android/app/src/main/AndroidManifest.xml`)
- `android.permission.RECORD_AUDIO` — Local microphone capture for Speak & Commute Mode.
- `android.permission.MODIFY_AUDIO_SETTINGS` — Bluetooth earbud tap-to-talk audio focus.
- `android.permission.CAMERA` — Strictly optional, RAM-only Presence Mirror (never stored).
