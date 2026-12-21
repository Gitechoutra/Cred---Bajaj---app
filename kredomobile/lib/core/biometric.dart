/// Fingerprint / face unlock. The phone makes a key inside its secure hardware that can only sign after a fingerprint or
/// face check, and the server verifies that signature with the same WebAuthn rules as the website. Kredo never sees
/// fingerprint or face data. The Android side is KredoBiometric.kt.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter/services.dart';

import 'bills.dart' show Json;

class BiometricException implements Exception {
  final bool cancelled, gone; // gone: the key was removed, e.g. a new fingerprint was added
  const BiometricException({this.cancelled = false, this.gone = false});
}

String b64url(List<int> b) => base64Url.encode(b).replaceAll('=', '');
Uint8List unb64url(String s) => base64Url.decode(s.padRight((s.length + 3) ~/ 4 * 4, '='));

class Biometric {
  static const _channel = MethodChannel('kredo/biometric');

  /// This app's name in the signed data; the server accepts it alongside the website's address (WEBAUTHN_APP_ORIGIN).
  static const origin = 'android:com.kredo.app';

  static Future<bool> available() async {
    try {
      return await _channel.invokeMethod<bool>('available') ?? false;
    } catch (_) {
      return false;
    }
  }

  static Future<T> _ask<T>(String method, Json args) async {
    try {
      return (await _channel.invokeMethod<T>(method, args)) as T;
    } on PlatformException catch (e) {
      throw BiometricException(cancelled: e.code == 'CANCELLED', gone: e.code == 'KEY_GONE');
    }
  }

  static Uint8List _clientData(String type, String challenge) =>
      Uint8List.fromList(utf8.encode(jsonEncode({'type': type, 'challenge': challenge, 'origin': origin, 'crossOrigin': false})));

  /// Relying-party hash, flags, and a counter that stays 0 (allowed by WebAuthn when it isn't used).
  static BytesBuilder _authData(String rpId, int flags) => BytesBuilder()
    ..add(sha256.convert(utf8.encode(rpId)).bytes)
    ..addByte(flags)
    ..add(const [0, 0, 0, 0]);

  /// Turns it on: makes the key and returns what the server needs to check it.
  static Future<Json> create(Json options) async {
    final id = Uint8List.fromList(sha256.convert(utf8.encode('${options['challenge']}')).bytes);
    final key = await _ask<Uint8List>('create', {'id': b64url(id)}); // the public point, x then y
    final cose = BytesBuilder()
      ..add(const [0xA5, 0x01, 0x02, 0x03, 0x26, 0x20, 0x01, 0x21, 0x58, 0x20])
      ..add(key.sublist(0, 32))
      ..add(const [0x22, 0x58, 0x20])
      ..add(key.sublist(32));
    final auth = _authData('${options['rp']['id']}', 0x45) // user present, user verified, key included
      ..add(Uint8List(16))
      ..add([id.length >> 8, id.length & 0xff])
      ..add(id)
      ..add(cose.takeBytes());
    final data = auth.takeBytes();
    final attestation = BytesBuilder()
      ..addByte(0xA3)
      ..add([0x63, ...utf8.encode('fmt'), 0x64, ...utf8.encode('none')])
      ..add([0x67, ...utf8.encode('attStmt'), 0xA0])
      ..add([0x68, ...utf8.encode('authData'), 0x58, data.length])
      ..add(data);
    return {
      'id': b64url(id),
      'rawId': b64url(id),
      'type': 'public-key',
      'response': {
        'clientDataJSON': b64url(_clientData('webauthn.create', '${options['challenge']}')),
        'attestationObject': b64url(attestation.takeBytes()),
        'transports': ['internal'],
      },
      'clientExtensionResults': <String, dynamic>{},
      'authenticatorAttachment': 'platform',
    };
  }

  /// Unlocks: asks for the fingerprint and signs the server's challenge.
  static Future<Json> assertion(Json options) async {
    final ids = [for (final c in options['allowCredentials'] as List? ?? const []) '${c['id']}'];
    final client = _clientData('webauthn.get', '${options['challenge']}');
    final data = _authData('${options['rpId']}', 0x05).takeBytes();
    final signed = await _ask<Map>('sign', {
      'ids': ids,
      'data': Uint8List.fromList([...data, ...sha256.convert(client).bytes]),
    });
    return {
      'id': signed['id'],
      'rawId': signed['id'],
      'type': 'public-key',
      'response': {
        'clientDataJSON': b64url(client),
        'authenticatorData': b64url(data),
        'signature': b64url((signed['signature'] as Uint8List)),
        'userHandle': null,
      },
      'clientExtensionResults': <String, dynamic>{},
      'authenticatorAttachment': 'platform',
    };
  }

  /// Is this phone's key one of those the server knows?
  static Future<bool> hasKey() async {
    try {
      return await _channel.invokeMethod<bool>('hasKey') ?? false;
    } catch (_) {
      return false;
    }
  }
}
