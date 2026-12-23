/// The newer member features, matching the website: the Pay sheet, Home's member line, quick actions and card carousel,
/// one card's details and insights, the Kredo Coins store, the reminders card and Scan & pay favourites.
/// Every figure comes from the server; nothing here is made up on the phone.
library;

import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import 'bills.dart' show payCardPath;
import 'cards.dart' show editCardDetails;
import 'home.dart' show Transactions, Avatar;

/// Kredo's motion timings (the same values as the website's tokens).
class Motion {
  static const fast = Duration(milliseconds: 200), mid = Duration(milliseconds: 320), slow = Duration(milliseconds: 560);
  static const ease = Cubic(0.22, 1, 0.36, 1);
}

String coins(dynamic n) => '${groupIn(toNum(n) ?? 0)} Kredo Coin${(toNum(n) ?? 0).abs() == 1 ? '' : 's'}';

// ── Pay sheet ──
const payOptions = [
  ('/dashboard/scanner', 'Scan & pay', 'Scan a UPI QR and pay with your UPI app', LucideIcons.scanLine),
  ('/dashboard/cards/pay', 'Pay card bill', "Pay a credit card bill you've added", LucideIcons.creditCard),
  ('/dashboard/bill-pay', 'Pay bills', 'Mobile, electricity, broadband, DTH and more', LucideIcons.receiptText),
  ('/dashboard/self-transfer', 'Transfer to self', 'From your card to your own bank account', LucideIcons.arrowLeftRight),
];

/// The centre Pay button: every way to pay, each opening its existing screen.
void openPaySheet(BuildContext context) {
  showSheet<void>(
    context,
    title: 'Pay',
    subtitle: 'Choose how you want to pay',
    builder: (sheet) => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final o in payOptions)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: KCard(
              pad: const EdgeInsets.all(12),
              onTap: () {
                Navigator.pop(sheet);
                context.go(o.$1);
              },
              child: Row(
                children: [
                  IconTile(o.$4, size: 44),
                  const Gap(12),
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(o.$2, w: 600), Muted(o.$3, size: 12)]),
                  ),
                  Icon(LucideIcons.chevronRight, size: 16, color: sheet.c.subtle),
                ],
              ),
            ),
          ),
      ],
    ),
  );
}

// ── Due badge ──
/// "X days left" / "Due today" / "Overdue".
Widget dueBadge(dynamic daysLeft) {
  final d = toNum(daysLeft)?.toInt();
  if (d == null) return const SizedBox.shrink();
  if (d < 0) return Pill('Overdue by ${plural(-d, 'day')}', tone: 'danger');
  if (d == 0) return const Pill('Due today', tone: 'danger');
  return Pill('${plural(d, 'day')} left', tone: d <= 5 ? 'warning' : 'neutral');
}

// ── Home additions ──
/// Member since and the Kredo Coins balance.
class MemberLine extends StatelessWidget {
  final Json? rewards;
  final bool failed;
  const MemberLine({super.key, required this.rewards, this.failed = false});
  @override
  Widget build(BuildContext context) {
    final c = context.c, at = DateTime.tryParse('${auth.user?['created_on'] ?? ''}');
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Wrap(
        spacing: 10,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          if (at != null) Muted('Member since ${months[at.month - 1]} ${at.year}', size: 12),
          if (rewards == null && !failed)
            const SizedBox(width: 110, child: Bone(26))
          else if (rewards?['enabled'] == true)
            Semantics(
              button: true,
              label: '${coins(rewards!['points'])}. Open rewards',
              excludeSemantics: true,
              child: InkWell(
                borderRadius: BorderRadius.circular(20),
                onTap: () => context.go('/dashboard/rewards'),
                child: Container(
                  constraints: const BoxConstraints(minHeight: 30),
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: c.surface,
                    borderRadius: BorderRadius.circular(20),
                    border: Border.all(color: c.line),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(LucideIcons.coins, size: 14, color: c.accent),
                      const Gap(6),
                      Flexible(child: T(coins(rewards!['points']), size: 12, w: 700, max: 1)),
                    ],
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Pay now (the most urgent card bill) and three quick actions.
class QuickActions extends StatelessWidget {
  final List<Json>? cards;
  const QuickActions({super.key, required this.cards});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    final due = (cards ?? const <Json>[]).where((k) => k['bill'] != null && k['bill']['status'] != 'PAID').toList()
      ..sort((a, b) => (toNum(a['bill']['days_left']) ?? 0).compareTo(toNum(b['bill']['days_left']) ?? 0));
    final payNow = due.isEmpty ? '/dashboard/cards/pay' : payCardPath(due.first);
    Widget tile(String label, IconData icon, String to, {bool main = false}) => Expanded(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4),
        child: KCard(
          pad: const EdgeInsets.symmetric(vertical: 14, horizontal: 4),
          color: main ? c.primary : null,
          border: main ? c.primary : null,
          onTap: () => context.push(to),
          child: Column(
            children: [
              IconTile(icon, size: 36, bg: main ? Colors.white.withValues(alpha: 0.2) : null, fg: main ? c.onPrimary : null),
              const Gap(8),
              MediaQuery.withClampedTextScaling(
                maxScaleFactor: 1.2,
                child: T(label, size: 12, w: 600, max: 1, color: main ? c.onPrimary : c.fg, align: TextAlign.center),
              ),
            ],
          ),
        ),
      ),
    );
    return Row(
      children: [
        tile('Pay now', LucideIcons.creditCard, payNow, main: true),
        tile('Scan & pay', LucideIcons.scanLine, '/dashboard/scanner'),
        tile('Pay bills', LucideIcons.receiptText, '/dashboard/bill-pay'),
        tile('Rewards', LucideIcons.gift, '/dashboard/rewards'),
      ],
    );
  }
}

/// "Your cards": swipe card by card, with dots and View all.
class CardsCarousel extends StatefulWidget {
  final List<Json>? cards;
  const CardsCarousel({super.key, required this.cards});
  @override
  State<CardsCarousel> createState() => _CardsCarouselState();
}

class _CardsCarouselState extends State<CardsCarousel> {
  // Narrow phones show one whole card; wider ones hint at the next.
  PageController? _made;
  PageController get _pages => _made ??= PageController(viewportFraction: MediaQuery.sizeOf(context).width < 360 ? 1 : 0.9);
  int at = 0;
  @override
  void dispose() {
    _made?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, list = widget.cards;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Expanded(child: Heading('Your cards')),
            KButton('View all', kind: 'link', trailing: LucideIcons.arrowRight, onTap: () => context.go('/dashboard/cards')),
          ],
        ),
        const Gap(12),
        if (list == null)
          const Bone(200)
        else if (list.isEmpty)
          KCard(
            onTap: () => context.go('/dashboard/cards'),
            child: Row(
              children: [
                Icon(LucideIcons.plus, color: c.accent),
                const Gap(10),
                const T('Add your first credit card', w: 600),
              ],
            ),
          )
        else
          LayoutBuilder(
            builder: (context, box) {
              final w = box.maxWidth * (_pages.viewportFraction) - 12;
              return Column(
                children: [
                  SizedBox(
                    height: w / 1.586 + 16 + MediaQuery.textScalerOf(context).scale(58),
                    child: PageView.builder(
                      controller: _pages,
                      padEnds: false,
                      itemCount: list.length,
                      onPageChanged: (i) => setState(() => at = i),
                      itemBuilder: (_, i) {
                        final k = list[i], b = k['bill'];
                        final open = b != null && b['status'] != 'PAID';
                        return Padding(
                          padding: const EdgeInsets.only(right: 12),
                          child: Semantics(
                            button: true,
                            label: 'Card ${i + 1} of ${list.length}, ${k['provider']['name']} ${k['masked_number']}',
                            child: GestureDetector(
                              onTap: () => context.push('/dashboard/cards/${k['card_id']}'),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  CardFace.of(k, holder: '${auth.user?['full_name'] ?? ''}'),
                                  const Gap(10),
                                  Row(
                                    children: [
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment: CrossAxisAlignment.start,
                                          children: [
                                            T('${k['nickname'] ?? k['provider']['short_name']} ${k['masked_number']}', w: 600, max: 1),
                                            Muted(
                                              open
                                                  ? '${fmtINR(b['remaining'])} due'
                                                  : k['is_primary'] == true
                                                  ? 'Primary card'
                                                  : 'No bill due',
                                              size: 12,
                                            ),
                                          ],
                                        ),
                                      ),
                                      if (open) dueBadge(b['days_left']),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                        );
                      },
                    ),
                  ),
                  if (list.length > 1)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          for (var i = 0; i < list.length; i++)
                            GestureDetector(
                              onTap: () => _pages.animateToPage(i, duration: context.calm ? Duration.zero : Motion.mid, curve: Motion.ease),
                              child: Padding(
                                padding: const EdgeInsets.all(6),
                                child: AnimatedContainer(
                                  duration: context.calm ? Duration.zero : Motion.fast,
                                  width: i == at ? 20 : 6,
                                  height: 6,
                                  decoration: BoxDecoration(color: i == at ? c.primary : c.lineStrong, borderRadius: BorderRadius.circular(3)),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                ],
              );
            },
          ),
      ],
    );
  }
}

// ── One card: details and insights ──
class CardInsightsScreen extends StatefulWidget {
  final String id;
  const CardInsightsScreen({super.key, required this.id});
  @override
  State<CardInsightsScreen> createState() => _CardInsightsScreenState();
}

class _CardInsightsScreenState extends State<CardInsightsScreen> with Loads {
  late final List<Option> _months = () {
    final now = DateTime.now();
    return [
      for (var i = 0; i < 12; i++)
        () {
          final m = DateTime(now.year, now.month - i, 1);
          return ('${m.year}-${two(m.month)}', '${months[m.month - 1]} ${m.year}');
        }(),
    ];
  }();
  late String month = _months.first.$1;
  String tab = 'overview', error = '';
  Json? d;
  bool busy = false, loading = false;

  @override
  Future<void> load() async {
    final r = await auth.api('/cards/${Uri.encodeComponent(widget.id)}/insights?month=$month');
    put(() {
      loading = false;
      error = r.ok
          ? ''
          : r.code == 'NOT_FOUND'
          ? "This card isn't linked to your account."
          : r.message;
      if (r.ok) d = r.data;
    });
  }

  Json get card => (d!['card'] as Map).cast<String, dynamic>();

  Future<void> _primary() async {
    setState(() => busy = true);
    final r = await auth.post('/cards/${card['card_id']}/primary');
    put(() => busy = false);
    if (!r.ok) return toast('error', r.message);
    toast('success', 'This is now your primary card.');
    app.reload();
    load();
  }

  Future<void> _remove() async {
    final k = card;
    final ok = await confirm(
      context,
      title: 'Remove this card?',
      danger: true,
      label: 'Remove card',
      message: '${k['provider']['name']} ${k['masked_number']} will be removed from Kredo. Your payment history stays.',
      onConfirm: () async {
        final r = await auth.api('/cards/${k['card_id']}', method: 'DELETE');
        return r.ok ? null : r.message;
      },
    );
    if (!ok || !mounted) return;
    toast('success', 'Card removed.');
    app.reload();
    context.go('/dashboard/cards');
  }

  Future<void> _edit() async {
    final msg = await editCardDetails(context, card);
    if (msg == null) return;
    toast('success', msg);
    app.reload();
    load();
  }

  @override
  Widget build(BuildContext context) {
    final k = d == null ? null : card;
    return KPage(
      back: ('/dashboard/cards', 'Cards'),
      title: k == null ? 'Card' : '${k['nickname'] ?? k['provider']['name']}',
      text: k == null ? null : '${k['provider']['name']} ${k['masked_number']}',
      onRefresh: load,
      children: [
        if (error.isNotEmpty)
          LoadError(error, load)
        else if (k == null) ...const [Bone(210), Bone(160)] else ...[
          CardFace.of(k, holder: '${auth.user?['full_name'] ?? ''}'),
          Row(
            children: [
              if (k['is_primary'] == true) ...[const Pill('Primary', tone: 'success', icon: LucideIcons.star), const Gap(8)],
              T('${k['masked_number']}', mono: true, color: context.c.muted),
            ],
          ),
          _summary(k),
          Segmented(full: true, value: tab, tabs: const [('overview', 'Overview'), ('transactions', 'Transactions'), ('insights', 'Insights')], onChanged: (t) => setState(() => tab = t)),
          if (tab == 'overview')
            KCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Heading('Manage this card', size: 16),
                  const Gap(10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      KButton('Edit details', kind: 'secondary', small: true, icon: LucideIcons.pencil, onTap: _edit),
                      if (k['is_primary'] != true) KButton('Set as primary', kind: 'secondary', small: true, icon: LucideIcons.star, loading: busy, onTap: _primary),
                      KButton('Remove card', kind: 'ghost', small: true, icon: LucideIcons.trash2, onTap: _remove),
                    ],
                  ),
                  const Gap(12),
                  const Muted('Kredo keeps only the bank, network, last 4 digits, nickname, limit, bill and due date. Never your full card number, CVV, PIN or OTP.', size: 12),
                ],
              ),
            )
          else if (tab == 'transactions')
            KCard(
              pad: const EdgeInsets.all(14),
              child: Transactions(key: ValueKey('card-${k['card_id']}'), cardId: '${k['card_id']}'),
            )
          else
            ..._insights(),
        ],
      ],
    );
  }

  Widget _summary(Json k) {
    final c = context.c, b = k['bill'];
    final open = b != null && b['status'] != 'PAID';
    final limit = toNum(k['credit_limit']), used = toNum(k['outstanding']), pct = toNum(k['utilization']);
    final p = pct == null ? 0.0 : min(100, pct).toDouble();
    final tone = p >= 70
        ? KColors.danger
        : p >= 30
        ? KColors.warning
        : c.primary;
    return KCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Muted('Current bill', size: 12),
                    T(
                      open
                          ? fmtINR(b['remaining'])
                          : b != null
                          ? 'Paid'
                          : '—',
                      size: 26,
                      w: 800,
                    ),
                    Muted(
                      open
                          ? 'Due ${fmtDate(b['due_date'])}'
                          : b != null
                          ? 'Your latest bill is paid.'
                          : 'No bill added yet.',
                      size: 12,
                    ),
                  ],
                ),
              ),
              if (open) dueBadge(b['days_left']),
            ],
          ),
          const Gap(12),
          if (open)
            KButton('Pay this bill', icon: LucideIcons.creditCard, full: true, onTap: () => context.push(payCardPath(k)))
          else
            KButton('Add a bill on Cards', kind: 'link', onTap: () => context.go('/dashboard/cards')),
          const Gap(14),
          if (limit == null)
            InkWell(
              borderRadius: BorderRadius.circular(14),
              onTap: _edit,
              child: Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: c.lineStrong),
                ),
                child: const Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [T('Credit limit not added', w: 600), Muted("Add it to see the credit used and what's available.", size: 12)],
                ),
              ),
            )
          else ...[
            Row(
              children: [
                Expanded(
                  child: Mixed([
                    'Credit used',
                    if (pct != null) ...[' ', B('$pct%')],
                  ], size: 13),
                ),
                T('${used == null ? '—' : inr(used)} of ${inr(limit)}', size: 13),
              ],
            ),
            const Gap(8),
            Semantics(
              label: 'Credit used ${pct ?? 0} percent',
              child: ClipRRect(
                borderRadius: BorderRadius.circular(6),
                child: TweenAnimationBuilder<double>(
                  tween: Tween(begin: 0, end: p / 100),
                  duration: context.calm ? Duration.zero : Motion.slow,
                  curve: Motion.ease,
                  builder: (_, v, _) => LinearProgressIndicator(value: v, minHeight: 10, backgroundColor: c.surface2, color: tone),
                ),
              ),
            ),
            const Gap(8),
            Mixed(['Available credit ', B(k['available_credit'] == null ? '—' : inr(k['available_credit']))], size: 13),
            if (used == null) const Muted("Add this card's bill to see the credit used.", size: 12),
          ],
        ],
      ),
    );
  }

  List<Widget> _insights() {
    final x = d!, c = context.c, change = toNum(x['change_percent']);
    final series = jsonList(x['months']), cats = jsonList(x['categories']);
    final top = series.fold<num>(1, (m, s) => max(m, toNum(s['total']) ?? 0));
    return [
      AnimatedOpacity(
        opacity: loading ? 0.6 : 1,
        duration: Motion.fast,
        child: KCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Heading('Monthly spend', size: 16),
              const Gap(10),
              KSelect(
                label: 'Month',
                value: month,
                options: _months,
                onChanged: (v) {
                  setState(() {
                    month = v;
                    loading = true;
                  });
                  load();
                },
              ),
              const Gap(14),
              T(fmtINR(x['spent']), size: 28, w: 800),
              change == null
                  ? const Muted('No payments the month before to compare with.', size: 12)
                  : Row(
                      children: [
                        Icon(change > 0 ? LucideIcons.arrowUpRight : LucideIcons.arrowDownRight, size: 16, color: change > 0 ? c.warningFg : c.accent),
                        const Gap(4),
                        T('${change.abs()}% ${change > 0 ? 'more' : 'less'} than last month', size: 13, w: 600, color: change > 0 ? c.warningFg : c.accent),
                      ],
                    ),
              const Gap(18),
              Semantics(
                label: 'Spend by month: ${series.map((s) => '${s['label']} ${fmtINR(s['total'])}').join(', ')}',
                excludeSemantics: true,
                child: SizedBox(
                  height: 150,
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      for (final s in series)
                        Expanded(
                          child: GestureDetector(
                            onTap: () {
                              setState(() {
                                month = '${s['month']}';
                                loading = true;
                              });
                              load();
                            },
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.end,
                              children: [
                                if (s['current'] == true) FittedBox(child: T(inr(s['total']), size: 11, w: 700)),
                                const Gap(4),
                                TweenAnimationBuilder<double>(
                                  tween: Tween(begin: 0, end: (toNum(s['total']) ?? 0) / top),
                                  duration: context.calm ? Duration.zero : Motion.slow,
                                  curve: Motion.ease,
                                  builder: (_, v, _) => Container(
                                    width: 22,
                                    height: max((toNum(s['total']) ?? 0) > 0 ? 3.0 : 0.0, 100 * v),
                                    decoration: BoxDecoration(
                                      color: s['current'] == true ? c.primary : c.primary.withValues(alpha: 0.3),
                                      borderRadius: const BorderRadius.vertical(top: Radius.circular(4)),
                                    ),
                                  ),
                                ),
                                const Gap(6),
                                T('${s['label']}', size: 11, w: s['current'] == true ? 700 : 400, color: s['current'] == true ? c.fg : c.muted),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
              const Gap(12),
              Muted('${x['source']}', size: 12),
            ],
          ),
        ),
      ),
      KCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Heading('Where you spent', size: 16),
            const Gap(10),
            if (cats.isEmpty)
              const Empty(icon: LucideIcons.creditCard, title: 'Nothing this month', text: 'Payments made with this card through Kredo show up here by category.')
            else
              for (final cat in cats)
                Padding(
                  padding: const EdgeInsets.only(bottom: 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(child: T('${cat['emoji'] ?? ''}  ${cat['name']}', w: 600, max: 1)),
                          T('${fmtINR(cat['total'])} · ${cat['percent']}%', size: 13),
                        ],
                      ),
                      Muted(plural(toNum(cat['count']) ?? 0, 'payment'), size: 11),
                      const Gap(6),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(4),
                        child: TweenAnimationBuilder<double>(
                          tween: Tween(begin: 0, end: (toNum(cat['percent']) ?? 0) / 100),
                          duration: context.calm ? Duration.zero : Motion.slow,
                          curve: Motion.ease,
                          builder: (_, v, _) => LinearProgressIndicator(value: v, minHeight: 8, backgroundColor: c.surface2, color: c.primary),
                        ),
                      ),
                    ],
                  ),
                ),
          ],
        ),
      ),
    ];
  }
}

// ── Kredo Coins store ──
String _requestId() {
  final r = Random.secure();
  return List.generate(16, (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

/// For you: Kredo fee coupons bought with coins, and the coupons already bought.
class CoinStoreTab extends StatefulWidget {
  final VoidCallback? onChange;
  const CoinStoreTab({super.key, this.onChange});
  @override
  State<CoinStoreTab> createState() => _CoinStoreTabState();
}

class _CoinStoreTabState extends State<CoinStoreTab> with Loads {
  Json? d;
  String error = '';

  @override
  Future<void> load() async {
    final r = await auth.api('/rewards/store');
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) d = r.data;
    });
  }

  Future<void> _redeem(Json item) async {
    final bought = await showSheet<Json>(context, title: 'Redeem this reward?', builder: (sheet) => _Redeem(item));
    if (bought == null) return;
    load();
    widget.onChange?.call();
  }

  @override
  Widget build(BuildContext context) {
    if (error.isNotEmpty) return LoadError(error, load);
    final x = d;
    if (x == null) return const Bones(3, 150);
    if (x['enabled'] != true) return const Empty(icon: LucideIcons.coins, title: 'Kredo Coins are paused', text: 'Your coins are safe. The store opens again soon.');
    final bal = toNum(x['balance']) ?? 0, mine = jsonList(x['coupons']);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final i in jsonList(x['items']))
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: KCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      const IconTile(LucideIcons.ticketPercent),
                      const Gap(12),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${i['title']}', w: 700), Muted('Valid ${i['valid_days']} days after you redeem', size: 12)]),
                      ),
                    ],
                  ),
                  const Gap(8),
                  const Muted('On one bill, card bill or transfer payment.', size: 12),
                  const Gap(8),
                  Row(
                    children: [
                      Icon(LucideIcons.coins, size: 15, color: context.c.accent),
                      const Gap(6),
                      T(coins(i['coins']), w: 600),
                    ],
                  ),
                  const Gap(12),
                  bal < (toNum(i['coins']) ?? 0)
                      ? KButton('Need ${groupIn((toNum(i['coins']) ?? 0) - bal)} more', kind: 'secondary', full: true)
                      : KButton('Redeem', full: true, onTap: () => _redeem(i)),
                ],
              ),
            ),
          ),
        Muted(
          'You earn ${x['coins_per_100']} Kredo Coin${toNum(x['coins_per_100']) == 1 ? '' : 's'} per ₹100 of bills paid. One coin is worth ${fmtINR(x['coin_value'])} off Kredo\'s fee. Coins are added only after a payment is confirmed, and taken back if it is refunded.',
          size: 12,
        ),
        const Gap(14),
        KCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Heading('Your coupons', size: 16),
              const Gap(6),
              if (mine.isEmpty)
                const Muted('Coupons you redeem appear here.')
              else
                Lined([
                  for (final c in mine)
                    LineItem(
                      title: '${c['title']}',
                      sub: '${coins(c['coins'])} · ${c['state'] == 'EXPIRED' ? 'Expired' : 'Valid until'} ${fmtDate('${c['expires_at']}'.split('T').first)}',
                      below: c['state'] == 'ISSUED'
                          ? Align(
                              alignment: Alignment.centerLeft,
                              child: KButton(
                                '${c['code']}',
                                kind: 'secondary',
                                small: true,
                                icon: LucideIcons.copy,
                                onTap: () => copyText('${c['code']}', 'Code copied. Use it when you review a payment.'),
                              ),
                            )
                          : null,
                      trailing: Pill(switch (c['state']) {
                        'USED' => 'Used',
                        'EXPIRED' => 'Expired',
                        _ => 'Ready to use',
                      }, tone: c['state'] == 'ISSUED' ? 'success' : 'neutral'),
                    ),
                ]),
            ],
          ),
        ),
      ],
    );
  }
}

/// Confirm, then show the code. One request id per sheet, so a double tap or a retry can't spend coins twice.
class _Redeem extends StatefulWidget {
  final Json item;
  const _Redeem(this.item);
  @override
  State<_Redeem> createState() => _RedeemState();
}

class _RedeemState extends State<_Redeem> {
  final requestId = _requestId();
  bool busy = false;
  String failCode = '', failText = '';
  Json? bought;

  Future<void> go() async {
    if (busy) return;
    setState(() {
      busy = true;
      failCode = failText = '';
    });
    final r = await auth.post('/rewards/store/${widget.item['key']}/redeem', {'request_id': requestId});
    if (!mounted) return;
    setState(() {
      busy = false;
      if (r.ok) {
        bought = (r.data['coupon'] as Map).cast<String, dynamic>();
      } else {
        failCode = r.code;
        failText = r.code == 'EXPIRED' ? 'This reward is no longer available.' : r.message;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, b = bought, stuck = failCode == 'INSUFFICIENT_COINS' || failCode == 'EXPIRED';
    if (b != null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(
            child: Container(
              width: 56,
              height: 56,
              decoration: BoxDecoration(color: c.accentSoft, shape: BoxShape.circle),
              child: Icon(LucideIcons.check, color: c.accent, size: 28),
            ),
          ),
          const Gap(12),
          Muted('${b['title']}. Use this code when you review a payment.', align: TextAlign.center),
          const Gap(12),
          Container(
            padding: const EdgeInsets.symmetric(vertical: 14),
            decoration: BoxDecoration(
              color: c.accentSoft,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: c.primary.withValues(alpha: 0.6)),
            ),
            child: SelectableText(
              '${b['code']}',
              textAlign: TextAlign.center,
              style: kText(size: 20, w: 700, mono: true, spacing: 3, color: c.fg),
            ),
          ),
          const Gap(12),
          ButtonPair(KButton('Copy code', kind: 'secondary', icon: LucideIcons.copy, onTap: () => copyText('${b['code']}', 'Code copied.')), KButton('Done', onTap: () => Navigator.pop(context, b))),
        ],
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Mixed([B('${widget.item['title']}'), ' for ', B(coins(widget.item['coins'])), '.']),
        const Gap(10),
        Muted('${widget.item['terms']}', size: 12),
        if (failText.isNotEmpty) ...[const Gap(12), Note(tone: stuck ? 'warn' : 'danger', text: failText)],
        const Gap(16),
        ButtonPair(
          KButton('Cancel', kind: 'secondary', onTap: busy ? null : () => Navigator.pop(context)),
          KButton(failText.isNotEmpty && !stuck ? 'Try again' : 'Redeem', loading: busy, onTap: stuck ? null : go),
        ),
      ],
    );
  }
}

// ── Never miss a due date ──
class ReminderCard extends StatefulWidget {
  const ReminderCard({super.key});
  @override
  State<ReminderCard> createState() => _ReminderCardState();
}

class _ReminderCardState extends State<ReminderCard> {
  static const _keys = [
    ('reminders_enabled', 'Due-date reminders', '5 days and 1 day before, on the day, and if a date is missed'),
    ('remind_cards', 'Credit card bills', "Bills you've added on the Cards page"),
    ('remind_bills', 'Saved bills', 'Electricity, mobile, rent and other saved billers'),
  ];
  bool? hidden;
  String busy = '';
  String get _key => 'kredo.reminder-card.dismissed.${auth.user?['user_id'] ?? ''}';

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) {
      if (mounted) setState(() => hidden = p.getBool(_key) ?? false);
    });
  }

  Future<void> _dismiss() async {
    setState(() => hidden = true);
    (await SharedPreferences.getInstance()).setBool(_key, true);
  }

  Future<void> _toggle(String key, bool now) async {
    setState(() => busy = key);
    final r = await auth.api('/authentication/preferences', method: 'PATCH', body: {key: !now});
    if (r.ok) {
      await auth.refreshUser();
      toast('success', 'Reminder settings saved.');
    } else {
      toast('error', r.message);
    }
    if (mounted) setState(() => busy = '');
  }

  @override
  Widget build(BuildContext context) {
    if (hidden != false) return const SizedBox.shrink();
    final prefs = ((auth.user?['notifications'] as Map?) ?? const {}).cast<String, dynamic>();
    final shown = prefs['reminders_enabled'] == true ? _keys : _keys.take(1);
    return KCard(
      pad: const EdgeInsets.fromLTRB(16, 12, 6, 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Padding(padding: EdgeInsets.only(top: 4), child: IconTile(LucideIcons.bellRing, size: 38)),
              const Gap(12),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const T('Never miss a due date', w: 700),
                      Muted(
                        prefs['email_available'] == true
                            ? 'Reminders go to ${auth.user?['email'] ?? 'your verified email'}.'
                            : 'Verify your email in Settings to receive reminders. Your choices are saved now.',
                        size: 12,
                      ),
                    ],
                  ),
                ),
              ),
              IconButton(
                tooltip: 'Dismiss reminders card',
                onPressed: _dismiss,
                icon: Icon(LucideIcons.x, size: 18, color: context.c.muted),
              ),
            ],
          ),
          for (final k in shown)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Row(
                children: [
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(k.$2, w: 600, size: 13), Muted(k.$3, size: 11)]),
                  ),
                  Switch(value: prefs[k.$1] == true, onChanged: busy.isNotEmpty ? null : (_) => _toggle(k.$1, prefs[k.$1] == true)),
                ],
              ),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: KButton('All notification settings', kind: 'link', onTap: () => context.push('/dashboard/settings#notifications')),
          ),
        ],
      ),
    );
  }
}

// ── Scan & pay favourites ──
/// Starred UPI IDs, shared by the payee card and the list.
class Favourites extends ChangeNotifier {
  List<Json>? list;
  Future<void> load() async {
    final r = await auth.api('/scan/favourites');
    list = r.ok ? jsonList(r.data['favourites']) : (list ?? []);
    notifyListeners();
  }

  bool has(String vpa) => (list ?? const <Json>[]).any((f) => f['payee_vpa'] == vpa);

  Future<void> toggle(String vpa, String? name) async {
    final had = (list ?? const <Json>[]).where((f) => f['payee_vpa'] == vpa).firstOrNull;
    final r = had != null ? await auth.api('/scan/favourites/${had['id']}', method: 'DELETE') : await auth.post('/scan/favourites', {'payee_vpa': vpa, 'payee_name': name});
    if (!r.ok) return toast('error', r.message);
    list = had != null ? list!.where((f) => f['id'] != had['id']).toList() : [(r.data['favourite'] as Map).cast<String, dynamic>(), ...(list ?? const <Json>[]).where((f) => f['payee_vpa'] != vpa)];
    notifyListeners();
  }
}

final favourites = Favourites();

class FavStar extends StatelessWidget {
  final String vpa;
  final String? name;
  const FavStar(this.vpa, {super.key, this.name});
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: favourites,
    builder: (context, _) {
      final on = favourites.has(vpa);
      return IconButton(
        tooltip: on ? 'Remove ${name ?? vpa} from favourites' : 'Add ${name ?? vpa} to favourites',
        onPressed: () => favourites.toggle(vpa, name),
        icon: Icon(LucideIcons.star, size: 20, color: on ? const Color(0xFFE0B64F) : context.c.subtle, fill: on ? 1 : 0),
      );
    },
  );
}

/// Favourites and de-duplicated recent contacts. Tapping one starts a new payment to them.
class PayeesCard extends StatelessWidget {
  final List<Json>? recent;
  final void Function(String vpa) onPay;
  const PayeesCard({super.key, required this.recent, required this.onPay});
  @override
  Widget build(BuildContext context) {
    Widget row(String vpa, String? name, {Widget? right}) => LineItem(
      leading: Avatar(name ?? vpa, size: 36),
      title: name ?? vpa,
      sub: vpa,
      mono: true,
      onTap: () => onPay(vpa),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          ?right,
          FavStar(vpa, name: name),
        ],
      ),
    );
    final seen = <String>{};
    final recents = (recent ?? const <Json>[]).where((r) => seen.add('${r['payee_vpa']}')).take(6).toList();
    return ListenableBuilder(
      listenable: favourites,
      builder: (context, _) => KCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Heading('Favourites', size: 16),
            const Gap(4),
            if (favourites.list == null)
              const Bone(48)
            else if (favourites.list!.isEmpty)
              const Muted('Tap the star next to a payee to keep them here.', size: 13)
            else
              Lined([for (final f in favourites.list!) row('${f['payee_vpa']}', f['payee_name'] as String?)]),
            const Gap(16),
            const Heading('Recent', size: 16),
            const Gap(4),
            if (recent == null)
              const Bone(56)
            else if (recents.isEmpty)
              const Muted('Payees you scan will appear here.', size: 13)
            else
              Lined([for (final r in recents) row('${r['payee_vpa']}', r['payee_name'] as String?, right: AmountBlock(r['amount'] == null ? '—' : fmtINR(r['amount']), 'Unconfirmed'))]),
            const Gap(10),
            const Muted("Payments finish in your UPI app, so Kredo can't confirm them. They stay marked Unconfirmed and earn no coins.", size: 12),
          ],
        ),
      ),
    );
  }
}
