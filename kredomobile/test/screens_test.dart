/// Opens every screen of the real app with the server's recorded answers (test/fixtures/server.json, made by record_server.py)
/// and fails on any error, missing answer or text that doesn't fit. With --dart-define=SHOTS=folder it also saves pictures.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:kredo/core/api.dart';
import 'package:kredo/screens/account.dart' show setupSteps;
import 'package:kredo/main.dart';
import 'package:kredo/ui/kit.dart';
import 'package:shared_preferences/shared_preferences.dart';

const shots = String.fromEnvironment('SHOTS');
final recorded = jsonDecode(File('test/fixtures/server.json').readAsStringSync()) as Map<String, dynamic>;
final ids = recorded['ids'] as Map<String, dynamic>;

class RecordedClient extends ApiClient {
  final missing = <String>{};
  @override
  Future<void> init() async {}
  @override
  Future<ApiResult> call(String method, String path, {Object? body, String? token}) async {
    final a = _answers['$method $path'] ?? _answers['$method ${path.split('?').first}'];
    if (a == null) {
      if (method == 'GET') missing.add(path);
      return const ApiResult(ok: false, status: 404, message: 'Not recorded');
    }
    return ApiResult.parse(a['status'] as int, jsonEncode(a['body']));
  }

}

final _answers = recorded;

Future<void> loadFonts() async {
  final list = jsonDecode(await rootBundle.loadString('FontManifest.json')) as List;
  for (final f in list) {
    final loader = FontLoader('${f['family']}');
    for (final a in f['fonts'] as List) {
      loader.addFont(rootBundle.load('${a['asset']}'));
    }
    await loader.load();
  }
  final emoji = File('C:/Windows/Fonts/seguiemj.ttf'); // phones have their own
  if (emoji.existsSync()) await (FontLoader('Noto Color Emoji')..addFont(emoji.readAsBytes().then((b) => b.buffer.asByteData()))).load();
}

/// Signed-in screens: name → address.
final inside = <String, String>{
  'home': '/dashboard',
  'search': '/dashboard/search',
  'cards': '/dashboard/cards',
  'pay-cards': '/dashboard/cards/pay',
  'autopay': '/dashboard/autopay',
  'loans': '/dashboard/loans',
  'loan': '/dashboard/tracked/${ids['loan']}',
  'loan-phone': '/dashboard/tracked/${ids['phone']}',
  'rewards': '/dashboard/rewards',
  'rewards-cards': '/dashboard/rewards?tab=cards',
  'rewards-offers': '/dashboard/rewards?tab=offers',
  'card-insights': '/dashboard/cards/${ids['card']}',
  'insights': '/dashboard/insights',
  'history': '/dashboard/history',
  'history-scans': '/dashboard/history?tab=scan',
  'scanner': '/dashboard/scanner',
  'notifications': '/dashboard/notifications',
  'self-transfer': '/dashboard/self-transfer',
  'help': '/dashboard/help',
  'help-new': '/dashboard/help?new=1',
  'ticket': '/dashboard/help/${ids['ticket']}',
  'settings': '/dashboard/settings',
  'bills': '/dashboard/bill-pay',
  'bills-saved': '/dashboard/bill-pay?tab=upcoming',
  'bills-history': '/dashboard/bill-pay?tab=paid',
  'bill-paid': '/dashboard/bill-pay/payments/${ids['paid']}',
  'bill-failed': '/dashboard/bill-pay/payments/${ids['failed']}',
  'bill-other': '/dashboard/bill-pay/other',
  'bank-accounts': '/dashboard/bill-pay/bank-accounts',
  'transfer': '/dashboard/bill-pay/transfers/${ids['transfer']}',
  'form-electricity': '/dashboard/bill-pay/electricity',
  'form-electricity-saved': '/dashboard/bill-pay/electricity?saved=${ids['power']}',
  'form-electricity-edit': '/dashboard/bill-pay/electricity?saved=${ids['power']}&edit=1',
  'form-prepaid': '/dashboard/bill-pay/mobile_prepaid',
  'form-card': '/dashboard/bill-pay/credit_card?issuer=HDFC&last4=4321',
  'form-rent': '/dashboard/bill-pay/rent',
  'form-fastag': '/dashboard/bill-pay/fastag',
  'form-echallan': '/dashboard/bill-pay/echallan',
  'settings-security': '/dashboard/settings#security',
  'settings-alerts': '/dashboard/settings#notifications',
  'settings-account': '/dashboard/settings#account',
  'missing-page': '/dashboard/no-such-page',
};

const outside = <String, String>{
  'welcome': '/',
  'sign-in': '/welcome?mode=signin',
  'sign-up': '/welcome?mode=register',
  'forgot': '/forgot-password',
  'privacy': '/privacy',
  'terms': '/terms',
  'refunds': '/refunds',
  'contact': '/contact',
  'delete-account': '/delete-account',
};

void main() {
  late RecordedClient client;

  setUpAll(loadFonts);
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    auth.client = client = RecordedClient()..server = 'https://192.168.0.2:8443';
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('kredo/biometric'), (c) async => c.method == 'available');
  });

  /// Opens [at] and returns the problems found.
  Future<void> visit(WidgetTester t, String name, String at, {required Size size, double text = 1, bool dark = false, AuthStatus status = AuthStatus.ready, String? step, List<String> taps = const []}) async {
    t.view
      ..devicePixelRatio = 1
      ..physicalSize = size;
    t.platformDispatcher.textScaleFactorTestValue = text;
    addTearDown(t.view.reset);
    addTearDown(t.platformDispatcher.clearAllTestValues);
    final problems = <String>[];
    final before = FlutterError.onError;
    FlutterError.onError = (d) => problems.add(d.toString().split('\n').where((l) => l.trim().isNotEmpty).take(14).join('\n'));

    themeChoice.value = dark ? ThemeMode.dark : ThemeMode.light;
    final me = (jsonDecode(jsonEncode(recorded['GET /authentication/me']['body']['response'])) as Map).cast<String, dynamic>();
    if (step != null) me['onboarding'] = {...(me['onboarding'] as Map), 'complete': step == 'done', 'next_step': step};
    switch (status) {
      case AuthStatus.ready:
        auth.setSession({'access_token': 'x', 'user': me});
      case AuthStatus.locked:
        auth.requireUnlock(me);
      case AuthStatus.unreachable:
        auth.status = AuthStatus.unreachable;
      default:
        auth.signedOut();
    }
    final box = GlobalKey();
    await t.pumpWidget(RepaintBoundary(key: box, child: const KredoApp()));
    await t.pump();
    if (rootKey.currentContext != null && at != '/') GoRouter.of(rootKey.currentContext!).go(at);
    for (var i = 0; i < 12; i++) {
      await t.pump(const Duration(milliseconds: 250));
    }
    for (final tap in taps) {
      final label = find.text(tap);
      if (label.evaluate().isNotEmpty) await t.ensureVisible(label.last);
      await t.pump();
      final target = label.hitTestable();
      if (target.evaluate().isEmpty) {
        problems.add('nothing to tap called "$tap"');
        break;
      }
      await t.tap(target.last);
      for (var i = 0; i < 8; i++) {
        await t.pump(const Duration(milliseconds: 250));
      }
    }
    if (shots.isNotEmpty) {
      await t.runAsync(() async {
        final img = await (box.currentContext!.findRenderObject()! as RenderRepaintBoundary).toImage(pixelRatio: 1.5);
        final png = await img.toByteData(format: ui.ImageByteFormat.png);
        File('$shots/$name.png')
          ..createSync(recursive: true)
          ..writeAsBytesSync(png!.buffer.asUint8List());
      });
    }
    // Down to the end of the page, so that every part is laid out.
    final lists = find.byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.down);
    if (lists.evaluate().isNotEmpty) {
      for (var i = 0; i < 12; i++) {
        final s = t.state<ScrollableState>(lists.first).position;
        if (!s.hasContentDimensions || s.pixels >= s.maxScrollExtent) break;
        s.jumpTo((s.pixels + size.height * .7).clamp(0, s.maxScrollExtent));
        await t.pump(const Duration(milliseconds: 300));
      }
    }
    await t.pumpWidget(const SizedBox());
    auth.signedOut();
    await t.pump(const Duration(seconds: 5));
    FlutterError.onError = before;
    final e = t.takeException();
    if (e != null) problems.add('$e');
    if (client.missing.isNotEmpty) problems.add('No recorded answer for ${client.missing.join(', ')}');
    expect(problems, isEmpty, reason: '$name\n${problems.join('\n---\n')}');
  }

  // A tall phone shows the whole page in one picture; a small phone with large text is the hardest fit.
  void both(String name, String at, {AuthStatus status = AuthStatus.ready, String? step, double tall = 1900}) {
    testWidgets('$name, normal', (t) => visit(t, name, at, size: Size(390, tall), status: status, step: step));
    testWidgets('$name, small phone with large text, dark', (t) => visit(t, '$name-small', at, size: const Size(320, 640), text: 1.3, dark: true, status: status, step: step));
  }

  group('signed in', () {
    for (final e in inside.entries) {
      both(e.key, e.value);
    }
  });
  group('signed out', () {
    for (final e in outside.entries) {
      both(e.key, e.value, status: AuthStatus.signedOut, tall: 1300);
    }
  });
  group('setting up', () {
    for (final s in setupSteps) {
      both('setup-$s', '/onboarding/$s', step: s, tall: 1100);
    }
  });
  // What opens when a button is pressed.
  group('pressing', () {
    for (final e in <String, (String, List<String>)>{
      'press-account-menu': ('/dashboard', ['AR']),
      'press-more-bills': ('/dashboard', ['More']),
      'press-link-card': ('/dashboard/cards', ['Link card']),
      'press-autopay-change': ('/dashboard/autopay', ['Change']),
      'press-card-details': ('/dashboard/cards', ['Card details']),
      'press-mark-paid': ('/dashboard/cards', ['Mark as paid']),
      'press-remove-card': ('/dashboard/cards', ['Remove']),
      'press-add-loan': ('/dashboard/loans', ['Add loan']),
      'press-add-emi': ('/dashboard/loans', ['Add EMI']),
      'press-prepay': ('/dashboard/tracked/${ids['loan']}', ['Prepay']),
      'press-edit-loan': ('/dashboard/tracked/${ids['loan']}', ['Edit']),
      'press-add-score': ('/dashboard/insights', ['Add score']),
      'press-filters': ('/dashboard/history', ['Filters']),
      'press-download': ('/dashboard/history', ['Download']),
      'press-reward-history': ('/dashboard/rewards', ['Rewards history']),
      'press-earn-coins': ('/dashboard/rewards', ['Earn Coins']),
      'press-pay-sheet': ('/dashboard', ['Pay']),
      'press-card-insights-tab': ('/dashboard/cards/${ids['card']}', ['Insights']),
      'press-card-transactions-tab': ('/dashboard/cards/${ids['card']}', ['Transactions']),
      'press-history-spent': ('/dashboard/history', ['Spent']),
      'press-history-refunds': ('/dashboard/history', ['Refunds']),
      'press-invite': ('/dashboard/rewards', ['Invite']),
      'press-scratch-reveal': ('/dashboard/rewards?tab=cards', ['Reveal without scratching']),
      'press-add-bank': ('/dashboard/bill-pay/bank-accounts', ['Add a bank account']),
      'press-self-transfer': ('/dashboard/self-transfer', ['Transfer to my bank']),
      'press-fetch-bill': ('/dashboard/bill-pay/electricity?saved=${ids['power']}', ['Fetch bill']),
      'press-choose-state': ('/dashboard/bill-pay/electricity', ['Select state']),
      'press-choose-operator': ('/dashboard/bill-pay/mobile_prepaid', ['Select operator']),
      'press-edit-profile': ('/dashboard/settings', ['Edit profile']),
      'press-change-mobile': ('/dashboard/settings', ['Change']),
    }.entries) {
      testWidgets(e.key, (t) => visit(t, e.key, e.value.$1, size: Size(390, e.value.$1.endsWith('cards') || e.value.$1.endsWith('insights') || e.key == 'press-more-bills' ? 2200 : 900), taps: e.value.$2));
    }
  });
  group('covers', () {
    both('locked', '/dashboard', status: AuthStatus.locked, tall: 844);
    both('unreachable', '/', status: AuthStatus.unreachable, tall: 844);
  });
}
