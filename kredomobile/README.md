# Kredo for Android

The Kredo customer app, written in Flutter. It uses the same server and database as the website, so an account made in one
works in the other. The admin and support consoles are only on the website.

## Test on a phone
1. Double-click `start-for-phone.cmd` and leave the window open. It prints an address such as `https://192.168.1.5:8443`.
2. Put the phone on the same Wi-Fi, install the APK and open Kredo.
3. If it says "Can't reach Kredo", type the printed address and tap **Try again**.

The computer must be on, with MySQL running.

## Build the APK
Needs Flutter 3.50, JDK 17 and the Android SDK (platform 36). On Windows, build from a short folder path outside OneDrive.

    node phone-server/server.mjs      # first time only: makes the test certificate; stop it once it prints an address
    copy phone-server\certs\ca.pem assets\kredo_test_ca.pem
    flutter build apk --release --target-platform android-arm64,android-arm

The app is written to `build/app/outputs/flutter-apk/app-release.apk`. It trusts only a server whose certificate came from
your own `certs/ca.pem`. The certificates are not in Git; keep `ca.key` on your computer.

## Check the code
    flutter analyze
    flutter test

`test/screens_test.dart` opens every screen with real server answers. After changing the backend, record them again with
`test/record_server.py` (the command is at the top of that file).

## Before publishing
- Use the live https address and drop the test certificate:
  `flutter build appbundle --dart-define=KREDO_SERVER=https://your-domain --dart-define=KREDO_TEST_CERT=`
- Remove `assets/kredo_test_ca.pem` from `pubspec.yaml`.
- Set `ALLOW_SCREENSHOTS` to `false` in `android/app/build.gradle.kts`.
- Sign with your own key. Test builds use the public debug key, which Google Play refuses.
- Set `WEBAUTHN_APP_ORIGIN` in `backend/.env` to match the app's id if you change `com.kredo.app`.
