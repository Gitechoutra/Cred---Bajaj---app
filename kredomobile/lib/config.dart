/// Settings that differ between a test build and the published app.
library;

const appVersion = '1.0.0';

/// Where Kredo runs. A test build points at a computer on the same Wi-Fi (it can be changed on the "Can't reach Kredo"
/// screen). The published app must use the live https address:
///   flutter build apk --dart-define=KREDO_SERVER=https://your-domain --dart-define=KREDO_TEST_CERT=
const defaultServer = String.fromEnvironment('KREDO_SERVER', defaultValue: 'https://192.168.29.148:8443');

/// The test computer's certificate authority. Must be empty in the published app.
const testCertificate = String.fromEnvironment('KREDO_TEST_CERT', defaultValue: 'assets/kredo_test_ca.pem');

/// Test builds only: lets a tester type the computer's address.
const canChangeServer = testCertificate != '';
