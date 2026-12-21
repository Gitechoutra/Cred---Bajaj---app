/// The app's own networking, session and fingerprint code against the real backend with an empty in-memory database.
/// Start test/live_server.py, then: flutter test test/live_test.dart --dart-define=LIVE=http://127.0.0.1:5099
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kredo/core/api.dart';
import 'package:kredo/core/bills.dart' show Json;
import 'package:kredo/core/biometric.dart';
import 'package:shared_preferences/shared_preferences.dart';

const live = String.fromEnvironment('LIVE');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('sign up, link a card, set an MPIN, lock, unlock with MPIN and fingerprint, sign out', skip: live.isEmpty ? 'needs test/live_server.py' : false, () async {
    SharedPreferences.setMockInitialValues({'kredo_server': live});
    FlutterSecureStorage.setMockInitialValues({});
    final a = Auth();
    await a.init();
    expect(a.status, AuthStatus.signedOut);

    final http = HttpClient();
    Future<Map> helper(String path, [Object? body]) async {
      final q = await http.postUrl(Uri.parse('$live/_test/$path'));
      q.add(utf8.encode(jsonEncode(body ?? {})));
      return jsonDecode(await (await q.close()).transform(utf8.decoder).join()) as Map;
    }

    // The stand-in for the phone's secure hardware.
    String? keyId;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('kredo/biometric'), (c) async {
      switch (c.method) {
        case 'create':
          keyId = c.arguments['id'] as String;
          return base64Decode((await helper('key'))['key'] as String);
        case 'sign':
          expect(c.arguments['ids'], contains(keyId));
          return {'id': keyId, 'signature': base64Decode((await helper('sign', {'data': base64Encode(c.arguments['data'] as Uint8List)}))['signature'] as String)};
      }
      return true;
    });

    ApiResult good(ApiResult r) {
      expect(r.ok, isTrue, reason: '${r.status} ${r.code} ${r.message} ${r.errors}');
      return r;
    }

    const email = 'asha@example.com', password = 'Secret123';
    final started = good(await a.publicPost('/authentication/register', {'full_name': 'Asha Rao', 'mobile_number': '9876543210', 'email': email, 'password': password, 'confirm_password': password}));
    final wrong = await a.publicPost('/authentication/register/verify', {'challenge_id': started.data['challenge_id'], 'otp': '000000'});
    expect(wrong.ok, isFalse);
    expect(wrong.message, isNotEmpty);
    a.setSession(good(await a.publicPost('/authentication/register/verify', {'challenge_id': started.data['challenge_id'], 'otp': (await helper('codes'))[email]})).data);
    expect(a.home, startsWith('/onboarding/'));

    final attempt = good(await a.post('/cards/link/start', {'provider_code': 'HDFC', 'identifiers': {'last4': '4321'}}));
    good(await a.post('/cards/link/verify', {'attempt_id': attempt.data['attempt_id'], 'otp': (await helper('codes'))['+919876543210']}));
    good(await a.post('/security/mpin', {'new_mpin': '4826', 'confirm_mpin': '4826'}));
    await a.refreshUser();
    expect(a.home, '/dashboard');

    // Turn the fingerprint on.
    final opt = good(await a.post('/security/webauthn/register/options'));
    good(await a.post('/security/webauthn/register/verify', {'credential': await Biometric.create((opt.data['options'] as Map).cast<String, dynamic>()), 'label': 'Kredo app (Android)'}));

    // A new token is fetched from the saved session.
    expect(await a.refresh(), isTrue);
    good(await a.api('/cards'));

    // Closing and opening the app again asks for the MPIN; the wrong one is refused.
    final b = Auth();
    await b.init();
    expect(b.status, AuthStatus.locked);
    expect((await b.unlockWithMpin('1111')).ok, isFalse);
    expect(b.status, AuthStatus.locked);
    good(await b.unlockWithMpin('4826'));
    expect(b.status, AuthStatus.ready);
    final cards = good(await b.api('/cards')).data['cards'] as List;
    expect((cards.single as Json)['provider']['code'], 'HDFC');

    await b.lock();
    expect(b.status, AuthStatus.locked);
    good(await b.unlockWithBiometric());
    expect(b.status, AuthStatus.ready);
    good(await b.api('/dashboard'));

    // Signing out ends the session on the server too.
    await b.logout();
    final c = Auth();
    await c.init();
    expect(c.status, AuthStatus.signedOut);

    // An unreachable server is told apart from being signed out.
    await c.client.setServer('http://127.0.0.1:9');
    await c.boot();
    expect(c.status, AuthStatus.unreachable);
    for (final x in [a, b, c]) {
      x.signedOut();
    }
  });
}
