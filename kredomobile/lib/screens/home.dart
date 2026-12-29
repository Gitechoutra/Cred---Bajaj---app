/// The signed-in frame, Home, History, Notifications and Search.
library;

import 'dart:async';
import 'dart:math';

import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';
import 'bills.dart';
import 'extras.dart';

// ── Frame: top bar and bottom bar ──
const _tabs = [
  ('/dashboard', 'Home', LucideIcons.house, ['/dashboard/loans', '/dashboard/tracked', '/dashboard/insights']),
  ('/dashboard/cards', 'Cards', LucideIcons.creditCard, <String>[]),
  ('pay', 'Pay', LucideIcons.wallet, ['/dashboard/scanner', '/dashboard/bill-pay', '/dashboard/self-transfer', '/dashboard/autopay']),
  ('/dashboard/rewards', 'Rewards', LucideIcons.gift, <String>[]),
  ('/dashboard/settings', 'Profile', LucideIcons.userRound, ['/dashboard/profile']),
];

class AppShell extends StatefulWidget {
  final String path;
  final Widget child;
  const AppShell({super.key, required this.path, required this.child});
  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> with Loads {
  @override
  Future<void> load() async {
    final r = await auth.api('/notifications');
    if (r.ok) app.setUnread((toNum(r.data['unread']) ?? 0).toInt());
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, path = widget.path;
    bool on((String, String, IconData, List<String>) t) => path == t.$1 || (t.$1 != '/dashboard' && path.startsWith('${t.$1}/')) || t.$4.any(path.startsWith);
    return PopScope(
      // Back goes to Home first, and leaves the app from there.
      canPop: path == '/dashboard' || GoRouter.of(context).canPop(),
      onPopInvokedWithResult: (done, _) => done ? null : context.go('/dashboard'),
      child: Scaffold(
        appBar: AppBar(
          toolbarHeight: 60,
          titleSpacing: 16,
          automaticallyImplyLeading: false,
          backgroundColor: c.surface,
          surfaceTintColor: Colors.transparent,
          elevation: 0,
          shape: Border(bottom: BorderSide(color: c.line)),
          title: GestureDetector(onTap: () => context.go('/dashboard'), child: const Logo(size: 32)),
          actions: [
            _top(LucideIcons.search, 'Search', '/dashboard/search'),
            ListenableBuilder(listenable: app, builder: (_, _) => _top(LucideIcons.bell, app.unread > 0 ? 'Notifications, ${app.unread} new' : 'Notifications', '/dashboard/notifications', badge: app.unread)),
            Padding(
              padding: const EdgeInsets.only(left: 2, right: 12),
              child: Semantics(
                button: true,
                label: 'Account menu',
                excludeSemantics: true,
                child: InkResponse(onTap: () => _account(context), radius: 26, child: SizedBox.square(dimension: 48, child: Center(child: Avatar('${auth.user?['full_name'] ?? ''}', size: 34)))),
              ),
            ),
          ],
        ),
        body: widget.child,
        bottomNavigationBar: Container(
          decoration: BoxDecoration(color: c.surface, border: Border(top: BorderSide(color: c.line))),
          child: SafeArea(
            top: false,
            child: SizedBox(
              height: 66,
              child: Row(children: [
                for (final t in _tabs)
                  if (t.$1 == 'pay') Expanded(child: _payButton(context, on(t))) else Expanded(
                    child: Semantics(
                      button: true,
                      selected: on(t),
                      child: InkWell(
                        onTap: () => context.go(t.$1),
                        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                          AnimatedContainer(
                            duration: context.calm ? Duration.zero : Motion.fast,
                            curve: Motion.ease,
                            width: on(t) ? 52 : 34,
                            height: 32,
                            decoration: BoxDecoration(color: on(t) ? c.accentSoft : Colors.transparent, borderRadius: BorderRadius.circular(16)),
                            child: Icon(t.$3, size: 21, color: on(t) ? c.accent : c.muted),
                          ),
                          const Gap(3),
                          MediaQuery.withClampedTextScaling(maxScaleFactor: 1.15, child: T(t.$2, size: 11.5, w: 600, color: on(t) ? c.accent : c.muted, max: 1)),
                        ]),
                      ),
                    ),
                  ),
              ]),
            ),
          ),
        ),
      ),
    );
  }

  /// The raised centre button: opens the Pay sheet.
  Widget _payButton(BuildContext context, bool active) {
    final c = context.c;
    return Semantics(
      button: true,
      selected: active,
      label: 'Pay',
      excludeSemantics: true,
      child: InkResponse(
        onTap: () => openPaySheet(context),
        radius: 34,
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          // Same footprint as the other tabs; the circle rises above the bar without changing its height.
          SizedBox(
            height: 32,
            child: OverflowBox(
              maxHeight: 50,
              alignment: Alignment.bottomCenter,
              child: Container(
                width: 50,
                height: 50,
                decoration: BoxDecoration(
                  color: c.primary,
                  shape: BoxShape.circle,
                  border: Border.all(color: c.surface, width: 3),
                  boxShadow: c.dark ? null : const [BoxShadow(color: Color(0x290A0F0D), blurRadius: 14, offset: Offset(0, 6), spreadRadius: -4)],
                ),
                child: Icon(LucideIcons.wallet, size: 22, color: c.onPrimary),
              ),
            ),
          ),
          const Gap(3),
          MediaQuery.withClampedTextScaling(maxScaleFactor: 1.15, child: T('Pay', size: 11.5, w: 600, color: active ? c.accent : c.muted, max: 1)),
        ]),
      ),
    );
  }

  Widget _top(IconData icon, String label, String to, {int badge = 0}) => IconButton(
        onPressed: () => context.push(to),
        tooltip: label,
        icon: Badge(isLabelVisible: badge > 0, label: Text(badge > 9 ? '9+' : '$badge'), backgroundColor: KColors.danger, textColor: Colors.white, child: Icon(icon, size: 21, color: context.c.muted)),
      );

  void _account(BuildContext context) {
    final u = auth.user ?? const {};
    showSheet<void>(context, title: '${u['full_name'] ?? ''}', subtitle: [u['mobile_number'], u['email']].where((x) => x != null && '$x'.isNotEmpty).join('\n'), builder: (sheet) {
      Widget go(IconData i, String label, String to) => LineItem(leading: Icon(i, size: 19, color: sheet.c.muted), title: label, arrow: true, onTap: () {
            Navigator.pop(sheet);
            context.push(to);
          });
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        go(LucideIcons.settings, 'Settings', '/dashboard/settings'),
        go(LucideIcons.history, 'History', '/dashboard/history'),
        go(LucideIcons.gift, 'Rewards & offers', '/dashboard/rewards'),
        go(LucideIcons.chartColumn, 'Insights', '/dashboard/insights'),
        go(LucideIcons.landmark, 'Loans & EMIs', '/dashboard/loans'),
        go(LucideIcons.lifeBuoy, 'Help & support', '/dashboard/help'),
        const Gap(12),
        const Muted('Theme', size: 12, w: 600),
        const Gap(8),
        const ThemePicker(),
        const Gap(14),
        KButton('Sign out', kind: 'secondary', icon: LucideIcons.logOut, full: true, onTap: () {
          Navigator.pop(sheet);
          auth.logout();
        }),
      ]);
    });
  }
}

class Avatar extends StatelessWidget {
  final String name;
  final double size;
  const Avatar(this.name, {super.key, this.size = 40});
  @override
  Widget build(BuildContext context) => CircleAvatar(
      radius: size / 2,
      backgroundColor: context.c.primary,
      child: T(name.split(RegExp(r'[\s@.]+')).where((p) => p.isNotEmpty).take(2).map((p) => p[0]).join().toUpperCase(), size: size * 0.36, w: 700, color: context.c.onPrimary));
}

class ThemePicker extends StatelessWidget {
  const ThemePicker({super.key});
  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
        valueListenable: themeChoice,
        builder: (_, mode, _) => Segmented(full: true, value: mode.name, tabs: const [('system', 'System'), ('light', 'Light'), ('dark', 'Dark')], onChanged: (v) => themeChoice.choose(ThemeMode.values.byName(v))),
      );
}

// ── Home ──
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with Loads {
  List<Json>? cards, recent, saved;
  Json? money, overview, transfer, catalogue;
  bool moneyFailed = false, billsFailed = false;

  @override
  Future<void> load() => Future.wait([
        auth.api('/dashboard').then((r) => put(() {
              moneyFailed = !r.ok;
              if (r.ok) money = r.data;
            })),
        auth.api('/cards').then((r) => put(() => cards = jsonList(r.data['cards']))),
        auth.api('/activity?per_page=4').then((r) => put(() => recent = jsonList(r.data['items']))),
        auth.api('/card-transfers/config').then((r) => put(() => transfer = r.ok ? r.data : {'available': false})),
        auth.api('/bills/overview').then((r) => put(() => overview = r.ok ? r.data : {})),
        auth.api('/bills/saved').then((r) => put(() => saved = jsonList(r.data['billers']))),
        BillCatalogue.get().then((r) => put(() {
              billsFailed = r == null;
              catalogue = r ?? catalogue;
            })),
      ]);

  @override
  Widget build(BuildContext context) {
    final c = context.c, now = DateTime.now();
    final hello = now.hour < 12 ? 'Good morning' : now.hour < 17 ? 'Good afternoon' : 'Good evening';
    return KPage(onRefresh: load, gap: 28, children: [
      Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Muted('$hello,'),
            Heading(auth.firstName.isEmpty ? 'Welcome back' : auth.firstName, size: 26),
            MemberLine(rewards: (money?['rewards'] as Map?)?.cast<String, dynamic>(), failed: moneyFailed),
          ]),
        ),
        Muted('${weekdays[now.weekday - 1]}, ${now.day} ${months[now.month - 1]}', size: 13),
      ]),
      QuickActions(cards: cards),
      if (money != null || !moneyFailed) DueSlip(money: money, cards: cards),
      CardsCarousel(cards: cards),
      const ReminderCard(),
      BillsHome(catalogue: catalogue, failed: billsFailed, overview: overview, saved: saved ?? const []),
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Heading('Money transfer'),
        const Gap(14),
        IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(child: _cardsTile(c)),
            const Gap(12),
            Expanded(
              child: _Tile(icon: LucideIcons.landmark, label: 'Transfer to self', to: '/dashboard/self-transfer', children: [
                const T('Card → your bank', size: 17, w: 800, h: 1.15),
                const Gap(4),
                if (transfer == null) const Bone(14) else transfer!['available'] == true ? const Muted('To your own verified bank account', size: 12) : T('Not available yet', size: 12, w: 600, color: c.warningFg),
              ]),
            ),
          ]),
        ),
      ]),
      if (money != null || !moneyFailed) _yourMoney(c),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [const Expanded(child: Heading('Recent activity')), KButton('History', kind: 'link', trailing: LucideIcons.arrowRight, onTap: () => context.go('/dashboard/history'))]),
          if (recent == null) const Bone(60) else if (recent!.isEmpty) const Muted('No payments yet.') else Lined([for (final i in recent!) MoneyRow(i)]),
        ]),
      ),
    ]);
  }

  Widget _cardsTile(KColors c) {
    final list = cards;
    if (list == null) return const _Tile(icon: LucideIcons.creditCard, label: 'Cards', to: '/dashboard/cards', children: [Bone(26)]);
    final known = list.where((x) => x['outstanding'] != null).toList();
    final total = known.fold<num>(0, (n, x) => n + (toNum(x['outstanding']) ?? 0));
    final due = list.where((x) => x['bill'] != null && x['bill']['status'] != 'PAID').toList()..sort((a, b) => '${a['bill']['due_date']}'.compareTo('${b['bill']['due_date']}'));
    final first = list.where((x) => x['is_primary'] == true).firstOrNull ?? list.firstOrNull;
    Widget last;
    if (due.isNotEmpty) {
      final b = due.first['bill'], d = (toNum(b['days_left']) ?? 0).toInt();
      last = T('${inr(b['remaining'])} due · ${due.first['provider']['short_name']} · ${d < 0 ? 'overdue' : d == 0 ? 'today' : 'in ${d}d'}', size: 12, w: 600, color: d < 0 ? c.dangerFg : d <= 5 ? c.warningFg : c.muted);
    } else {
      last = Muted(first == null ? 'Link a card to track its bills' : 'Primary · ${first['provider']['short_name']} ${first['masked_number']}', size: 12);
    }
    return _Tile(icon: LucideIcons.creditCard, label: 'Cards', to: '/dashboard/cards', children: [
      Row(crossAxisAlignment: CrossAxisAlignment.baseline, textBaseline: TextBaseline.alphabetic, children: [T('${list.length}', size: 27, w: 800), const Gap(6), Flexible(child: Muted(list.length == 1 ? 'card linked' : 'cards linked', size: 13, max: 1))]),
      if (known.isNotEmpty) Mixed([B(inr(total)), ' outstanding'], size: 13),
      const Gap(2),
      last,
    ]);
  }

  Widget _yourMoney(KColors c) {
    final d = money;
    Widget grid(List<Widget> xs) => Column(children: [
          for (var i = 0; i < xs.length; i += 2)
            Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 12), child: IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Expanded(child: xs[i]), const Gap(12), Expanded(child: xs[i + 1])]))),
        ]);
    List<Widget> tiles;
    if (d == null) {
      tiles = const [Bone(128), Bone(128), Bone(128), Bone(128)];
    } else {
      final k = d['cards'], l = d['loans'], s = d['spend'], r = d['rewards'];
      Widget tile(String to, IconData icon, String label, String value, String sub, {bool alert = false}) => KCard(
            pad: const EdgeInsets.all(15),
            onTap: () => context.push(to),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              IconTile(icon, size: 36),
              const Gap(12),
              Muted(label, size: 12),
              const Gap(2),
              FittedBox(fit: BoxFit.scaleDown, child: T(value, size: 19, w: 800, ls: -0.4)),
              const Gap(2),
              T(sub, size: 12, w: alert ? 600 : 400, color: alert ? c.dangerFg : c.muted, h: 1.3),
            ]),
          );
      final loans = toNum(l['count']) ?? 0, late = toNum(l['overdue']) ?? 0, offers = toNum(r['offers']) ?? 0;
      tiles = [
        tile('/dashboard/cards', LucideIcons.creditCard, 'Card outstanding', k['outstanding'] == null ? '—' : inr(k['outstanding']),
            k['available_credit'] != null ? '${inr(k['available_credit'])} available credit' : (toNum(k['count']) ?? 0) > 0 ? "Add credit limits to see what's available" : 'Link a card'),
        tile('/dashboard/loans', LucideIcons.landmark, 'Loans & EMIs', loans > 0 ? inr(l['outstanding']) : '—', loans > 0 ? (late > 0 ? '$late overdue' : '${inr(l['monthly_emi'])} a month') : 'Add a loan or EMI', alert: late > 0),
        tile('/dashboard/insights', LucideIcons.chartColumn, 'Spent this month', inr(s['month']),
            (toNum(s['previous']) ?? 0) > 0 ? '${inr(s['previous'])} last month' : d['credit_score'] != null ? 'Credit score ${d['credit_score']['score']}' : 'See insights'),
        tile('/dashboard/rewards', LucideIcons.gift, 'Kredo Coins', groupIn(toNum(r['points']) ?? 0), offers > 0 ? '${plural(offers, 'offer')} for you' : 'Coins, coupons and invites'),
      ];
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [const Heading('Your money'), const Gap(14), grid(tiles)]);
  }
}

class _Tile extends StatelessWidget {
  final IconData icon;
  final String label, to;
  final List<Widget> children;
  const _Tile({required this.icon, required this.label, required this.to, required this.children});
  @override
  Widget build(BuildContext context) => KCard(
        pad: const EdgeInsets.all(16),
        onTap: () => context.push(to),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [IconTile(icon), const Spacer(), Icon(LucideIcons.arrowUpRight, size: 16, color: context.c.subtle)]),
          const Gap(16),
          T(label.toUpperCase(), size: 11, w: 600, ls: 1.2, color: context.c.muted),
          const Gap(4),
          ...children,
        ]),
      );
}

/// What you owe: one dark card with the total, each due as its own tile, and one button that pays the soonest.
class DueSlip extends StatelessWidget {
  final Json? money;
  final List<Json>? cards;
  const DueSlip({super.key, required this.money, required this.cards});
  static const _mint = Color(0xFF00D9A3), _ink = Color(0xFF04120C), _soft = Color(0xB3E6F2EC), _faint = Color(0x80E6F2EC);
  static const _late = Color(0xFFFF7A59), _soon = Color(0xFFFFC266), _calm = Color(0xFF7FE3C4);

  /// Where a due is paid. A card bill opens the pay form for that card; loan EMIs are recorded, not paid, in Kredo.
  String _target(Json x) {
    if (x['type'] == 'CARD_BILL') {
      for (final k in cards ?? const <Json>[]) {
        if (x['title'] == '${k['provider']['name']} card •••• ${k['last4']}') return payCardPath(k);
      }
    }
    return '${x['path']}';
  }

  static String _amount(dynamic v) => fmtINR(v, decimals: (toNum(v) ?? 0) % 1 == 0 ? 0 : 2);
  static Color _tone(int d) => d <= 1 ? _late : d <= 7 ? _soon : _calm;
  static IconData _icon(Json x) => switch (x['type']) {
        'CARD_BILL' => LucideIcons.creditCard,
        'TRACKED_LOAN' => LucideIcons.landmark,
        _ => LucideIcons.receipt,
      };

  Widget _tile(BuildContext context, Json x) {
    final d = (toNum(x['days_left']) ?? 0).toInt(), tone = _tone(d);
    // Small phones or large text: drop the icon so the name, due date and amount keep their room.
    final narrow = MediaQuery.sizeOf(context).width / MediaQuery.textScalerOf(context).scale(1) < 340;
    final title = '${x['title']}'.replaceAll(' card ••••', ' ••');
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Material(
        color: const Color(0x0FFFFFFF),
        borderRadius: BorderRadius.circular(18),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => context.push(_target(x)),
          child: Container(
            constraints: const BoxConstraints(minHeight: 66),
            decoration: BoxDecoration(borderRadius: BorderRadius.circular(18), border: Border.all(color: const Color(0x1AFFFFFF))),
            child: Row(children: [
              Container(width: 4, height: 66, color: tone),
              const Gap(12),
              if (!narrow) ...[
                Container(
                  width: 40, height: 40,
                  decoration: BoxDecoration(color: tone.withValues(alpha: 0.14), borderRadius: BorderRadius.circular(12)),
                  child: Icon(_icon(x), size: 19, color: tone),
                ),
                const Gap(12),
              ],
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    T(title, size: 15, w: 700, color: Colors.white, max: 1),
                    const Gap(5),
                    Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
                      Flexible(
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                          decoration: BoxDecoration(color: tone.withValues(alpha: 0.14), borderRadius: BorderRadius.circular(99)),
                          child: T(narrow ? (d < 0 ? 'Overdue' : d == 0 ? 'Due today' : 'In ${d}d') : dueLabel(d), size: 11.5, w: 700, color: tone, max: 1),
                        ),
                      ),
                      const Gap(8),
                      T(x['amount'] == null ? '—' : _amount(x['amount']), size: 15.5, w: 800, color: Colors.white),
                    ]),
                  ]),
                ),
              ),
              const Gap(6),
              const Icon(LucideIcons.chevronRight, size: 16, color: _faint),
              const Gap(10),
            ]),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final d = money;
    if (d == null) return const Bone(280, radius: 26);
    final dues = jsonList(d['dues']), count = (toNum(d['dues_total']) ?? dues.length).toInt(), late = (toNum(d['overdue']) ?? 0).toInt();
    final known = dues.where((x) => x['amount'] != null).toList(), blank = dues.length - known.length;
    final total = known.fold<num>(0, (n, x) => n + (toNum(x['amount']) ?? 0));
    final next = dues.where((x) => x['type'] != 'TRACKED_LOAN').firstOrNull ?? dues.firstOrNull;
    final soonest = dues.isEmpty ? null : (toNum(dues.first['days_left']) ?? 0).toInt();
    final big = kText(size: 40, w: 900, color: Colors.white, spacing: -1.4, height: 1.1);
    final label = next == null ? 'Add or pay a bill' : '${next['type'] == 'TRACKED_LOAN' ? 'Open' : 'Pay'} ${'${next['title']}'.replaceAll(RegExp(r' card •••• \d{4}$'), '')}';

    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(22),
        // Kredo's forest statement panel: the same deep green in both themes (website: .statement).
        gradient: const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xFF0A3326), Color(0xFF062219), Color(0xFF03120D)]),
        border: Border.all(color: const Color(0x0FFFFFFF)),
        boxShadow: const [BoxShadow(color: Color(0x5900110A), blurRadius: 30, offset: Offset(0, 16), spreadRadius: -10)],
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(18, 20, 18, 18),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              const Icon(LucideIcons.wallet, size: 15, color: _calm),
              const Gap(7),
              Expanded(child: T(dues.isNotEmpty && count > dues.length ? 'NEXT ${dues.length} BILLS DUE' : 'TOTAL DUE', size: 12, w: 700, ls: 1.4, color: _calm)),
              if (late > 0)
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
                  decoration: BoxDecoration(color: _late.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(99), border: Border.all(color: _late.withValues(alpha: 0.4))),
                  child: T('$late overdue', size: 11.5, w: 700, color: _late),
                ),
            ]),
            const Gap(8),
            if (dues.isEmpty) ...[
              Text('Nothing due', style: big.copyWith(fontSize: 32)),
              const Gap(6),
              const T('Add your card bills and billers to see everything you owe here.', size: 13, color: _soft, h: 1.4),
            ] else ...[
              if (known.isEmpty) Text('Amount not added', style: big.copyWith(fontSize: 28)) else CountUp(total, format: (v) => v == total ? _amount(total) : inr(v), style: big),
              const Gap(4),
              T(
                [
                  plural(count, 'bill'),
                  if (soonest != null) soonest < 0 ? 'oldest ${plural(-soonest, 'day')} overdue' : soonest == 0 ? 'next due today' : 'next in ${plural(soonest, 'day')}',
                  if (blank > 0 && known.isNotEmpty) '${blank == 1 ? '1 has' : '$blank have'} no amount yet',
                ].join(' · '),
                size: 13, color: _soft,
              ),
              const Gap(6),
              for (final x in dues.take(4)) _tile(context, x),
              if (count > min(4, dues.length))
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    onPressed: () => context.push('/dashboard/insights'),
                    style: TextButton.styleFrom(padding: const EdgeInsets.only(top: 12), minimumSize: const Size(44, 44), tapTargetSize: MaterialTapTargetSize.padded),
                    child: Row(mainAxisSize: MainAxisSize.min, children: [T('See all $count', w: 700, color: _mint), const Gap(4), const Icon(LucideIcons.arrowRight, size: 15, color: _mint)]),
                  ),
                ),
            ],
            const Gap(16),
            Material(
              color: _mint,
              borderRadius: BorderRadius.circular(18),
              clipBehavior: Clip.antiAlias,
              child: InkWell(
                onTap: () => context.push(next == null ? '/dashboard/bill-pay' : _target(next)),
                child: Container(
                  constraints: const BoxConstraints(minHeight: 56),
                  padding: const EdgeInsets.symmetric(horizontal: 18),
                  decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Color(0xFF00A67D), width: 3))),
                  child: Row(children: [
                    Expanded(child: T(label, size: 16, w: 800, color: _ink, max: 1)),
                    if (next?['amount'] != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: T(_amount(next!['amount']), size: 16, w: 800, color: _ink)),
                    Container(
                      width: 30, height: 30,
                      decoration: const BoxDecoration(color: Color(0x2604120C), shape: BoxShape.circle),
                      child: Icon(next == null ? LucideIcons.plus : LucideIcons.arrowRight, size: 17, color: _ink),
                    ),
                  ]),
                ),
              ),
            ),
          ]),
        ),
      ]),
    );
  }
}

/// Bills, card bills and EMIs by due date.
class DueList extends StatelessWidget {
  final List<Json> dues;
  const DueList(this.dues, {super.key});
  @override
  Widget build(BuildContext context) => Lined([
        for (final x in dues)
          Builder(builder: (_) {
            final d = (toNum(x['days_left']) ?? 0).toInt();
            return LineItem(
              leading: const IconTile(LucideIcons.calendarClock),
              title: '${x['title']}',
              sub: '${x['kind']} · ${fmtDate(x['due_date'])}',
              trailing: Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                if (x['amount'] != null) Padding(padding: const EdgeInsets.only(bottom: 4), child: T(fmtINR(x['amount']), w: 600)),
                Pill(dueLabel(d), tone: d <= 0 ? 'danger' : d <= 5 ? 'warning' : 'neutral'),
              ]),
              onTap: () => context.push('${x['path']}'),
            );
          }),
      ]);
}

// ── Notifications ──
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> with Loads {
  Json? d;
  String error = '';
  @override
  Future<void> load() async {
    final r = await auth.api('/notifications');
    if (!r.ok) return put(() => error = r.message);
    put(() {
      error = '';
      d = r.data; // keeps the "new" dots from this load
    });
    if ((toNum(r.data['unread']) ?? 0) > 0) await auth.post('/notifications/read', {'all': true});
    app.setUnread(0);
  }

  @override
  Widget build(BuildContext context) {
    final dues = jsonList(d?['dues']), list = jsonList(d?['notifications']), c = context.c;
    return KPage(back: ('/dashboard', 'Home'), title: 'Notifications', onRefresh: load, children: [
      if (error.isNotEmpty) LoadError(error, load)
      else if (d == null) const Bone(240)
      else if (dues.isEmpty && list.isEmpty) const Empty(icon: LucideIcons.bell, title: "You're all caught up", text: 'Payments, refunds and due dates appear here.')
      else ...[
        if (dues.isNotEmpty) KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [const Heading('Due soon'), DueList(dues)])),
        if (list.isNotEmpty)
          KCard(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Heading('Recent'),
              Lined([
                for (final n in list)
                  InkWell(
                    onTap: n['path'] == null ? null : () => context.push('${n['path']}'),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 12),
                      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Container(margin: const EdgeInsets.only(top: 6, right: 12), width: 8, height: 8, decoration: BoxDecoration(shape: BoxShape.circle, color: n['read'] == true ? Colors.transparent : c.primary)),
                        Expanded(
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            T('${n['title']}', w: 600),
                            if ('${n['body'] ?? ''}'.isNotEmpty) Muted('${n['body']}'),
                            const Gap(2),
                            T(timeAgo(n['created_at']), size: 12, color: c.subtle),
                          ]),
                        ),
                        if (n['path'] != null) Icon(LucideIcons.chevronRight, size: 16, color: c.subtle),
                      ]),
                    ),
                  ),
              ]),
            ]),
          ),
      ],
    ]);
  }
}

// ── History ──
class HistoryScreen extends StatefulWidget {
  final String tab, cardId;
  const HistoryScreen({super.key, required this.tab, required this.cardId});
  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  static const _kinds = {'all': '', 'bills': 'BILL', 'transfers': 'TRANSFER', 'loans': 'LOAN'};
  late String tab = _kinds.containsKey(widget.tab) || widget.tab == 'scan' ? widget.tab : 'all', card = widget.cardId;
  final _scroll = ScrollController();
  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => KPage(title: 'History', text: 'Your complete payment and transaction history.', controller: _scroll, onRefresh: () async => app.reload(), children: [
        Segmented(value: tab, tabs: const [('all', 'All'), ('bills', 'Bills'), ('transfers', 'Transfers'), ('loans', 'Loans'), ('scan', 'Scans')], onChanged: (t) => setState(() => tab = t)),
        if (card.isNotEmpty && tab != 'scan') Note(text: 'Showing payments made with one card.', action: KButton('Show all', kind: 'secondary', small: true, onTap: () => setState(() => card = ''))),
        KCard(pad: const EdgeInsets.all(14), child: tab == 'scan' ? const _Scans() : Transactions(key: ValueKey('$tab$card'), kind: _kinds[tab]!, cardId: card)),
      ]);
}

class _Scans extends StatefulWidget {
  const _Scans();
  @override
  State<_Scans> createState() => _ScansState();
}

class _ScansState extends State<_Scans> with Loads {
  List<Json>? rows;
  String error = '';
  @override
  Future<void> load() async {
    final r = await auth.api('/scan/payments?limit=100');
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) rows = jsonList(r.data['payments']);
    });
  }

  @override
  Widget build(BuildContext context) {
    if (error.isNotEmpty) return LoadError(error, load);
    if (rows == null) return const Bones(2, 56);
    if (rows!.isEmpty) return const Empty(icon: LucideIcons.scanLine, title: 'No scans yet', text: 'UPI codes you scan and open in your UPI app are listed here.');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Lined([
        for (final r in rows!)
          LineItem(
            leading: const IconTile(LucideIcons.scanLine),
            title: '${r['payee_name'] ?? r['payee_vpa']}',
            sub: '${r['payee_vpa']}',
            mono: true,
            below: const Align(alignment: Alignment.centerLeft, child: Pill('Opened in UPI app')),
            trailing: AmountBlock(r['amount'] == null ? '—' : fmtINR(r['amount']), fmtDateTime(r['created_at'])),
          ),
      ]),
      const Gap(12),
      const Muted("These payments are completed in your UPI app, so Kredo doesn't know their final status.", size: 12),
    ]);
  }
}

/// Every transaction, with search, filters, CSV download and paging.
class Transactions extends StatefulWidget {
  final String kind, cardId;
  const Transactions({super.key, this.kind = '', this.cardId = ''});
  @override
  State<Transactions> createState() => _TransactionsState();
}

class _TransactionsState extends State<Transactions> with Loads {
  static const _empty = {
    '': ('No transactions yet', 'Bill payments, transfers, scans and loan payments appear here.'),
    'BILL': ('No bill payments yet', 'Bills you pay from Bills & Payments appear here with their receipts.'),
    'TRANSFER': ('No transfers yet', 'Transfers from your credit card to your bank account appear here.'),
    'LOAN': ('No loan payments recorded', 'EMIs and prepayments you record on your loans appear here.'),
  };
  static const _views = {'all': '', 'spent': 'SUCCESSFUL', 'refunds': 'REFUND_INITIATED,PARTIALLY_REFUNDED,REFUNDED'};
  Map<String, String> f = {};
  String view = 'all', layout = 'list';
  final Set<String> shut = {};
  bool open = false, more = false;
  Json? data;
  List<Json> rows = [];
  String error = '';
  Timer? _wait;
  int _turn = 0;

  @override
  void dispose() {
    _wait?.cancel();
    super.dispose();
  }

  String get query => Uri(queryParameters: {
        if (widget.kind.isNotEmpty) 'kind': widget.kind,
        if (widget.cardId.isNotEmpty) 'card_id': widget.cardId,
        if (_views[view]!.isNotEmpty) 'status': _views[view]!,
        for (final e in f.entries)
          if (e.value.trim().isNotEmpty) e.key: e.value.trim(),
      }).query;
  int get active => f.entries.where((e) => e.key != 'q' && e.value.isNotEmpty).length;

  /// Loaded transactions grouped by category; each group opens and closes.
  Widget _groups() {
    final c = context.c, groups = <String, (String, String?, List<Json>)>{};
    for (final t in rows) {
      final k = '${t['category'] ?? 'OTHER'}';
      final g = groups[k] ??= ('${t['category_name'] ?? 'Other'}', t['emoji'] as String?, <Json>[]);
      g.$3.add(t);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final e in groups.entries)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Container(
            decoration: BoxDecoration(border: Border.all(color: c.line), borderRadius: BorderRadius.circular(14)),
            clipBehavior: Clip.antiAlias,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Semantics(
                button: true,
                expanded: !shut.contains(e.key),
                child: InkWell(
                  onTap: () => setState(() => shut.contains(e.key) ? shut.remove(e.key) : shut.add(e.key)),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                    child: Row(children: [
                      IconTile(LucideIcons.receiptText, emoji: e.value.$2, size: 32),
                      const Gap(10),
                      Expanded(child: T(e.value.$1, w: 600)),
                      Pill('${e.value.$3.length}'),
                      const Gap(6),
                      AnimatedRotation(turns: shut.contains(e.key) ? 0 : 0.5, duration: context.calm ? Duration.zero : Motion.fast, curve: Motion.ease, child: Icon(LucideIcons.chevronDown, size: 18, color: c.muted)),
                    ]),
                  ),
                ),
              ),
              if (!shut.contains(e.key)) Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: Lined([for (final t in e.value.$3) MoneyRow(t)])),
            ]),
          ),
        ),
    ]);
  }

  @override
  Future<void> load([int page = 1]) async {
    final turn = ++_turn, q = query;
    final r = await auth.api('/transactions?per_page=20&page=$page${q.isEmpty ? '' : '&$q'}');
    if (turn != _turn) return; // a newer search has started
    put(() {
      more = false;
      if (!r.ok) {
        error = r.message;
        return;
      }
      error = '';
      data = r.data;
      final got = jsonList(r.data['transactions']);
      rows = page == 1 ? got : [...rows, ...got];
    });
  }

  void set(String k, String v) {
    setState(() => f = {...f, k: v});
    _wait?.cancel();
    _wait = Timer(const Duration(milliseconds: 280), load);
  }

  @override
  Widget build(BuildContext context) {
    final q = query, d = data;
    List<Option> opts(String key, String label) => [('', 'Any'), for (final x in jsonList(d?[key])) ('${x['code']}', '${x[label]}')];
    Widget pair(Widget a, Widget b) => Padding(padding: const EdgeInsets.only(top: 12), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: a), const Gap(10), Expanded(child: b)]));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Segmented(full: true, value: view, tabs: const [('all', 'All'), ('spent', 'Spent'), ('refunds', 'Refunds')], onChanged: (v) {
        setState(() => view = v);
        load();
      }),
      const Gap(10),
      SearchField(value: f['q'] ?? '', placeholder: 'Search merchant, category or amount', onChanged: (v) => set('q', v)),
      const Gap(10),
      Row(children: [
        // Filters and Download wrap onto two lines on a small phone with large text.
        Expanded(
          child: Wrap(spacing: 8, runSpacing: 8, children: [
            KButton('Filters${active > 0 ? ' ($active)' : ''}', kind: 'secondary', small: true, icon: LucideIcons.slidersHorizontal, onTap: () => setState(() => open = !open)),
            ExportButton(
                query: q,
                count: rows.isEmpty ? 0 : (toNum(d?['total']) ?? rows.length).toInt(),
                filtered: active > 0 || (f['q'] ?? '').trim().isNotEmpty || view != 'all' || widget.kind.isNotEmpty || widget.cardId.isNotEmpty),
          ]),
        ),
        Semantics(
          button: true,
          label: layout == 'list' ? 'Group by category' : 'Show as a list',
          excludeSemantics: true,
          child: IconButton(
            tooltip: layout == 'list' ? 'By category' : 'List',
            onPressed: () => setState(() => layout = layout == 'list' ? 'groups' : 'list'),
            icon: Icon(layout == 'list' ? LucideIcons.layoutGrid : LucideIcons.list, size: 19, color: context.c.muted),
          ),
        ),
      ]),
      if (open)
        Container(
          margin: const EdgeInsets.only(top: 12),
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
          decoration: BoxDecoration(color: context.c.surface2, border: Border.all(color: context.c.line), borderRadius: BorderRadius.circular(16)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            pair(KSelect(label: 'Status', value: f['status'] ?? '', options: opts('statuses', 'label'), onChanged: (v) => set('status', v)), KSelect(label: 'Type', value: f['category'] ?? '', options: opts('categories', 'name'), onChanged: (v) => set('category', v))),
            pair(KDate(label: 'From', value: f['from'] ?? '', placeholder: 'Any', optional: true, last: DateTime.now(), onChanged: (v) => set('from', v)), KDate(label: 'To', value: f['to'] ?? '', placeholder: 'Any', optional: true, last: DateTime.now(), onChanged: (v) => set('to', v))),
            pair(MoneyField(label: 'Min', value: f['min'] ?? '', onChanged: (v) => set('min', v.replaceAll(',', ''))), MoneyField(label: 'Max', value: f['max'] ?? '', onChanged: (v) => set('max', v.replaceAll(',', '')))),
            if (active > 0) KButton('Clear filters', kind: 'link', onTap: () {
              setState(() => f = {'q': f['q'] ?? ''});
              load();
            }),
          ]),
        ),
      const Gap(14),
      if (error.isNotEmpty) LoadError(error, load)
      else if (d == null) const Bones(3, 56)
      else if (rows.isEmpty)
        active > 0 || (f['q'] ?? '').isNotEmpty
            ? const Empty(icon: LucideIcons.search, title: 'No transactions match', text: 'Try different words or clear the filters.')
            : view != 'all'
            ? Empty(icon: LucideIcons.receiptText, title: view == 'spent' ? 'No successful payments yet' : 'No refunds', text: view == 'spent' ? 'Payments that went through appear here.' : 'Refunds of failed or cancelled payments appear here.')
            : Empty(icon: LucideIcons.receiptText, title: _empty[widget.kind]!.$1, text: _empty[widget.kind]!.$2)
      else ...[
        Muted('${plural(toNum(d['total']) ?? rows.length, 'transaction')}${(toNum(d['successful_total']) ?? 0) > 0 ? ' · ${fmtINR(d['successful_total'])} successful' : ''}', size: 12),
        if (layout == 'groups') _groups() else Lined([for (final t in rows) MoneyRow(t)]),
        if ((toNum(d['page']) ?? 1) < (toNum(d['pages']) ?? 1))
          Center(child: KButton('Load more', kind: 'secondary', small: true, loading: more, onTap: () {
            setState(() => more = true);
            load((toNum(d['page']) ?? 1).toInt() + 1);
          })),
      ],
    ]);
  }
}

// ── Search ──
const _actions = [
  ('Scan & pay', 'scan qr upi scanner pay', '/dashboard/scanner', LucideIcons.scanLine),
  ('Bills & Payments', 'bills pay recharge electricity mobile dth fastag rent fees subscription credit card bill', '/dashboard/bill-pay', LucideIcons.receiptText),
  ('Linked cards', 'cards credit card primary remove', '/dashboard/cards', LucideIcons.creditCard),
  ('Link a credit card', 'add link new card bank', '/dashboard/cards', LucideIcons.plus),
  ('Payment history', 'history transactions receipts payments', '/dashboard/history', LucideIcons.history),
  ('Edit profile', 'profile name email account', '/dashboard/settings#profile', LucideIcons.userRound),
  ('Change MPIN', 'mpin pin security change', '/dashboard/settings#security', LucideIcons.keyRound),
  ('Biometric unlock', 'biometrics fingerprint face id security', '/dashboard/settings#security', LucideIcons.fingerprintPattern),
  ('Signed-in devices', 'devices sessions sign out logout security', '/dashboard/settings#security', LucideIcons.smartphone),
  ('Notifications', 'notifications bell alerts', '/dashboard/notifications', LucideIcons.bell),
  ('Reminder settings', 'notifications alerts email reminders due', '/dashboard/settings#notifications', LucideIcons.bell),
  ('Transfer to self', 'transfer self bank account card to bank money send move', '/dashboard/self-transfer', LucideIcons.landmark),
  ('Loans & EMIs', 'loans emi calculator prepayment track schedule interest', '/dashboard/loans', LucideIcons.landmark),
  ('Kredo Coins & offers', 'kredo coins rewards points balance history redeem offers coupons cashback refer invite friend referral', '/dashboard/rewards', LucideIcons.gift),
  ('Insights & credit score', 'insights spending credit score cibil utilization analytics', '/dashboard/insights', LucideIcons.chartColumn),
  ('Change password', 'password security change', '/dashboard/settings#security', LucideIcons.keyRound),
  ('Help & support', 'help support contact complaint issue ticket problem refund', '/dashboard/help', LucideIcons.lifeBuoy),
];

class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key});
  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> {
  String q = '';
  List<Json>? cards, payees, bills;

  @override
  void initState() {
    super.initState();
    Future.wait([auth.api('/cards'), auth.api('/scan/payments?limit=50'), auth.api('/activity?per_page=50')]).then((r) => mounted
        ? setState(() {
            cards = jsonList(r[0].data['cards']);
            payees = jsonList(r[1].data['payments']);
            bills = jsonList(r[2].data['items']).where((i) => i['kind'] == 'BILL').toList();
          })
        : null);
  }

  @override
  Widget build(BuildContext context) {
    final words = q.trim().toLowerCase().split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
    bool hit(List<dynamic> xs) => words.every(xs.where((x) => x != null).join(' ').toLowerCase().contains);
    Widget group(String title, List<Widget> rows) => rows.isEmpty
        ? const SizedBox.shrink()
        : KCard(pad: const EdgeInsets.fromLTRB(14, 14, 14, 4), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Eyebrow('$title · ${rows.length}'), Lined(rows)]));
    Widget result() {
      if (cards == null) return const Bones(3, 56);
      final a = [for (final x in _actions) if (hit([x.$1, x.$2])) LineItem(leading: IconTile(x.$4, size: 36), title: x.$1, onTap: () => context.push(x.$3))];
      final k = [
        for (final x in cards!)
          if (hit([x['provider']['name'], x['provider']['short_name'], x['last4'], x['provider']['card_product_name'], 'card']))
            LineItem(leading: BankLogo((x['provider'] as Map).cast<String, dynamic>(), size: 36), title: '${x['provider']['name']} ${x['masked_number']}', sub: x['is_primary'] == true ? 'Primary card' : 'Linked card', onTap: () => context.push('/dashboard/cards')),
      ];
      final b = [for (final x in bills!) if (hit([x['title'], x['subtitle'], x['amount'], x['status_label'], x['ref'], 'bill payment'])) MoneyRow(x)];
      final p = [
        for (final x in payees!)
          if (hit([x['payee_name'], x['payee_vpa'], x['amount']]))
            LineItem(leading: const IconTile(LucideIcons.scanLine, size: 36), title: '${x['payee_name'] ?? x['payee_vpa']}', sub: '${x['payee_vpa']}', trailing: T(x['amount'] == null ? '—' : fmtINR(x['amount'])), onTap: () => context.push('/dashboard/history?tab=scan')),
      ];
      if (a.isEmpty && k.isEmpty && b.isEmpty && p.isEmpty) return Empty(icon: LucideIcons.search, title: 'No results for “${q.trim()}”', text: 'Try a bank name, the last 4 digits of a card, a receipt number or an amount.');
      return Column(children: [for (final g in [group('Actions', a), group('Cards', k), group('Bill payments', b), group('Scanned payees', p)]) if (g is! SizedBox) Padding(padding: const EdgeInsets.only(bottom: 14), child: g)]);
    }

    return KPage(back: ('/dashboard', 'Home'), title: 'Search', text: 'Find cards, bill payments, payees and settings.', children: [
      SearchField(value: q, placeholder: 'e.g. HDFC, receipt number, MPIN', autofocus: true, onChanged: (v) => setState(() => q = v)),
      if (words.isEmpty)
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Eyebrow('Quick links'),
          const Gap(12),
          Wrap(spacing: 8, runSpacing: 8, children: [for (final a in _actions.take(8)) Chipper(a.$1, icon: a.$4, onTap: () => context.push(a.$3))]),
        ])
      else
        result(),
    ]);
  }
}
