/// The connection to Kredo's server, and the signed-in session.
///
///   loading → signedOut | locked | ready
///   signedOut → (email + password, plus an emailed code on a new device) → ready
///   locked → (MPIN or fingerprint) → ready
///   ready → (idle, in the background too long, or the server says so) → locked
///
/// The access token is held only in memory. The long-lived session cookies are kept in the phone's encrypted storage.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../config.dart';
import 'bills.dart' show Json;
import 'biometric.dart';

class ApiResult {
  final bool ok;
  final int status;
  final Json data;
  final String message, code;
  final Map<String, String> errors;
  const ApiResult({required this.ok, this.status = 0, this.data = const {}, this.message = '', this.code = '', this.errors = const {}});

  /// No answer from the server (as opposed to an answer saying no).
  bool get offline => status == 0;

  factory ApiResult.parse(int status, String text) {
    Json? body;
    try {
      body = (jsonDecode(text) as Map).cast<String, dynamic>();
    } catch (_) {/* not JSON */}
    final res = body?['response'];
    final data = res is Map ? res.cast<String, dynamic>() : <String, dynamic>{};
    final good = status >= 200 && status < 300;
    final errs = data['errors'];
    return ApiResult(
      ok: good && body?['bool'] != false,
      status: status,
      data: data,
      message: '${data['message'] ?? (good ? '' : 'Something went wrong. Please try again.')}',
      code: '${data['code'] ?? ''}',
      errors: errs is Map ? errs.map((k, v) => MapEntry('$k', '$v')) : const {},
    );
  }
}

const _offline = ApiResult(ok: false, message: 'Network error. Check your connection and try again.');

/// A file from the server.
typedef FileResult = ({ApiResult result, Uint8List? bytes});

class ApiClient {
  static const _csrf = {'X-Requested-With': 'lendease'};
  static const _store = FlutterSecureStorage();
  static const _cookieKey = 'kredo_cookies', _serverKey = 'kredo_server';

  late HttpClient _http;
  late String server;
  Map<String, dynamic> _cookies = {}; // name → {value, path, expires}

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    server = prefs.getString(_serverKey) ?? defaultServer;
    final context = SecurityContext(withTrustedRoots: true);
    if (testCertificate.isNotEmpty) {
      // Test builds talk to a computer on the same Wi-Fi, whose certificate no public authority can issue.
      final ca = await rootBundle.load(testCertificate);
      context.setTrustedCertificatesBytes(ca.buffer.asUint8List(ca.offsetInBytes, ca.lengthInBytes));
    }
    HttpOverrides.global = _Overrides(context);
    _http = HttpClient()
      ..connectionTimeout = const Duration(seconds: 12)
      ..autoUncompress = true;
    try {
      _cookies = (jsonDecode(await _store.read(key: _cookieKey) ?? '{}') as Map).cast<String, dynamic>();
    } catch (_) {
      _cookies = {}; // unreadable after a restore to another phone: sign in again
      await _store.delete(key: _cookieKey).catchError((_) {});
    }
  }

  Future<void> setServer(String origin) async {
    if (origin == server) return;
    server = origin;
    _cookies = {}; // a session belongs to the server that made it
    await _saveCookies();
    await (await SharedPreferences.getInstance()).setString(_serverKey, origin);
  }

  Future<void> _saveCookies() async {
    try {
      await _store.write(key: _cookieKey, value: jsonEncode(_cookies));
    } catch (_) {/* stays signed in until the app closes */}
  }

  String _cookieHeader(String path) {
    final now = DateTime.now().millisecondsSinceEpoch;
    return [
      for (final e in _cookies.entries)
        if (path.startsWith('${e.value['path']}') && (e.value['expires'] == null || e.value['expires'] > now)) '${e.key}=${e.value['value']}',
    ].join('; ');
  }

  Future<void> _takeCookies(HttpClientResponse res) async {
    final headers = res.headers[HttpHeaders.setCookieHeader];
    if (headers == null) return;
    for (final h in headers) {
      try {
        final c = Cookie.fromSetCookieValue(h);
        final expires = c.maxAge != null ? DateTime.now().add(Duration(seconds: c.maxAge!)) : c.expires;
        if (c.value.isEmpty || (expires != null && expires.isBefore(DateTime.now()))) {
          _cookies.remove(c.name);
        } else {
          _cookies[c.name] = {'value': c.value, 'path': c.path ?? '/', 'expires': expires?.millisecondsSinceEpoch};
        }
      } catch (_) {/* a cookie we can't read is not ours */}
    }
    await _saveCookies();
  }

  Future<(int, Uint8List)?> _send(String method, String path, {Object? body, String? token}) async {
    try {
      final req = await _http.openUrl(method, Uri.parse('$server/v1$path'));
      req.followRedirects = false;
      _csrf.forEach(req.headers.set);
      final cookies = _cookieHeader('/v1$path');
      if (cookies.isNotEmpty) req.headers.set(HttpHeaders.cookieHeader, cookies);
      if (token != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      req.headers.set(HttpHeaders.userAgentHeader, 'KredoApp/$appVersion (Android ${Platform.operatingSystemVersion})');
      if (body != null) {
        req.headers.contentType = ContentType.json;
        req.add(utf8.encode(jsonEncode(body)));
      }
      final res = await req.close().timeout(const Duration(seconds: 45));
      await _takeCookies(res);
      final out = BytesBuilder(copy: false);
      await for (final chunk in res.timeout(const Duration(seconds: 45))) {
        out.add(chunk);
      }
      return (res.statusCode, out.takeBytes());
    } catch (_) {
      return null;
    }
  }

  Future<ApiResult> call(String method, String path, {Object? body, String? token}) async {
    final r = await _send(method, path, body: body, token: token);
    return r == null ? _offline : ApiResult.parse(r.$1, utf8.decode(r.$2, allowMalformed: true));
  }

  Future<FileResult> file(String path, String? token) async {
    final r = await _send('GET', path, token: token);
    if (r == null) return (result: _offline, bytes: null);
    if (r.$1 == 200) return (result: const ApiResult(ok: true, status: 200), bytes: r.$2);
    return (result: ApiResult.parse(r.$1, utf8.decode(r.$2, allowMalformed: true)), bytes: null);
  }
}

class _Overrides extends HttpOverrides {
  final SecurityContext context;
  _Overrides(this.context);
  @override
  HttpClient createHttpClient(SecurityContext? c) => super.createHttpClient(c ?? context);
}

enum AuthStatus { loading, unreachable, signedOut, locked, ready }

const _idleLock = Duration(minutes: 15); // mirrors SESSION_IDLE_LOCK_MINUTES
const _hiddenLock = Duration(minutes: 2);
const _refreshEvery = Duration(minutes: 12); // under the 15-minute access token
const _expired = {'TOKEN_EXPIRED', 'AUTH_REQUIRED', 'TOKEN_INVALID'};

class Auth extends ChangeNotifier with WidgetsBindingObserver {
  ApiClient client = ApiClient(); // replaced in tests
  AuthStatus status = AuthStatus.loading;
  Json? user;
  Json? lockInfo;
  String notice = ''; // why the customer was signed out

  String? _token;
  Future<bool>? _refreshing;
  DateTime _lastTouch = DateTime.now();
  DateTime? _hiddenAt;
  Timer? _idleTimer, _refreshTimer;

  bool get ready => status == AuthStatus.ready;
  Json get onboarding => (user?['onboarding'] as Map? ?? const {}).cast<String, dynamic>();
  bool get onboarded => onboarding['complete'] == true;
  String get firstName => '${user?['full_name'] ?? ''}'.split(' ').first;

  /// Where a signed-in customer belongs.
  String get home => onboarded ? '/dashboard' : '/onboarding/${onboarding['next_step'] ?? 'account'}';

  void _set(AuthStatus s) {
    status = s;
    _idleTimer?.cancel();
    _refreshTimer?.cancel();
    if (s == AuthStatus.ready) {
      _idleTimer = Timer.periodic(const Duration(seconds: 30), (_) {
        if (_canLock && DateTime.now().difference(_lastTouch) > _idleLock) lock();
      });
      _refreshTimer = Timer.periodic(_refreshEvery, (_) {
        if (_hiddenAt == null && DateTime.now().difference(_lastTouch) < _idleLock) refresh();
      });
    }
    notifyListeners();
  }

  bool get _canLock => user?['has_mpin'] == true;
  void touched() => _lastTouch = DateTime.now();

  Future<void> init() async {
    WidgetsBinding.instance.addObserver(this);
    await client.init();
    await boot();
  }

  /// Is there a session on this phone? Then the lock screen, else sign-in.
  Future<void> boot() async {
    if (status != AuthStatus.loading) _set(AuthStatus.loading);
    final r = await client.call('GET', '/authentication/session');
    if (r.offline || r.status >= 500) return _set(AuthStatus.unreachable);
    if (r.data['has_session'] != true) return signedOut();
    final u = (r.data['user'] as Map? ?? const {}).cast<String, dynamic>();
    if (u['has_mpin'] != true) {
      // Signed in but no MPIN yet: carry on with setup where it stopped.
      final s = await client.call('POST', '/authentication/refresh', body: const {});
      return s.ok ? setSession(s.data) : signedOut();
    }
    requireUnlock(u);
  }

  void setSession(Json data) {
    _token = '${data['access_token']}';
    user = (data['user'] as Map).cast<String, dynamic>();
    lockInfo = null;
    notice = '';
    touched();
    _set(AuthStatus.ready);
  }

  void signedOut([String message = '']) {
    _token = null;
    user = null;
    lockInfo = null;
    notice = message;
    _set(AuthStatus.signedOut);
  }

  void requireUnlock(Json info) {
    _token = null;
    lockInfo = info;
    _set(AuthStatus.locked);
  }

  bool _locking = false;
  Future<void> lock() async {
    if (_locking || status != AuthStatus.ready) return;
    _locking = true;
    _token = null;
    // Cover the screen at once; the server confirms below.
    requireUnlock(user ?? const {});
    final r = await client.call('GET', '/authentication/session');
    _locking = false;
    if (r.offline || r.status >= 500) return;
    final u = r.data['user'];
    if (r.data['has_session'] == true && u is Map && u['has_mpin'] == true) {
      if (status == AuthStatus.locked) requireUnlock(u.cast<String, dynamic>());
    } else {
      signedOut('Your session ended. Please sign in again.');
    }
  }

  /// One refresh at a time, however many calls are waiting for it.
  Future<bool> refresh() => _refreshing ??= () async {
        final r = await client.call('POST', '/authentication/refresh', body: const {});
        _refreshing = null;
        if (r.ok) {
          _token = '${r.data['access_token']}';
          user = (r.data['user'] as Map).cast<String, dynamic>();
          notifyListeners();
          return true;
        }
        if (r.code == 'APP_LOCKED') {
          lock();
        } else if (r.status == 401) {
          signedOut('Your session ended. Please sign in again.');
        }
        return false;
      }();

  Future<bool> _recover(ApiResult r, bool retried) async {
    if (r.status != 401 || retried) return false;
    if (_expired.contains(r.code) && await refresh()) return true;
    if (r.code == 'APP_LOCKED') {
      lock();
    } else if (r.code == 'SESSION_ENDED') {
      signedOut(r.message);
    }
    return false;
  }

  Future<ApiResult> api(String path, {String method = 'GET', Object? body}) async {
    var r = await client.call(method, path, body: body, token: _token);
    if (await _recover(r, false)) r = await client.call(method, path, body: body, token: _token);
    return r;
  }

  Future<ApiResult> post(String path, [Object body = const <String, dynamic>{}]) => api(path, method: 'POST', body: body);

  Future<FileResult> file(String path) async {
    var r = await client.file(path, _token);
    if (await _recover(r.result, false)) r = await client.file(path, _token);
    return r;
  }

  /// Calls that need no access token (sign-in, sign-up, password reset).
  Future<ApiResult> publicPost(String path, [Json body = const {}]) => client.call('POST', path, body: body);

  Future<ApiResult> refreshUser() async {
    final r = await api('/authentication/me');
    if (r.ok) {
      user = r.data;
      notifyListeners();
    }
    return r;
  }

  Future<ApiResult> unlockWithMpin(String mpin) async {
    final r = await publicPost('/authentication/unlock', {'mpin': mpin});
    if (r.ok) {
      setSession(r.data);
    } else if (r.code == 'SESSION_ENDED' || r.code == 'NO_SESSION') {
      signedOut(r.message);
    }
    return r;
  }

  Future<ApiResult> unlockWithBiometric() async {
    final opt = await publicPost('/authentication/webauthn/options');
    if (!opt.ok) return opt;
    Json credential;
    try {
      credential = await Biometric.assertion((opt.data['options'] as Map).cast<String, dynamic>());
    } on BiometricException catch (e) {
      return ApiResult(ok: false, status: 1, message: e.gone ? 'Fingerprint unlock needs setting up again on this phone. Use your MPIN.' : 'Fingerprint check was cancelled. Use your MPIN instead.');
    }
    final r = await publicPost('/authentication/webauthn/verify', {'credential': credential});
    if (r.ok) setSession(r.data);
    return r;
  }

  Future<void> logout() async {
    await publicPost('/authentication/logout');
    signedOut();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.hidden || state == AppLifecycleState.paused) {
      _hiddenAt ??= DateTime.now();
    } else if (state == AppLifecycleState.resumed) {
      final away = _hiddenAt;
      _hiddenAt = null;
      if (status == AuthStatus.ready && _canLock && away != null && DateTime.now().difference(away) > _hiddenLock) lock();
    }
  }
}

final auth = Auth();
