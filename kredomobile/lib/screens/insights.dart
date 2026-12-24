/// Insights (spending, credit use, dues, credit scores) and Kredo Coins (balance, earning, redeeming, history, offers, invites). All of it is the customer's own data.
library;

import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../ui/kit.dart';
import 'bills.dart' show DarkPanel;
import 'cards.dart' show FormKit, Meter, SheetForm, Utilization;
import 'home.dart' show DueList;
import 'scratch.dart' show ScratchCardsTab;
import 'extras.dart' show CoinStoreTab;

String _day(dynamic iso) => fmtDate('${iso ?? ''}'.split('T').first);
Widget _panel(String title, List<Widget> children, {Widget? side}) => KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Row(children: [Expanded(child: Heading(title)), ?side]), const Gap(4), ...children]));

class InsightsScreen extends StatefulWidget {
  const InsightsScreen({super.key});
  @override
  State<InsightsScreen> createState() => _InsightsScreenState();
}

class _InsightsScreenState extends State<InsightsScreen> with Loads {
  Json? d;
  List<Json>? scores;
  String error = '';

  @override
  Future<void> load() => Future.wait([
        auth.api('/insights').then((r) => put(() {
              error = r.ok ? '' : r.message;
              if (r.ok) d = r.data;
            })),
        auth.api('/credit-scores').then((r) => put(() => scores = r.ok ? jsonList(r.data['scores']) : scores ?? [])),
      ]);

  @override
  Widget build(BuildContext context) {
    final x = d;
    if (x == null) return KPage(back: ('/dashboard', 'Home'), title: 'Insights', onRefresh: load, children: error.isNotEmpty ? [LoadError(error, load)] : const [Bone(260), Bone(260)]);
    final c = context.c, alerts = jsonList(x['alerts']), tips = jsonList(x['tips']), cats = jsonList(x['categories']), due = (x['obligations'] as Map).cast<String, dynamic>(), items = jsonList(due['items']), n = toNum(x['payments']) ?? 0, unknown = toNum(due['unknown']) ?? 0;
    Widget link(Json a, IconData icon, Color color) => InkWell(
          onTap: () => context.push('${a['path']}'),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 11),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(icon, size: 20, color: color),
              const Gap(12),
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${a['title']}', w: 600), Muted('${a['text']}')])),
              Icon(LucideIcons.chevronRight, size: 16, color: c.subtle),
            ]),
          ),
        );
    return KPage(back: ('/dashboard', 'Home'), title: 'Insights', text: "Your spending, credit use and what's coming up.", onRefresh: load, children: [
      if (alerts.isNotEmpty)
        _panel('Needs attention', [
          Lined([for (final a in alerts) link(a, a['tone'] == 'danger' ? LucideIcons.circleAlert : a['tone'] == 'warning' ? LucideIcons.triangleAlert : LucideIcons.info, a['tone'] == 'danger' ? KColors.danger : a['tone'] == 'warning' ? KColors.warning : c.accent)]),
        ]),
      _panel('Paid through Kredo', [
        Muted('Last 6 months · ${inr(x['total'])} in ${plural(n, 'payment')}${(toNum(x['charges_paid']) ?? 0) > 0 ? ' · ${inr(x['charges_paid'])} in fees' : ''}'),
        const Gap(16),
        MonthBars(jsonList(x['months'])),
      ]),
      _panel('Where it went', [if (cats.isEmpty) const Muted('No payments in the last 6 months.') else ..._categories(cats, toNum(x['total']) ?? 0)]),
      _panel('Credit card use', _cardUse((x['cards'] as Map).cast<String, dynamic>(), x['punctuality'] as Map)),
      _scores(),
      _panel('Due in 30 days', side: items.isEmpty ? null : T(inr(due['total']), size: 16, w: 700), [
        if (items.isEmpty) const Muted('Nothing due.') else DueList(items),
        if (items.isNotEmpty && unknown > 0) Muted('$unknown of these ${unknown == 1 ? 'has' : 'have'} no amount yet, so the total is higher.', size: 12),
      ]),
      if (tips.isNotEmpty) _panel('Suggestions', [Lined([for (final t in tips) link(t, LucideIcons.lightbulb, c.goldFg)])]),
    ]);
  }

  List<Widget> _categories(List<Json> all, num total) {
    final rows = all.length > 6 ? [...all.take(6), {'name': '${all.length - 6} others', 'emoji': '', 'total': all.skip(6).fold<num>(0, (n, c) => n + (toNum(c['total']) ?? 0))}] : all;
    return [
      for (final r in rows)
        Builder(builder: (_) {
          final v = toNum(r['total']) ?? 0, pct = total > 0 ? v / total : 0.0;
          return Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [Expanded(child: T('${r['emoji']} ${r['name']}'.trim(), max: 1)), T(inr(v), w: 600), const Gap(6), Muted('${(pct * 100).round()}%')]),
              const Gap(5),
              Meter(pct),
            ]),
          );
        }),
    ];
  }

  List<Widget> _cardUse(Json k, Map p) {
    if ((toNum(k['count']) ?? 0) == 0) return const [Muted('Link a credit card to see this.')];
    Widget fact(String a, String b) => Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Muted(a, size: 12), FittedBox(fit: BoxFit.scaleDown, child: T(b, w: 700))]));
    return [
      const Gap(8),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        fact('Outstanding', k['outstanding'] == null ? '—' : inr(k['outstanding'])),
        const Gap(8),
        fact('Available credit', k['available_credit'] == null ? '—' : inr(k['available_credit'])),
        const Gap(8),
        fact('Bills on time', p['percent'] == null ? '—' : '${p['percent']}%'),
      ]),
      for (final x in jsonList(k['items']))
        Padding(
          padding: const EdgeInsets.only(top: 14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [Expanded(child: T('${x['name']} •••• ${x['last4']}', max: 1)), if (x['utilization'] == null) const Muted('Not known') else Mixed([B('${x['utilization']}%'), ' used'])]),
            Utilization(x['utilization']),
          ]),
        ),
      const Gap(14),
      const Muted('From the bills and limits you added. Lenders usually prefer under 30%.', size: 12),
    ];
  }

  // Credit scores are typed in by the customer. Kredo doesn't fetch or estimate a score.
  Widget _scores() {
    final rows = scores, last = rows?.firstOrNull, c = context.c;
    return _panel('Credit score', side: KButton('Add score', kind: 'secondary', small: true, icon: LucideIcons.plus, onTap: _addScore), [
      if (rows == null) const Bone(96)
      else if (last == null) const Muted('Each bureau gives you one free report a year. Add the score from yours to track it here.')
      else ...[
        const Gap(6),
        Row(crossAxisAlignment: CrossAxisAlignment.baseline, textBaseline: TextBaseline.alphabetic, children: [
          CountUp(toNum(last['score']) ?? 0, format: (v) => '${v.round()}', style: kText(size: 36, w: 800, color: c.fg)),
          const Gap(8),
          Expanded(child: Muted('out of 900 · ${last['bureau']} · ${fmtDate(last['checked_on'])}')),
        ]),
        const Gap(8),
        Meter(((toNum(last['score']) ?? 300) - 300) / 600),
        const Gap(4),
        Row(children: [T('300', size: 12, color: c.subtle), const Spacer(), T('900', size: 12, color: c.subtle)]),
        Lined([
          for (final (i, s) in rows.indexed)
            Builder(builder: (_) {
              final before = rows.skip(i + 1).where((x) => x['bureau'] == s['bureau']).firstOrNull;
              final diff = before == null ? null : (toNum(s['score']) ?? 0) - (toNum(before['score']) ?? 0);
              return Row(children: [
                SizedBox(width: 44, child: T('${s['score']}', w: 700)),
                Expanded(child: Muted('${s['bureau']} · ${fmtDate(s['checked_on'])}')),
                if (diff != null) T('${diff > 0 ? '+' : ''}$diff', size: 12, w: 600, color: diff > 0 ? c.successFg : diff < 0 ? c.dangerFg : c.muted),
                IconButton(onPressed: () => _removeScore(s), tooltip: 'Delete score ${s['score']} from ${fmtDate(s['checked_on'])}', icon: Icon(LucideIcons.trash2, size: 16, color: c.muted)),
              ]);
            }),
        ]),
      ],
      const Gap(10),
      const Muted("You enter these scores. Kredo doesn't contact the bureaus.", size: 12),
    ]);
  }

  Future<void> _removeScore(Json s) async {
    final r = await auth.api('/credit-scores/${s['id']}', method: 'DELETE');
    r.ok ? load() : toast('error', r.message);
  }

  Future<void> _addScore() async {
    final busy = ValueNotifier(false);
    if (await showSheet<bool>(context, title: 'Add credit score', subtitle: 'From your latest credit report.', busy: busy, builder: (_) => _ScoreForm(busy)) != true) return;
    toast('success', 'Score added.');
    load();
  }
}

class _ScoreForm extends SheetForm {
  const _ScoreForm(super.busy);
  @override
  State<_ScoreForm> createState() => _ScoreFormState();
}

class _ScoreFormState extends State<_ScoreForm> with FormKit {
  String score = '', bureau = '', on = isoDay(DateTime.now());
  Future<void> save() async {
    final n = toNum(score) ?? 0, e = {if (n < 300 || n > 900) 'score': 'Enter a score between 300 and 900.', if (bureau.isEmpty) 'bureau': 'Choose the credit bureau.'};
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    final r = await run(() => auth.post('/credit-scores', {'score': score, 'bureau': bureau, 'checked_on': on}));
    if (r.ok && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) => form([
        KField(label: 'Score', placeholder: '300 to 900', autofocus: true, keyboard: TextInputType.number, allow: RegExp(r'\d'), maxLength: 3, value: score, error: errors['score'], onChanged: (v) => setState(() {
          score = v;
          errors.remove('score');
        })),
        KSelect(label: 'Credit bureau', value: bureau, error: errors['bureau'], options: const [('CIBIL', 'TransUnion CIBIL'), ('EXPERIAN', 'Experian'), ('EQUIFAX', 'Equifax'), ('CRIF', 'CRIF High Mark')], onChanged: (v) => setState(() {
          bureau = v;
          errors.remove('bureau');
        })),
        KDate(label: 'Date on the report', last: DateTime.now(), value: on, error: errors['checked_on'], onChanged: (v) => setState(() => on = v)),
        KButton('Save', full: true, loading: working.isNotEmpty, onTap: save),
      ]);
}

/// Six monthly totals in one colour. The value shows for this month, or the month that was tapped.
class MonthBars extends StatefulWidget {
  final List<Json> months;
  const MonthBars(this.months, {super.key});
  @override
  State<MonthBars> createState() => _MonthBarsState();
}

class _MonthBarsState extends State<MonthBars> {
  int? on;
  @override
  Widget build(BuildContext context) {
    final c = context.c, m = widget.months, top = m.fold<num>(1, (n, x) => max(n, toNum(x['total']) ?? 0)), shown = on ?? m.length - 1;
    return Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
      for (final (i, x) in m.indexed)
        Expanded(
          child: Semantics(
            button: true,
            label: '${x['label']}: ${inr(x['total'])}',
            excludeSemantics: true,
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: () => setState(() => on = i),
              child: Column(children: [
                SizedBox(
                  height: 160,
                  child: Column(mainAxisAlignment: MainAxisAlignment.end, children: [
                    SizedBox(height: 18, child: shown == i ? OverflowBox(maxWidth: 110, child: T(inr(x['total']), size: 12, w: 600, align: TextAlign.center, max: 1)) : null),
                    const Gap(4),
                    TweenAnimationBuilder<double>(
                      tween: Tween(begin: 0, end: (toNum(x['total']) ?? 0) > 0 ? max(5, toNum(x['total'])! / top * 128).toDouble() : 0),
                      duration: Duration(milliseconds: context.calm ? 0 : 450 + i * 60),
                      curve: Curves.easeOutCubic,
                      builder: (_, h, _) => Container(width: 20, height: h, decoration: BoxDecoration(color: c.accent.withValues(alpha: on != null && on != i ? 0.4 : 1), borderRadius: const BorderRadius.vertical(top: Radius.circular(4)))),
                    ),
                  ]),
                ),
                Container(height: 1, color: c.line),
                const Gap(6),
                Muted('${x['label']}', size: 12),
              ]),
            ),
          ),
        ),
    ]);
  }
}

// ── Rewards ──
/// The Kredo Coin mark: a forest coin with a mint rim and a K. Static.
class KredoCoinMark extends StatelessWidget {
  final double size;
  const KredoCoinMark({super.key, this.size = 32});
  @override
  Widget build(BuildContext context) => ExcludeSemantics(
        child: Container(
          width: size,
          height: size,
          alignment: Alignment.center,
          decoration: BoxDecoration(shape: BoxShape.circle, color: const Color(0xFF0F4433), border: Border.all(color: const Color(0xFF1FF7C0), width: size / 16)),
          child: Container(
            width: size * .7,
            height: size * .7,
            alignment: Alignment.center,
            decoration: BoxDecoration(shape: BoxShape.circle, border: Border.all(color: const Color(0x591FF7C0))),
            child: Text('K', style: TextStyle(color: const Color(0xFFE9FFF6), fontSize: size * .38, fontWeight: FontWeight.w800, height: 1)),
          ),
        ),
      );
}

String _pts(dynamic n) => '${groupIn(toNum(n) ?? 0)} Kredo Coin${(toNum(n) ?? 0).abs() == 1 ? '' : 's'}';

class RewardsScreen extends StatefulWidget {
  final String tab;
  const RewardsScreen({super.key, this.tab = ''});
  @override
  State<RewardsScreen> createState() => _RewardsScreenState();
}

class _RewardsScreenState extends State<RewardsScreen> with Loads {
  Json? r, offers, history;
  List<Json> rows = [];
  late String tab = const ['earn', 'offers', 'cards', 'history', 'invite'].contains(widget.tab) ? widget.tab : 'foryou';
  String error = '', code = '', codeError = '';
  bool busy = false;

  @override
  Future<void> load() async {
    final got = await Future.wait([auth.api('/rewards'), auth.api('/offers')]);
    final bad = got.where((x) => !x.ok).firstOrNull;
    put(() {
      error = bad?.message ?? '';
      if (bad != null) return;
      r = got[0].data;
      offers = got[1].data;
    });
    if (tab == 'history') page(1);
  }

  Future<void> page(int n) async {
    final x = await auth.api('/rewards/history?page=$n');
    if (!x.ok) return toast('error', x.message);
    put(() {
      history = x.data;
      rows = [if (n > 1) ...rows, ...jsonList(x.data['items'])];
    });
  }

  @override
  Widget build(BuildContext context) {
    final x = r;
    Widget body() {
      final rules = x!['rules'] as Map, exp = x['expiring'] as Map, list = jsonList(offers!['offers']);
      final redeem = (x['redeem'] as Map?) ?? const {'enabled': true, 'options': []};
      final canRedeem = redeem['enabled'] != false;
      Widget stat(String k, dynamic v) => Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            T(k, size: 12, color: Colors.white60),
            const Gap(2),
            T(groupIn(toNum(v) ?? 0), size: 18, w: 700, color: Colors.white),
          ]));
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        DarkPanel(pad: 22, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const T('COIN BALANCE', size: 11, w: 600, ls: 1.6, color: Color(0xCCB3FFEA)),
              const Gap(6),
              T(groupIn(toNum(x['balance']) ?? 0), size: 40, w: 800, color: Colors.white, ls: -1),
              T(x['enabled'] != true ? 'Kredo Coins are paused right now. Your coins are safe.'
                  : (toNum(rules['point_value_inr']) ?? 0) > 0 && canRedeem ? "Worth ${fmtINR(x['worth'])} off Kredo's fees" : 'Kredo Coins',
                  color: Colors.white70, h: 1.4),
            ])),
            const KredoCoinMark(size: 56),
          ]),
          const Gap(16),
          Container(height: 1, color: Colors.white12),
          const Gap(14),
          Row(children: [stat('Total coins earned', x['earned_total']), stat('Earned this month', x['earned_this_month'])]),
          if ((toNum(exp['points']) ?? 0) > 0) Padding(padding: const EdgeInsets.only(top: 12), child: T('${_pts(exp['points'])} expire from ${_day(exp['on'])}', color: const Color(0xFFF6E7B4))),
        ]),
        const Gap(18),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Segmented(value: tab, tabs: [('foryou', 'Redeem Coins'), ('earn', 'Earn Coins'), ('history', 'Rewards history'), ('offers', list.isEmpty ? 'Offers' : 'Offers ${list.length}'), ('cards', (toNum(x['scratch_cards']) ?? 0) > 0 ? 'Scratch ${x['scratch_cards']}' : 'Scratch cards'), ('invite', 'Invite')], onChanged: (t) {
          setState(() => tab = t);
          if (t == 'history') page(1);
        })),
        const Gap(18),
        if (tab == 'foryou') ..._redeem(canRedeem, jsonList(redeem['options'])) else if (tab == 'earn') ..._earn(rules) else if (tab == 'offers') ..._offers(list, jsonList(offers!['used'])) else if (tab == 'cards') ScratchCardsTab(onChange: load) else if (tab == 'history') _history() else ..._invite((x['referral'] as Map).cast<String, dynamic>()),
      ]);
    }

    return KPage(back: ('/dashboard', 'Home'), title: 'Kredo Coins', text: 'Earn coins on the bills you pay, track every coin, and redeem them for rewards.', onRefresh: load, children: [
      if (error.isNotEmpty) LoadError(error, load) else if (x == null) const Bones(2, 170) else body(),
    ]);
  }

  static const _redeemIcons = {'FEE_COUPON': LucideIcons.ticketPercent, 'CASHBACK': LucideIcons.badgeIndianRupee, 'BILL_DISCOUNT': LucideIcons.receiptText, 'GIFT_VOUCHER': LucideIcons.gift, 'EXCLUSIVE_OFFER': LucideIcons.star};

  List<Widget> _redeem(bool canRedeem, List<Json> options) {
    final soon = options.where((o) => o['status'] != 'LIVE').toList();
    return [
      if (canRedeem) CoinStoreTab(onChange: load) else const Note(text: 'Redeeming coins is not open yet. You keep earning, and your coins are safe until it opens.'),
      if (soon.isNotEmpty) ...[
        const Gap(22),
        T(canRedeem ? 'More ways to redeem' : 'Ways to redeem', size: 17, w: 700),
        const Gap(4),
        const Muted('These open once their value and rules are final. Nothing is charged or converted until then.'),
        const Gap(12),
        for (final o in soon)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: KCard(
              child: Row(children: [
                Container(width: 38, height: 38, decoration: BoxDecoration(color: context.c.surface2, borderRadius: BorderRadius.circular(10)), child: Icon(_redeemIcons[o['key']] ?? LucideIcons.gift, size: 18, color: context.c.muted)),
                const Gap(12),
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${o['title']}', w: 600), Muted('${o['text'] ?? ''}', size: 12)])),
                const Gap(8),
                Pill(o['status'] == 'PAUSED' ? 'Paused' : 'Coming soon', icon: LucideIcons.lock),
              ]),
            ),
          ),
      ],
    ];
  }

  List<Widget> _earn(Map rules) {
    final per = toNum(rules['points_per_100']) ?? 0, cap = toNum(rules['max_points_per_payment']) ?? 0, month = toNum(rules['max_points_per_month']) ?? 0, days = toNum(rules['expiry_days']) ?? 0;
    final eligible = (rules['eligible'] as List?)?.map((e) => '$e').toList(), excluded = (rules['excluded'] as List?)?.map((e) => '$e').toList() ?? const ['Card to bank transfers'];
    return [
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const T('Payments that earn coins', size: 17, w: 700),
          const Gap(10),
          if (eligible == null) const Muted('Bill payments you make on Kredo.') else if (eligible.isEmpty) const Muted('No payment types earn coins right now.') else Wrap(spacing: 8, runSpacing: 8, children: [for (final e in eligible) Pill(e, tone: 'success')]),
          const Gap(14),
          const T('NEVER EARNS COINS', size: 11, w: 600, ls: 1.4),
          const Gap(8),
          Wrap(spacing: 8, runSpacing: 8, children: [for (final e in excluded) Pill(e)]),
          const Gap(10),
          Lined([
            LineItem(title: 'Rate', trailing: T('${groupIn(per)} per ₹100', w: 600)),
            LineItem(title: 'Per payment', trailing: T(cap > 0 ? 'Up to ${groupIn(cap)}' : 'None right now', w: 600)),
            LineItem(title: 'Per month', trailing: T(month > 0 ? 'Up to ${groupIn(month)}' : 'No limit', w: 600)),
            LineItem(title: 'Expiry', trailing: T(days > 0 ? '${groupIn(days)} days' : 'Never', w: 600)),
          ]),
        ]),
      ),
      const Gap(14),
      const KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          T('How coins are added', size: 17, w: 700),
          Gap(8),
          Muted('• Coins are added only after Kredo confirms with the payment gateway that your payment went through and the biller was paid.\n'
              '• Failed, pending and cancelled payments do not earn coins.\n'
              '• Each payment earns coins once, however many times it is checked.\n'
              '• If a payment is refunded in full, the coins it earned are taken back.\n'
              '• You get a notification every time coins are added or taken back.'),
        ]),
      ),
    ];
  }

  static String _value(Json o) => switch (o['kind']) {
        'BONUS_POINTS' => '${(toNum(o['value']) ?? 0).round()} bonus Kredo Coins',
        'FEE_PERCENT' => '${groupIn(toNum(o['value']) ?? 0)}% off the fee${o['max_discount'] != null ? ', up to ${inr(o['max_discount'])}' : ''}',
        _ => '${inr(o['value'])} off the fee',
      };

  List<Widget> _offers(List<Json> list, List<Json> used) => [
        if (list.isEmpty) const Empty(icon: LucideIcons.badgePercent, title: 'No offers right now', text: 'New offers and coupons appear here.'),
        for (final o in list)
          Padding(
            padding: const EdgeInsets.only(bottom: 14),
            child: KCard(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${o['title']}', w: 700, size: 15), if ('${o['merchant'] ?? ''}'.isNotEmpty) Muted('${o['merchant']}', size: 12)])),
                  if (o['new_customers_only'] == true) const Pill('First payment', tone: 'gold'),
                ]),
                if (o['code'] != null) Padding(padding: const EdgeInsets.only(top: 6), child: T(_value(o), w: 600, color: context.c.accent)),
                if ('${o['description'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Muted('${o['description']}')),
                const Gap(6),
                Muted([if (o['code'] != null && o['applies_to'] != null) o['applies_to'], if ((toNum(o['min_amount']) ?? 0) > 0) 'Min. ${inr(o['min_amount'])}', if (o['ends_at'] != null) 'Until ${_day(o['ends_at'])}'].join(' · '), size: 12),
                if ('${o['terms'] ?? ''}'.isNotEmpty) Align(alignment: Alignment.centerLeft, child: KButton('Terms', kind: 'link', onTap: () => showSheet<void>(context, title: 'Terms', subtitle: '${o['title']}', builder: (_) => Muted('${o['terms']}')))),
                const Gap(12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: o['code'] != null
                      ? KButton('${o['code']}', kind: 'secondary', small: true, icon: LucideIcons.copy, onTap: () => copyText('${o['code']}', 'Code copied. Use it when you review a payment.'))
                      : '${o['url'] ?? ''}'.startsWith('https://')
                          ? KButton('View offer', kind: 'secondary', small: true, icon: LucideIcons.externalLink, onTap: () => launchUrl(Uri.parse('${o['url']}'), mode: LaunchMode.externalApplication))
                          : const SizedBox.shrink(),
                ),
              ]),
            ),
          ),
        if (used.isNotEmpty)
          _panel('Used offers', [
            Lined([for (final u in used) LineItem(title: '${u['title']}', sub: '${_day(u['used_at'])} · ${u['transaction_id']}', trailing: T((toNum(u['points']) ?? 0) > 0 ? '+${_pts(u['points'])}' : '− ${fmtINR(u['discount'])}', w: 600))]),
          ]),
      ];

  Widget _history() {
    final d = history, c = context.c;
    if (d == null) return const Bone(170);
    if (rows.isEmpty) return const Empty(icon: LucideIcons.sparkles, title: 'No Kredo Coins yet', text: 'Pay a bill to start earning.');
    return KCard(
      child: Column(children: [
        Lined([
          for (final h in rows)
            Builder(builder: (_) {
              final p = toNum(h['points']) ?? 0, pay = h['payment'] as Map?;
              return LineItem(
                title: pay != null ? '${pay['name']}' : '${h['label']}',
                sub: pay != null ? '${h['label']} · ${fmtINR(pay['amount'])} payment' : '${h['description'] ?? ''}',
                below: T('${_day(h['created_at'])}${p > 0 && h['expires_at'] != null ? ' · expires ${_day(h['expires_at'])}' : ''}', size: 12, color: c.subtle),
                trailing: T('${p > 0 ? '+' : '−'}${groupIn(p.abs())}', w: 700, color: p > 0 ? c.successFg : c.fg),
                arrow: pay != null,
                onTap: pay != null ? () => context.push('/dashboard/bill-pay/payments/${pay['id']}') : null,
              );
            }),
        ]),
        if ((toNum(d['page']) ?? 1) < (toNum(d['pages']) ?? 1)) KButton('Load more', kind: 'secondary', small: true, onTap: () => page((toNum(d['page']) ?? 1).toInt() + 1)),
      ]),
    );
  }

  Future<void> _apply() async {
    if (code.trim().isEmpty) return setState(() => codeError = "Enter your friend's code.");
    setState(() => busy = true);
    final x = await auth.post('/rewards/referral', {'code': code.trim()});
    put(() {
      busy = false;
      codeError = x.ok ? '' : x.errors['code'] ?? x.message;
    });
    if (!x.ok) return;
    toast('success', x.message);
    load();
  }

  List<Widget> _invite(Json r) {
    if (r['enabled'] != true) return const [Empty(icon: LucideIcons.users, title: 'Invites are paused', text: 'Check back soon.')];
    final c = context.c, friends = jsonList(r['friends']);
    return [
      _panel('Invite a friend', [
        Muted('You get ${_pts(r['you_get'])} and they get ${_pts(r['friend_gets'])} after their first payment of ${inr(r['min_amount'])} or more.'),
        const Gap(14),
        Container(
          padding: const EdgeInsets.symmetric(vertical: 14),
          decoration: BoxDecoration(color: c.accentSoft, borderRadius: BorderRadius.circular(16), border: Border.all(color: c.primary.withValues(alpha: 0.6))),
          child: SelectableText('${r['code']}', textAlign: TextAlign.center, style: kText(size: 20, w: 700, mono: true, spacing: 4, color: c.fg)),
        ),
        const Gap(12),
        KButton('Share invite', icon: LucideIcons.share2, full: true, onTap: () => SharePlus.instance.share(ShareParams(text: 'Join me on Kredo. Use my code ${r['code']}\n${r['link']}', subject: 'Join me on Kredo'))),
      ]),
      const Gap(14),
      if (r['can_apply'] == true) ...[
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            KField(label: "Have a friend's code?", mono: true, upper: true, maxLength: 12, value: code, error: codeError, onSubmit: _apply, onChanged: (v) => setState(() {
              code = v;
              codeError = '';
            })),
            const Gap(12),
            KButton('Add code', kind: 'secondary', loading: busy, onTap: _apply),
          ]),
        ),
        const Gap(14),
      ],
      _panel('Friends who joined', [
        if (friends.isEmpty) const Muted('No one yet.')
        else Lined([for (final f in friends) LineItem(title: '${f['name']}', sub: 'Joined ${_day(f['joined_at'])}', trailing: Pill(f['rewarded_at'] != null ? 'Rewarded' : 'Waiting for first payment', tone: f['rewarded_at'] != null ? 'success' : 'neutral'))]),
      ]),
    ];
  }
}
