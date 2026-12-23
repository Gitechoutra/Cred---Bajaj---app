/// Kredo for Android. Every screen is native Flutter and talks to the same server and database as the website.
library;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import 'core/api.dart';
import 'screens/account.dart';
import 'screens/bills.dart';
import 'screens/cards.dart';
import 'screens/extras.dart' show CardInsightsScreen;
import 'screens/help.dart';
import 'screens/home.dart';
import 'screens/insights.dart';
import 'screens/loans.dart';
import 'screens/scanner.dart';
import 'screens/settings.dart';
import 'screens/transfers.dart';
import 'screens/welcome.dart';
import 'screens/autopay.dart';
import 'screens/pay_cards.dart';
import 'ui/kit.dart';
import 'ui/parts.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
  await themeChoice.load();
  runApp(const KredoApp());
  await auth.init();
}

/// Who may open which screen. Gives back where to go instead, or null to stay.
String? guard(Uri at) {
  final path = at.path;
  final inside = path == '/dashboard' || path.startsWith('/dashboard/'), setup = path.startsWith('/onboarding');
  switch (auth.status) {
    case AuthStatus.loading || AuthStatus.unreachable || AuthStatus.locked:
      return null; // covered by a splash, a retry screen or the lock screen
    case AuthStatus.signedOut:
      return inside || setup ? '/' : null;
    case AuthStatus.ready:
      if (path == '/' || path == '/welcome' || path == '/forgot-password') return auth.home;
      if (inside && !auth.onboarded) return auth.home;
      if (setup) {
        final step = path.split('/').elementAtOrNull(2) ?? '', next = '${auth.onboarding['next_step'] ?? ''}';
        final here = setupSteps.indexOf(step), limit = setupSteps.indexOf(next);
        if (auth.onboarded) return step == 'done' ? null : '/onboarding/done';
        if (here < 0 || (limit >= 0 && here > limit)) return auth.home;
      }
      return null;
  }
}

/// Screens are keyed by their address, so opening another bill or loan starts afresh.
GoRoute _page(String path, Widget Function(GoRouterState s) build, {List<RouteBase> routes = const []}) =>
    GoRoute(path: path, routes: routes, builder: (_, s) => KeyedSubtree(key: ValueKey(s.uri.toString()), child: build(s)));

GoRouter makeRouter() {
  String q(GoRouterState s, String k) => s.uri.queryParameters[k] ?? '';
  Widget bare(Widget child) => Scaffold(body: SafeArea(child: child));
  return GoRouter(
    navigatorKey: rootKey,
    refreshListenable: auth,
    redirect: (_, s) => guard(s.uri),
    errorBuilder: (context, _) => bare(Center(child: Padding(padding: const EdgeInsets.all(20), child: Empty(icon: LucideIcons.searchX, title: 'Page not found', action: KButton('Go home', onTap: () => context.go('/')))))),
    routes: [
      GoRoute(path: '/', builder: (_, _) => const WelcomeScreen()),
      _page('/welcome', (s) => AuthScreen(mode: q(s, 'mode'), referral: q(s, 'ref'))),
      _page('/forgot-password', (_) => const ForgotScreen()),
      for (final slug in ['privacy', 'terms', 'refunds', 'contact', 'delete-account']) _page('/$slug', (_) => LegalScreen(slug)),
      _page('/onboarding/:step', (s) => OnboardingScreen(step: s.pathParameters['step']!)),
      ShellRoute(
        builder: (_, s, child) => AppShell(path: s.uri.path, child: child),
        routes: [
          _page('/dashboard', (_) => const HomeScreen(), routes: [
            _page('search', (_) => const SearchScreen()),
            _page('cards', (_) => const CardsScreen(), routes: [_page('pay', (_) => const PayCardBillsScreen()), _page(':id', (s) => CardInsightsScreen(id: s.pathParameters['id']!))]),
            _page('autopay', (_) => const AutopayScreen()),
            _page('loans', (_) => const LoansScreen()),
            _page('tracked/:id', (s) => TrackedLoanScreen(id: s.pathParameters['id']!)),
            _page('rewards', (s) => RewardsScreen(tab: q(s, 'tab'))),
            _page('insights', (_) => const InsightsScreen()),
            _page('history', (s) => HistoryScreen(tab: q(s, 'tab'), cardId: q(s, 'card'))),
            _page('scanner', (_) => const ScannerScreen()),
            _page('notifications', (_) => const NotificationsScreen()),
            _page('self-transfer', (_) => const SelfTransferScreen()),
            _page('help', (s) => HelpScreen(create: q(s, 'new') == '1', reference: q(s, 'ref')), routes: [_page(':id', (s) => TicketScreen(id: s.pathParameters['id']!))]),
            _page('settings', (s) => SettingsScreen(section: s.uri.fragment)),
            GoRoute(path: 'profile', redirect: (_, _) => '/dashboard/settings'),
            _page('bill-pay', (s) => BillPayScreen(tab: q(s, 'tab')), routes: [
              _page('return', (s) => BillReturnScreen(orderId: q(s, 'order_id'))),
              _page('payments/:id', (s) => BillPaymentScreen(id: s.pathParameters['id']!)),
              _page('other', (_) => const OtherBillsScreen()),
              _page('bank-accounts', (_) => const BankAccountsScreen()),
              GoRoute(path: 'transfers/return', redirect: (_, s) => q(s, 'transfer').isEmpty ? '/dashboard/bill-pay/other' : '/dashboard/bill-pay/transfers/${q(s, 'transfer')}'),
              _page('transfers/:id', (s) => TransferScreen(id: s.pathParameters['id']!)),
              _page(':category', (s) => BillFormScreen(category: s.pathParameters['category']!, saved: q(s, 'saved'), edit: q(s, 'edit') == '1', issuer: q(s, 'issuer'), last4: q(s, 'last4'))),
            ]),
          ]),
        ],
      ),
    ],
  );
}

class KredoApp extends StatefulWidget {
  const KredoApp({super.key});
  @override
  State<KredoApp> createState() => _KredoAppState();
}

class _KredoAppState extends State<KredoApp> {
  late final router = makeRouter();

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
        valueListenable: themeChoice,
        builder: (_, mode, _) => MaterialApp.router(
          title: 'Kredo',
          debugShowCheckedModeBanner: false,
          theme: kTheme(KColors.light),
          darkTheme: kTheme(KColors.night),
          themeMode: mode,
          locale: const Locale('en', 'IN'),
          supportedLocales: const [Locale('en', 'IN')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          routerConfig: router,
          builder: (context, child) => AnnotatedRegion<SystemUiOverlayStyle>(value: barsFor(context.c), child: Listener(behavior: HitTestBehavior.translucent, onPointerDown: (_) => auth.touched(), child: Cover(child: child!))),
        ),
      );
}

/// What sits on top of the app: the splash, "can't reach Kredo", or the lock screen. The screens underneath stay as they were, so
/// unlocking returns to the same place; they can't be seen, touched or read out while covered.
class Cover extends StatelessWidget {
  final Widget child;
  const Cover({super.key, required this.child});
  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: auth,
        builder: (context, _) {
          final top = switch (auth.status) {
            AuthStatus.loading => Material(color: context.c.page, child: const Center(child: LogoLoader())),
            AuthStatus.unreachable => const UnreachableScreen(),
            AuthStatus.locked => const LockScreen(),
            _ => null,
          };
          return PopScope(
            canPop: top == null,
            child: Stack(fit: StackFit.expand, children: [
              ExcludeSemantics(excluding: top != null, child: ExcludeFocus(excluding: top != null, child: child)),
              // Its own Overlay, because text fields and tooltips in the cover need one.
              if (top != null) Positioned.fill(child: Overlay.wrap(child: top)),
            ]),
          );
        },
      );
}
