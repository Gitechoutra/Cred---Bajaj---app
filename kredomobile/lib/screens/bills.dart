/// Bills & Payments: every bill type, saved billers, the pay form, and receipts. What a payment's status is always comes from
/// the server, which confirms it with the payment gateway; nothing on this phone can mark a payment as paid.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';
import 'cards.dart' show twoUp;
import 'checkout.dart';
import 'transfers.dart' show CategoryTransferPanel;

String categoryPath(dynamic code, [String query = '']) => '/dashboard/bill-pay/${'$code'.toLowerCase()}$query';
String payCardPath(Json card) => categoryPath('credit_card', '?issuer=${Uri.encodeQueryComponent('${card['provider']['code']}')}&last4=${card['last4']}');

/// The bill catalogue (groups → categories → form fields), loaded once and shared.
class BillCatalogue {
  static Json? _cache;
  static String error = '';
  static Future<Json?> get({bool fresh = false}) async {
    if (_cache != null && !fresh) return _cache;
    final r = await auth.api('/bills/catalogue');
    error = r.message;
    return r.ok ? _cache = r.data : null;
  }

  static List<Json> categories(Json? c) => [for (final g in jsonList(c?['groups'])) ...jsonList(g['categories'])];
}

// ── Home: the most-used bills, then what is due and recently paid ──
class BillsHome extends StatelessWidget {
  final Json? catalogue, overview;
  final bool failed;
  final List<Json> saved;
  const BillsHome({super.key, required this.catalogue, required this.failed, required this.overview, required this.saved});

  /// Short status for a tile: its most urgent saved bill decides.
  (String, String)? _status(dynamic code) {
    final mine = saved.where((s) => s['category'] == code).toList();
    if (mine.isEmpty) return null;
    final due = mine.where((s) => ['OVERDUE', 'DUE_TODAY', 'DUE_SOON'].contains(s['due_state']) && s['next_due_date'] != null).toList()..sort((a, b) => '${a['next_due_date']}'.compareTo('${b['next_due_date']}'));
    if (due.isEmpty) return ('Saved', 'success');
    final st = dueState[due.first['due_state']]!, days = daysUntil(due.first['next_due_date']) ?? 0;
    return (days > 0 ? 'Due in ${days}d' : st.$1, st.$2);
  }

  void _pick(BuildContext context, Json cat) {
    final mine = saved.where((s) => s['category'] == cat['code']).toList();
    if (mine.isEmpty) {
      context.push(categoryPath(cat['code']));
      return;
    }
    final payee = cat['payee'] == true;
    showSheet<String>(context, title: '${cat['emoji']}  ${cat['name']}', subtitle: payee ? 'Use your saved payee details, or change them.' : 'Use your saved details, or change them.', builder: (sheet) {
      void go(String q) => Navigator.pop(sheet, categoryPath(cat['code'], q));
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final s in mine)
          Container(
            margin: const EdgeInsets.only(bottom: 12),
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(color: sheet.c.surface2, border: Border.all(color: sheet.c.line), borderRadius: BorderRadius.circular(16)),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                IconTile(null, emoji: '${cat['emoji']}', bg: sheet.c.surface),
                const Gap(12),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    T(savedName(s), w: 700, max: 1),
                    Muted('${s['account_label'] ?? ''}', size: 12, max: 1),
                    if (s['amount'] != null || s['next_due_date'] != null) Muted([if (s['amount'] != null) 'Last set ${fmtINR(s['amount'])}', if (s['next_due_date'] != null) 'Next due ${fmtDate(s['next_due_date'])}'].join(' · '), size: 12),
                  ]),
                ),
                Icon(LucideIcons.lock, size: 14, color: sheet.c.primary, semanticLabel: 'Saved securely'),
              ]),
              const Gap(12),
              ButtonPair(KButton('Edit details', kind: 'secondary', full: true, onTap: () => go('?saved=${s['id']}&edit=1')), KButton(payee ? 'Transfer' : 'Pay', trailing: LucideIcons.arrowRight, full: true, onTap: () => go('?saved=${s['id']}'))),
            ]),
          ),
        KButton(payee ? 'Pay a different account' : 'Pay a different bill', kind: 'secondary', icon: LucideIcons.plus, full: true, onTap: () => go('')),
      ]);
    }).then((to) => to != null && context.mounted ? context.push(to) : null);
  }

  void _all(BuildContext context) {
    showSheet<Object>(context, title: 'Bills & Payments', subtitle: 'Recharges, utilities, rent, fees and more — choose a bill to pay.', builder: (sheet) => _AllBills(jsonList(catalogue!['groups']), (c) => Navigator.pop(sheet, c ?? 'other')))
        .then((c) => !context.mounted || c == null ? null : c is Map ? _pick(context, c.cast<String, dynamic>()) : context.push('/dashboard/bill-pay/other'));
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, pending = jsonList(overview?['pending']), upcoming = jsonList(overview?['upcoming']), paid = jsonList(overview?['recent_paid']);
    final tiles = BillCatalogue.categories(catalogue)..sort((a, b) => (toNum(a['tile']) ?? 99).compareTo(toNum(b['tile']) ?? 99));
    final due = [...pending, ...upcoming].take(3).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 10, crossAxisAlignment: WrapCrossAlignment.end, children: [
        const Heading('Bills & Payments'),
        if (pending.isNotEmpty) T('${plural(pending.length, 'bill')} due', size: 12, w: 600, color: c.dangerFg) else if (upcoming.isNotEmpty) Muted('${plural(upcoming.length, 'bill')} upcoming', size: 12, w: 600),
      ]),
      const Gap(14),
      if (failed && catalogue == null)
        const Muted('Bills are unavailable right now.')
      else
        BillGrid([
          if (catalogue == null) for (var i = 0; i < 8; i++) const Bone(92)
          else ...[
            for (final t in tiles.take(7)) BillTile(emoji: '${t['emoji']}', label: '${t['short_name'] ?? t['name']}', status: _status(t['code']), onTap: () => _pick(context, t)),
            BillTile(icon: LucideIcons.layoutGrid, label: 'More', onTap: () => _all(context)),
          ],
        ]),
      if (due.isNotEmpty) ...[
        const Gap(18),
        const Eyebrow('Due & upcoming'),
        const Gap(8),
        for (final s in due)
          _Boxed(emoji: '${s['emoji']}', title: savedName(s), sub: '${s['account_label']} · ${fmtDate(s['next_due_date'])}${s['amount'] != null ? ' · ${fmtINR(s['amount'])}' : ''}',
              pill: Pill(s['due_state'] == 'OVERDUE' ? 'Overdue' : dueText(s['next_due_date']), tone: (dueState[s['due_state']] ?? dueState['UPCOMING']!).$2), onTap: () => context.push(categoryPath(s['category'], '?saved=${s['id']}'))),
      ],
      if (paid.isNotEmpty) ...[
        const Gap(18),
        const Eyebrow('Recently paid'),
        const Gap(8),
        for (final p in paid.take(3))
          _Boxed(emoji: '${p['emoji']}', title: '${fmtINR(p['total'])} · ${p['biller_name']}', sub: '${p['account_label']} · ${fmtDate(p['completed_at'] ?? p['created_at'])}', pill: const Pill('Paid', tone: 'success'), onTap: () => context.push('/dashboard/bill-pay/payments/${p['payment_id']}')),
      ],
    ]);
  }
}

String savedName(Json s) => '${s['nickname'] ?? ''}'.isNotEmpty ? '${s['nickname']}' : '${s['biller_name']}';

class _Boxed extends StatelessWidget {
  final String emoji, title, sub;
  final Widget pill;
  final VoidCallback onTap;
  const _Boxed({required this.emoji, required this.title, required this.sub, required this.pill, required this.onTap});
  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: KCard(pad: const EdgeInsets.symmetric(horizontal: 10), onTap: onTap, child: LineItem(leading: IconTile(null, emoji: emoji, bg: context.c.surface2), title: title, sub: sub, trailing: pill)));
}

/// Tiles in rows of equal height.
class BillGrid extends StatelessWidget {
  final List<Widget> tiles;
  final int columns;
  const BillGrid(this.tiles, {super.key, this.columns = 4});
  @override
  Widget build(BuildContext context) => Column(children: [
        for (var i = 0; i < tiles.length; i += columns)
          Padding(
            padding: EdgeInsets.only(top: i == 0 ? 0 : 8),
            child: IntrinsicHeight(
              child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                for (var k = 0; k < columns; k++) ...[if (k > 0) const Gap(8), Expanded(child: i + k < tiles.length ? tiles[i + k] : const SizedBox.shrink())],
              ]),
            ),
          ),
      ]);
}

/// A bill type: a small icon over its name. Pressing (or hovering with a mouse) lifts the icon, lights the tile in mint and
/// springs back on release; with "remove animations" on, only the colour changes.
class BillTile extends StatefulWidget {
  final String? emoji;
  final IconData? icon;
  final String label;
  final (String, String)? status;
  final VoidCallback onTap;
  const BillTile({super.key, this.emoji, this.icon, required this.label, this.status, required this.onTap});
  @override
  State<BillTile> createState() => _BillTileState();
}

class _BillTileState extends State<BillTile> {
  bool down = false, hover = false, focus = false;

  void press(bool v) {
    if (v && !down) HapticFeedback.selectionClick();
    setState(() => down = v);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, calm = context.calm, status = widget.status, lit = down || hover || focus;
    final quick = calm ? Duration.zero : const Duration(milliseconds: 160), spring = calm ? Duration.zero : const Duration(milliseconds: 420);
    final more = widget.icon != null;
    final tone = status == null ? null : status.$2 == 'danger' ? c.dangerFg : status.$2 == 'success' ? c.accent : c.warningFg;
    return Semantics(
      button: true,
      label: '${widget.label}${status != null ? ' · ${status.$1}' : ''}',
      excludeSemantics: true,
      child: FocusableActionDetector(
        mouseCursor: SystemMouseCursors.click,
        onShowHoverHighlight: (v) => setState(() => hover = v),
        onShowFocusHighlight: (v) => setState(() => focus = v),
        actions: {ActivateIntent: CallbackAction<ActivateIntent>(onInvoke: (_) => widget.onTap())},
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: (_) => press(true),
          onTapUp: (_) => press(false),
          onTapCancel: () => press(false),
          onTap: widget.onTap,
          child: AnimatedScale(
            scale: down ? 0.94 : 1,
            duration: down ? quick : spring,
            curve: down ? Curves.easeOut : Curves.elasticOut,
            child: AnimatedContainer(
              duration: quick,
              curve: Curves.easeOut,
              padding: const EdgeInsets.fromLTRB(4, 12, 4, 10),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(18),
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: lit || status != null ? [c.accentSoft, c.surface] : [c.surface, c.surface],
                ),
                border: Border.all(
                  color: lit ? c.primary.withValues(alpha: 0.75) : status != null ? c.primary.withValues(alpha: 0.4) : more ? c.lineStrong : c.line,
                  width: lit ? 1.4 : 1,
                ),
                boxShadow: [
                  if (lit) BoxShadow(color: c.primary.withValues(alpha: c.dark ? 0.28 : 0.22), blurRadius: 18, spreadRadius: -4, offset: const Offset(0, 6)),
                  if (!lit && !c.dark) const BoxShadow(color: Color(0x140A0F0D), blurRadius: 14, offset: Offset(0, 4), spreadRadius: -8),
                ],
              ),
              child: Stack(clipBehavior: Clip.none, alignment: Alignment.topCenter, children: [
                Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.center, children: [
                  AnimatedSlide(
                    offset: lit && !calm ? const Offset(0, -0.08) : Offset.zero,
                    duration: spring,
                    curve: Curves.easeOutBack,
                    child: AnimatedContainer(
                      duration: quick,
                      width: 36,
                      height: 36,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(11),
                        gradient: lit || more
                            ? LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [c.primary.withValues(alpha: lit ? 0.32 : 0.16), c.accentSoft])
                            : null,
                        color: lit || more ? null : c.surface2,
                        border: Border.all(color: lit ? c.primary.withValues(alpha: 0.5) : Colors.transparent),
                      ),
                      child: ExcludeSemantics(
                        child: AnimatedScale(
                          scale: lit && !calm ? 1.12 : 1,
                          duration: spring,
                          curve: Curves.easeOutBack,
                          child: more
                              ? Icon(widget.icon, size: 18, color: c.accent)
                              : Text(widget.emoji ?? '', textScaler: TextScaler.noScaling, style: kText(size: 18, height: 1.1)),
                        ),
                      ),
                    ),
                  ),
                  const Gap(8),
                  T(widget.label, size: 12, w: lit ? 700 : 600, align: TextAlign.center, max: 2, h: 1.2, color: lit ? c.fg : null),
                  if (status != null) Padding(padding: const EdgeInsets.only(top: 4), child: T(status.$1, size: 11, w: 600, max: 1, color: tone)),
                  const SizedBox(width: double.infinity),
                ]),
                if (status != null && status.$2 != 'success')
                  Positioned(top: -4, right: 2, child: _Dot(tone == c.dangerFg ? KColors.danger : KColors.gold300, pulse: !calm)),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// A small status dot with a soft glow that breathes.
class _Dot extends StatefulWidget {
  final Color color;
  final bool pulse;
  const _Dot(this.color, {required this.pulse});
  @override
  State<_Dot> createState() => _DotState();
}

class _DotState extends State<_Dot> with SingleTickerProviderStateMixin {
  late final AnimationController a = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));
  @override
  void initState() {
    super.initState();
    if (widget.pulse) a.repeat(reverse: true);
  }

  @override
  void dispose() {
    a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: a,
        builder: (_, _) => Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(
            color: widget.color,
            shape: BoxShape.circle,
            boxShadow: [BoxShadow(color: widget.color.withValues(alpha: 0.55), blurRadius: 3 + 5 * a.value, spreadRadius: 1.5 * a.value)],
          ),
        ),
      );
}

/// Every bill type, group by group. "Other Bills" (pay or transfer for your own saved bills) sits in the last group.
class BillGroups extends StatelessWidget {
  final List<Json> groups;
  final ValueChanged<Json?> onPick; // null: Other Bills
  final bool other;
  const BillGroups(this.groups, this.onPick, {super.key, this.other = true});
  @override
  Widget build(BuildContext context) {
    final all = [...groups, if (other && !groups.any((g) => g['code'] == 'OTHER')) {'code': 'OTHER', 'name': 'Other', 'emoji': '🧾', 'categories': []}];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final g in all) ...[
        Padding(padding: const EdgeInsets.only(bottom: 10), child: T('${g['emoji']}  ${g['name']}', w: 700)),
        BillGrid(columns: 3, [
          for (final x in jsonList(g['categories'])) BillTile(emoji: '${x['emoji']}', label: '${x['name']}', onTap: () => onPick(x)),
          if (other && g['code'] == 'OTHER') BillTile(emoji: '🧾', label: 'Other Bills', onTap: () => onPick(null)),
        ]),
        const Gap(22),
      ],
    ]);
  }
}

class _AllBills extends StatefulWidget {
  final List<Json> groups;
  final ValueChanged<Json?> onPick;
  const _AllBills(this.groups, this.onPick);
  @override
  State<_AllBills> createState() => _AllBillsState();
}

class _AllBillsState extends State<_AllBills> {
  String q = '';
  @override
  Widget build(BuildContext context) {
    final needle = q.trim().toLowerCase();
    final shown = needle.isEmpty
        ? widget.groups
        : [
            for (final g in widget.groups)
              {...g, 'categories': jsonList(g['categories']).where((c) => '${c['name']} ${c['short_name'] ?? ''} ${g['name']}'.toLowerCase().contains(needle)).toList()},
          ].where((g) => (g['categories'] as List).isNotEmpty).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SearchField(value: q, placeholder: 'Electricity, rent, school fees…', onChanged: (v) => setState(() => q = v)),
      const Gap(20),
      if (shown.isEmpty) Muted('No bills match “$q”.', align: TextAlign.center) else BillGroups(shown, widget.onPick, other: needle.isEmpty),
    ]);
  }
}

// ── Bills & Payments page ──
class BillPayScreen extends StatefulWidget {
  final String tab;
  const BillPayScreen({super.key, required this.tab});
  @override
  State<BillPayScreen> createState() => _BillPayScreenState();
}

class _BillPayScreenState extends State<BillPayScreen> with Loads {
  late String tab = ['upcoming', 'pending', 'paid', 'failed'].contains(widget.tab) ? widget.tab : 'all';
  String q = '', cat = '', error = '', catError = '';
  Json? catalogue, overview;
  List<Json>? saved, pays;
  Timer? _wait;
  int _turn = 0;

  bool get byPayment => tab == 'paid' || tab == 'failed';
  @override
  void dispose() {
    _wait?.cancel();
    super.dispose();
  }

  @override
  Future<void> load() async {
    final turn = ++_turn, payments = byPayment;
    final query = Uri(queryParameters: {if (payments) 'state': tab.toUpperCase(), if (payments) 'per_page': '50', if (q.trim().isNotEmpty) 'q': q.trim(), if (cat.isNotEmpty) 'category': cat}).query;
    final got = await Future.wait([
      BillCatalogue.get().then((c) => put(() {
            catalogue = c ?? catalogue;
            catError = c == null ? BillCatalogue.error : '';
          })),
      auth.api('/bills/overview').then((r) => put(() => r.ok ? overview = r.data : error = r.message)),
      auth.api('${payments ? '/bills/payments' : '/bills/saved'}${query.isEmpty ? '' : '?$query'}'),
    ]);
    if (turn != _turn) return;
    final r = got[2] as ApiResult;
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) payments ? pays = jsonList(r.data['payments']) : saved = jsonList(r.data['billers']);
    });
  }

  void soon() {
    _wait?.cancel();
    _wait = Timer(const Duration(milliseconds: 250), load);
  }

  @override
  Widget build(BuildContext context) {
    final cats = BillCatalogue.categories(catalogue), off = cats.where((c) => c['live'] != true).toList(), n = (overview?['counts'] as Map?) ?? const {};
    String count(String label, dynamic v) => v == null ? label : '$label $v';
    final processing = jsonList(overview?['processing']);
    final states = {'upcoming': ['DUE_SOON', 'UPCOMING'], 'pending': ['OVERDUE', 'DUE_TODAY']}[tab];
    final shown = saved?.where((s) => states == null || states.contains(s['due_state'])).toList();
    return KPage(back: ('/dashboard', 'Home'), title: 'Bills & Payments', text: 'Recharges, utilities, rent, fees and subscriptions — saved billers, due dates and receipts in one place.', onRefresh: load, children: [
      if (off.isNotEmpty)
        Note(tone: 'warn', title: off.length == cats.length ? "Live bill payment isn't switched on yet" : "Some bills can't be paid yet", text: "${off.first['reason'] ?? ''} Payments stay disabled until then, so no money is ever taken for a bill Kredo can't pay."),
      if (catError.isNotEmpty && catalogue == null) LoadError(catError, load)
      else if (catalogue == null) const Bone(240)
      else BillGroups(jsonList(catalogue!['groups']), (c) => context.push(c == null ? '/dashboard/bill-pay/other' : categoryPath(c['code']))),
      Segmented(
        value: tab,
        tabs: [
          ('all', count('All bills', n['saved'])),
          ('upcoming', count('Upcoming', n['upcoming'])),
          ('pending', count('Pending', overview == null ? null : (toNum(n['pending']) ?? 0) + (toNum(n['processing']) ?? 0))),
          ('paid', count('Paid', n['paid'])),
          ('failed', count('Failed', n['failed'])),
        ],
        onChanged: (t) {
          setState(() {
            tab = t;
            pays = null;
          });
          load();
        },
      ),
      twoUp(SearchField(value: q, placeholder: 'Search bills', onChanged: (v) {
        setState(() => q = v);
        soon();
      }), KSelect(value: cat, placeholder: 'All types', options: [('', 'All types'), for (final c in cats) ('${c['code']}', '${c['name']}')], onChanged: (v) {
        setState(() => cat = v);
        load();
      })),
      if (error.isNotEmpty) LoadError(error, load),
      KCard(
        pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        child: byPayment
            ? pays == null
                ? const Bones(2, 60)
                : pays!.isEmpty
                    ? Empty(icon: tab == 'paid' ? LucideIcons.wallet : LucideIcons.circleX, title: tab == 'paid' ? 'No paid bills yet' : 'No failed payments', text: tab == 'paid' ? 'Bills you pay through Kredo appear here with their receipts.' : "Payments that didn't go through appear here.")
                    : Lined([for (final p in pays!) _PaymentRow(p)])
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (tab == 'pending') Lined([for (final p in processing) _PaymentRow(p)]),
                if (shown == null) const Bones(2, 60)
                else if (shown.isEmpty && !(tab == 'pending' && processing.isNotEmpty))
                  Empty(
                    icon: LucideIcons.receiptText,
                    title: tab == 'all' ? (q.isNotEmpty || cat.isNotEmpty ? 'No bills match' : 'No saved billers yet') : tab == 'upcoming' ? 'No upcoming bills' : 'Nothing pending',
                    text: tab == 'all' ? "Choose a bill type above, enter your details and save it — Kredo reminds you before it's due." : tab == 'upcoming' ? 'Saved bills with a due date in the future appear here.' : 'No overdue bills and no payments in progress.',
                  )
                else Lined([for (final s in shown) _savedRow(s)]),
              ]),
      ),
    ]);
  }

  Widget _savedRow(Json s) {
    final st = dueState[s['due_state']];
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: LineItem(
        leading: IconTile(null, emoji: '${s['emoji']}', size: 42, bg: context.c.surface2),
        title: '${s['is_favourite'] == true ? '★ ' : ''}${savedName(s)}',
        sub: [s['category_name'], s['account_label'], if (s['next_due_date'] != null) fmtDate(s['next_due_date']), if (s['amount'] != null) fmtINR(s['amount'])].join(' · '),
        below: st == null ? null : Align(alignment: Alignment.centerLeft, child: Pill(s['due_state'] == 'UPCOMING' ? dueText(s['next_due_date']) : st.$1, tone: st.$2)),
        onTap: () => context.push(categoryPath(s['category'], '?saved=${s['id']}')),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          KButton('Pay', small: true, onTap: () => context.push(categoryPath(s['category'], '?saved=${s['id']}'))),
          IconButton(onPressed: () => _menu(s), tooltip: 'More actions for ${savedName(s)}', icon: Icon(LucideIcons.ellipsisVertical, size: 18, color: context.c.muted)),
        ]),
      ),
    );
  }

  Future<void> _menu(Json s) async {
    final act = await showSheet<String>(context, title: savedName(s), subtitle: '${s['account_label'] ?? ''}', builder: (sheet) {
      Widget item(IconData i, String label, String v) => LineItem(leading: Icon(i, size: 19, color: v == 'delete' ? sheet.c.dangerFg : sheet.c.muted), title: label, onTap: () => Navigator.pop(sheet, v));
      return Column(children: [
        item(LucideIcons.star, s['is_favourite'] == true ? 'Remove favourite' : 'Mark as favourite', 'fav'),
        item(LucideIcons.pencil, 'Edit details', 'edit'),
        if (s['next_due_date'] != null) item(LucideIcons.circleCheck, 'Paid elsewhere', 'paid'),
        item(LucideIcons.trash2, 'Delete', 'delete'),
      ]);
    });
    if (act == null || !mounted) return;
    final path = '/bills/saved/${s['id']}';
    if (act == 'edit') {
      context.push(categoryPath(s['category'], '?saved=${s['id']}&edit=1'));
      return;
    }
    if (act == 'delete') {
      final ok = await confirm(context, title: 'Delete this biller?', danger: true, label: 'Delete', message: '${savedName(s)} (${s['account_label']}) will be removed with its reminders. Past payments stay in your history.', onConfirm: () async {
        final r = await auth.api(path, method: 'DELETE');
        return r.ok ? null : r.message;
      });
      if (ok) toast('success', 'Biller deleted.');
      if (ok) app.reload();
      return;
    }
    final r = act == 'fav' ? await auth.api(path, method: 'PATCH', body: {'is_favourite': s['is_favourite'] != true}) : await auth.post('$path/paid-elsewhere');
    if (!r.ok) return toast('error', r.message);
    if (act == 'paid') toast('success', r.message);
    app.reload();
  }
}

class _PaymentRow extends StatelessWidget {
  final Json p;
  const _PaymentRow(this.p);

  /// Who received the money: the biller, or the payee's bank account or UPI ID (masked).
  String get _to {
    final r = p['recipient'] as Map?;
    if (r == null) return '${p['biller_name']}';
    final parts = r['type'] == 'BANK' ? [r['account_holder'] ?? r['name'], r['bank_name'], r['account_number']] : r['type'] == 'UPI' ? [r['name'], r['upi']] : [r['name'] ?? p['biller_name']];
    return parts.where((x) => x != null && '$x'.isNotEmpty).join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final st = billState[p['state']] ?? billState['PROCESSING']!, why = p['state'] == 'FAILED' ? '${p['failure_reason'] ?? p['fulfilment_message'] ?? ''}' : '';
    return LineItem(
      leading: IconTile(null, emoji: '${p['emoji']}', size: 42, bg: context.c.surface2),
      title: '${fmtINR(p['total'])} · $_to',
      sub: '${p['category_name']} · ${p['account_label']} · ${fmtDateTime(p['created_at'])}',
      below: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${p['transaction_id']}${why.isEmpty ? '' : ' · $why'}', size: 11.5, mono: true, color: context.c.subtle, max: 2), const Gap(4), Pill(st.$1, tone: st.$2)]),
      arrow: true,
      onTap: () => context.push('/dashboard/bill-pay/payments/${p['payment_id']}'),
    );
  }
}

// ── Following a payment ──
/// Asks the server about a payment every 3 seconds (for 2 minutes) while it is still open.
mixin FollowsPayment<W extends StatefulWidget> on State<W> {
  Json? payment;
  Timer? _next;
  static bool isOpen(dynamic state) => state == 'AWAITING_PAYMENT' || state == 'PROCESSING';

  Future<ApiResult> follow(String id, [int tries = 0]) async {
    _next?.cancel();
    final r = await auth.api('/bills/payments/$id');
    if (!mounted) return r;
    if (r.ok) setState(() => payment = (r.data['payment'] as Map).cast<String, dynamic>());
    if (r.ok ? isOpen(payment!['state']) : tries > 0 && r.offline) {
      if (tries < 40) _next = Timer(const Duration(seconds: 3), () => follow(id, tries + 1));
    } else if (r.ok && tries > 0) {
      app.reload();
    }
    return r;
  }

  @override
  void dispose() {
    _next?.cancel();
    super.dispose();
  }
}

/// The outcome and every detail of a bill payment, as the server reports it.
class BillReceipt extends StatelessWidget {
  final Json p;
  const BillReceipt(this.p, {super.key});

  @override
  Widget build(BuildContext context) {
    final state = '${p['state']}', st = billState[state] ?? billState['PROCESSING']!, charged = p['status'] == 'SUCCESS', refund = '${p['refund_status'] ?? 'NONE'}', method = '${p['payment_method'] ?? ''}';
    final card = p['card'] as Map?, used = '${p['card_used'] ?? ''}';
    // Charged on a card other than the one chosen (or not on a card): the biller isn't paid and it is refunded.
    final wrongCard = card != null && charged && state == 'FAILED' && (!method.startsWith('credit_card') || used.length < 4 || !'${card['label']}'.endsWith(used.substring(used.length - 4)));
    final wrongMethod = p['pay_from'] == 'BANK' && p['category'] == 'CREDIT_CARD' && charged && state == 'FAILED' && !['upi', 'net_banking', 'debit_card'].contains(method);
    final said = '${p['fulfilment_message'] ?? ''}';
    final message = switch (state) {
      'PAID' => 'Paid to ${p['biller_name']}. Keep the biller reference for your records.',
      'AWAITING_PAYMENT' => "Waiting for you to complete the payment in ${gatewayName(p['provider'])}'s window.",
      'CANCELLED' => 'This payment was cancelled before any money was taken.',
      'FAILED' => p['status'] == 'FAILED'
          ? '${p['failure_reason'] ?? "The payment didn't go through. If money left your account, your bank will refund it."}'
          : (wrongCard || wrongMethod) && said.isNotEmpty
              ? said
              : switch (refund) {
                  'REFUNDED' => "The biller couldn't accept this payment. The full amount has been refunded to your original payment method.",
                  'PARTIAL' => 'Part of this payment has been refunded to your original payment method.',
                  'REQUESTED' => "The biller couldn't accept this payment, so we've started a full refund to your original payment method (usually 5–7 working days).",
                  _ => "The biller couldn't accept this payment. Our support team will refund you — contact support with the transaction ID.",
                },
      _ => charged
          ? "Your payment is confirmed and the biller is processing it. This updates automatically — please don't pay again."
          : "Waiting for confirmation from the payment provider. This updates automatically — please don't pay again.",
    };
    final to = p['recipient'] as Map?;
    Widget row(String k, dynamic v, {bool mono = false}) => v == null || '$v'.trim().isEmpty ? const SizedBox.shrink() : KRow(k, '$v', mono: mono);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Center(child: StatusMark({'PAID': 'success', 'FAILED': 'failed', 'CANCELLED': 'cancelled'}[state] ?? 'pending', size: state == 'PAID' ? 92 : 64)),
      const Gap(12),
      Center(child: T(fmtINR(p['total']), size: 30, w: 800, ls: -0.6)),
      const Gap(8),
      Center(child: Semantics(liveRegion: true, child: Pill(st.$1, tone: st.$2))),
      const Gap(12),
      Muted(message, align: TextAlign.center),
      const Gap(20),
      DetailBox([
        Row(children: [Icon(LucideIcons.receiptText, size: 16, color: context.c.fg), const Gap(8), const T('Transaction details', w: 600)]),
        const Gap(4),
        row('Transaction ID', p['transaction_id'], mono: true),
        row('Bill', '${p['emoji'] ?? ''} ${p['category_name']}'),
        if (to != null && (to['type'] == 'BANK' || to['type'] == 'UPI')) ...[
          row('To', to['name']),
          row('Account holder', to['account_holder']),
          row('Bank', to['bank_name']),
          row('Account number', to['account_number']),
          row('IFSC', to['ifsc'], mono: true),
          row('UPI ID', to['upi']),
        ] else ...[row('Biller', p['biller_name']), row('Account', p['account_label'])],
        row('Plan', p['plan_description']),
        FeeLines(p),
        row('Chosen card', card?['label']),
        if (method.isNotEmpty) row('Paid with', '${titleCase(method)} $used'),
        if (state == 'FAILED' && charged && !wrongCard && !wrongMethod) row("Biller's reason", said),
        row('${gatewayName(p['provider'])} payment ID', p['provider_payment_id'], mono: true),
        row('Biller reference', p['fulfilment_ref'], mono: true),
        if (refund != 'NONE') row('Refund', {'REQUESTED': 'On its way', 'PARTIAL': 'Partly refunded', 'REFUNDED': 'Refunded'}[refund] == null ? 'Being handled by support' : '${{'REQUESTED': 'On its way', 'PARTIAL': 'Partly refunded', 'REFUNDED': 'Refunded'}[refund]}${p['refund_ref'] == null ? '' : ' · ${p['refund_ref']}'}'),
        row('Created', fmtDateTime(p['created_at'])),
        if (p['fulfilled_at'] != null) row('Paid to biller', fmtDateTime(p['fulfilled_at'])),
        if (p['provider_mode'] == 'test') Padding(padding: const EdgeInsets.only(top: 4), child: T('Sandbox (test mode) — no real money moved.', size: 12, color: context.c.warningFg)),
      ]),
    ]);
  }
}

class BillPaymentScreen extends StatefulWidget {
  final String id;
  const BillPaymentScreen({super.key, required this.id});
  @override
  State<BillPaymentScreen> createState() => _BillPaymentScreenState();
}

class _BillPaymentScreenState extends State<BillPaymentScreen> with FollowsPayment {
  String error = '';
  Future<void> load() async {
    final r = await follow(widget.id);
    if (mounted) setState(() => error = r.ok ? '' : r.message);
  }

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  Widget build(BuildContext context) {
    final p = payment;
    return KPage(back: ('/dashboard/bill-pay', 'Bills & Payments'), title: 'Payment receipt', onRefresh: load, children: [
      if (p == null) error.isNotEmpty ? LoadError(error, load) : const Bone(320)
      else ...[
        KCard(child: BillReceipt(p)),
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          ButtonPair(
            KButton('All bills', kind: 'secondary', full: true, onTap: () => context.push('/dashboard/bill-pay')),
            KButton(p['state'] == 'PAID' ? 'Pay again' : 'Try again', full: true, onTap: () => context.push(categoryPath(p['category'], p['saved_biller_id'] != null ? '?saved=${p['saved_biller_id']}' : ''))),
          ),
          const Gap(10),
          if (p['state'] != 'CANCELLED' && !FollowsPayment.isOpen(p['state'])) DownloadButton.receipt('bill-${p['payment_id']}', p['transaction_id'], full: true),
          if (p['state'] != 'PAID') KButton('Get help', kind: 'ghost', full: true, icon: LucideIcons.lifeBuoy, onTap: () => context.push('/dashboard/help?new=1&ref=${Uri.encodeQueryComponent('${p['transaction_id']}')}')),
        ]),
      ],
    ]);
  }
}

/// The payment gateway's return address. The address proves nothing: the server checks with the gateway.
class BillReturnScreen extends StatefulWidget {
  final String orderId;
  const BillReturnScreen({super.key, required this.orderId});
  @override
  State<BillReturnScreen> createState() => _BillReturnScreenState();
}

class _BillReturnScreenState extends State<BillReturnScreen> {
  late String error = widget.orderId.isEmpty ? 'This link has no payment reference.' : '';
  @override
  void initState() {
    super.initState();
    if (widget.orderId.isEmpty) return;
    auth.post('/bills/payments/verify', {'order_id': widget.orderId}).then((r) {
      if (!mounted) return;
      r.ok ? context.go('/dashboard/bill-pay/payments/${r.data['payment']['payment_id']}') : setState(() => error = r.message);
    });
  }

  @override
  Widget build(BuildContext context) => KPage(title: 'Payment status', text: 'We confirm every payment directly with the payment gateway.', children: [KCard(child: error.isNotEmpty ? Note(tone: 'error', text: error) : const Loading(label: 'Checking payment status'))]);
}

// ── The pay form ──
const _freq = [('', "Doesn't repeat"), ('MONTHLY', 'Every month'), ('QUARTERLY', 'Every 3 months'), ('HALF_YEARLY', 'Every 6 months'), ('YEARLY', 'Every year')];
const _monthly = ['MOBILE_POSTPAID', 'BROADBAND', 'CABLE_TV', 'ELECTRICITY', 'CREDIT_CARD', 'LOAN_REPAYMENT'];
const _confirmKey = 'payee_account_confirm';

/// A category's own form → fetch the bill, choose a plan or enter an amount → review → MPIN → payment gateway → receipt.
/// `saved` pays (or with `edit`, edits) a saved biller.
class BillFormScreen extends StatefulWidget {
  final String category, saved, issuer, last4;
  final bool edit;
  const BillFormScreen({super.key, required this.category, this.saved = '', this.edit = false, this.issuer = '', this.last4 = ''});
  @override
  State<BillFormScreen> createState() => _BillFormScreenState();
}

class _BillFormScreenState extends State<BillFormScreen> with FollowsPayment {
  Json? cat, saved, fetched, plan, review;
  List<Json>? billers, plans, cards;
  List<String> states = [];
  Json values = {};
  Map<String, String> errors = {};
  String pageError = '', planQ = '', amount = '', amountErr = '', nickname = '', nextDue = '', repeats = '', again = '', busy = '', payCard = '', cardErr = '', banner = '', notice = '', _key = '';
  bool save = false, showStatus = false;
  Json _body = {};

  bool get transfer => cat?['payee'] == true;
  String get code => '${cat?['code']}';
  static const _operatorCategories = {'MOBILE_PREPAID', 'MOBILE_POSTPAID', 'DTH', 'BROADBAND'};
  Json? get bill => (fetched?['bill'] as Map?)?.cast<String, dynamic>();

  @override
  void initState() {
    super.initState();
    start();
  }

  Future<void> start() async {
    setState(() => pageError = '');
    final c = await BillCatalogue.get();
    if (!mounted) return;
    if (c == null) return setState(() => pageError = BillCatalogue.error);
    final found = BillCatalogue.categories(c).where((x) => '${x['code']}'.toLowerCase() == widget.category.toLowerCase()).firstOrNull;
    if (found == null) return context.go('/dashboard/bill-pay');
    final init = <String, dynamic>{};
    // The customer's own number is filled in only when the profile carries it unmasked.
    final digits = '${auth.user?['mobile_number'] ?? ''}'.replaceAll(RegExp(r'\D'), ''), own = digits.length > 10 ? digits.substring(digits.length - 10) : digits;
    if (RegExp(r'^[6-9]\d{9}$').hasMatch(own)) {
      if (['MOBILE_PREPAID', 'MOBILE_POSTPAID'].contains(found['code'])) init['mobile'] = own;
      if (found['code'] == 'CREDIT_CARD') init['registered_mobile'] = own;
    }
    if (found['code'] == 'CREDIT_CARD' && widget.issuer.isNotEmpty && RegExp(r'^\d{4}$').hasMatch(widget.last4)) init.addAll({'biller': 'CREDIT_CARD:${widget.issuer}', 'card_last4': widget.last4});
    if (found['payee'] == true) init['payee_type'] = 'BANK';
    setState(() {
      cat = found;
      values = init;
      save = found['payee'] == true;
      if (found['code'] == 'CREDIT_CARD') payCard = 'BANK';
    });
    auth.api('/bills/billers?category=${found['code']}').then((r) => mounted
        ? setState(() {
            r.ok ? billers = jsonList(r.data['billers']) : banner = r.message;
            states = [for (final s in r.data['states'] as List? ?? const []) '$s'];
          })
        : null);
    auth.api('/cards').then((r) => mounted
        ? setState(() {
            cards = jsonList(r.data['cards']);
            if (cards!.isEmpty && payCard.isEmpty) payCard = 'BANK';
          })
        : null);
    if (widget.saved.isEmpty) return;
    final r = await auth.api('/bills/saved/${widget.saved}');
    if (!mounted) return;
    if (!r.ok) return setState(() => banner = r.message);
    final s = (r.data['biller'] as Map).cast<String, dynamic>();
    setState(() {
      saved = s;
      values = {...init, ...(s['details'] as Map? ?? const {}).cast<String, dynamic>(), if (s['biller'] != null) 'biller': s['biller']};
      again = '${s['details']?['payee_account'] ?? ''}';
      nickname = '${s['nickname'] ?? ''}';
      nextDue = '${s['next_due_date'] ?? ''}';
      repeats = '${s['frequency'] ?? ''}';
      if (s['amount'] != null) amount = (toNum(s['amount']) ?? 0).toStringAsFixed(2);
    });
  }

  List<Json> get fields => jsonList(cat?['fields']);
  bool get hasBiller => fields.any((f) => f['type'] == 'biller');
  Json? get biller => billers?.where((b) => b['code'] == values['biller']).firstOrNull ?? (billers?.length == 1 ? billers!.first : null);
  Json get full => {...values, if (!hasBiller) 'biller': biller?['code']};
  Json get base => {'category': code, 'biller': full['biller'], 'details': detailsFrom(cat!, values)};
  String get plainAmount => amount.replaceAll(',', '');

  void set(String k, dynamic v) => setState(() {
        values = {...values, k: v, if (k == 'state') 'biller': ''};
        errors.remove(k);
        if (k == 'state') errors.remove('biller');
        fetched = plans = plan = review = null;
        banner = '';
      });

  bool check() {
    final e = validateForm(cat!, full, biller: biller, amount: toNum(amount));
    String clean(dynamic v) => '${v ?? ''}'.replaceAll(RegExp(r'\s'), '');
    final acct = clean(values['payee_account']);
    // Typed twice so a wrong account number is caught before money is sent. The second one is never sent or stored.
    if (fields.any((f) => f['key'] == 'payee_account') && full['payee_type'] == 'BANK' && acct.isNotEmpty && e['payee_account'] == null && clean(again) != acct) {
      e[_confirmKey] = again.isEmpty ? 'Re-enter the account number.' : "The account numbers don't match.";
    }
    setState(() => errors = e);
    return e.isEmpty;
  }

  void refused(ApiResult r) => setState(() {
        final rest = {...r.errors};
        amountErr = rest.remove('amount') ?? amountErr;
        cardErr = rest.remove('card_id') ?? cardErr;
        errors = rest;
        if (r.errors.isEmpty) banner = r.message;
      });

  Future<ApiResult?> call(String what, String path, Json body, {String method = 'POST'}) async {
    if (busy.isNotEmpty) return null;
    setState(() {
      busy = what;
      banner = '';
    });
    final r = await auth.api(path, method: method, body: body);
    if (!mounted) return null;
    setState(() => busy = '');
    return r;
  }

  Future<void> fetchBill() async {
    if (!check()) return;
    final r = await call('fetch', '/bills/fetch', base);
    if (r == null) return;
    if (!r.ok) return refused(r);
    setState(() {
      fetched = r.data;
      // The biller's due date becomes the reminder unless one is set.
      if (bill!['due_date'] != null && nextDue.isEmpty) {
        nextDue = '${bill!['due_date']}';
        if (repeats.isEmpty && _monthly.contains(code)) repeats = 'MONTHLY';
      }
      amount = cat!['amount_entered'] == true ? '' : (toNum(bill!['amount']) ?? 0).toStringAsFixed(2);
      amountErr = '';
    });
  }

  Future<void> loadPlans() async {
    if (!check()) return;
    final r = await call('plans', '/bills/plans', base);
    if (r == null) return;
    r.ok ? setState(() => plans = jsonList(r.data['plans'])) : refused(r);
  }

  Future<void> goReview() async {
    if (!check()) return;
    final e = validateBillAmount(amount, cat!, bill);
    setState(() {
      amountErr = e;
      cardErr = payCard.isEmpty ? 'Choose how to pay.' : '';
    });
    if (e.isNotEmpty || payCard.isEmpty) return;
    FocusScope.of(context).unfocus();
    final body = {
      ...base, 'amount': plainAmount, 'bill_token': fetched?['bill_token'], 'plan_id': plan?['plan_id'],
      if (payCard == 'BANK') 'pay_from': 'BANK' else ...{'pay_from': 'CARD', 'card_id': payCard},
    }..removeWhere((_, v) => v == null);
    final r = await call('review', '/bills/payments/review', body);
    if (r == null) return;
    if (!r.ok) return refused(r);
    setState(() {
      _key = newIdempotencyKey();
      _body = body;
      review = r.data;
      notice = '';
    });
  }

  /// A coupon or points changed: the server prices it again. Gives back an error message, or ''.
  Future<String> reprice(String offer, bool points) async {
    final body = {..._body}..remove('offer_code')..remove('use_points');
    if (offer.isNotEmpty) body['offer_code'] = offer;
    if (points) body['use_points'] = true;
    final r = await call('reprice', '/bills/payments/review', body);
    if (r == null) return '';
    if (!r.ok) return r.errors['offer_code'] ?? r.message;
    setState(() {
      _key = newIdempotencyKey(); // a different price is a different payment
      _body = body;
      review = r.data;
    });
    return '';
  }

  /// Creates the payment once the MPIN is right, then opens the payment gateway. Its window closing proves nothing: the server verifies.
  Future<void> pay() async {
    ApiResult? made;
    setState(() => notice = '');
    final ok = await askMpin(context, subtitle: '${transfer ? 'Transfer' : 'Pay'} ${fmtINR(review!['total'])} · ${transfer ? review!['category_name'] : review!['biller_name']}', onSubmit: (mpin) async {
      made = await auth.post('/bills/payments/session', {
        ..._body, 'mpin': mpin, 'idempotency_key': _key,
        if (saved != null) 'saved_biller_id': saved!['id'] else if (save) ...{'save': true, if (nickname.trim().isNotEmpty) 'nickname': nickname.trim()},
      });
      return ['MPIN_INVALID', 'MPIN_REQUIRED'].contains(made!.code) ? made!.message : null;
    });
    if (!ok || made == null || !mounted) return;
    final r = made!;
    if (!r.ok) {
      if (r.code == 'PAYMENT_IN_PROGRESS' && r.data['payment_id'] != null) {
        setState(() => showStatus = true);
        follow('${r.data['payment_id']}');
      } else {
        setState(() => notice = r.message);
      }
      return;
    }
    final id = '${r.data['payment']['payment_id']}', co = (r.data['checkout'] as Map? ?? const {}).cast<String, dynamic>();
    setState(() {
      payment = (r.data['payment'] as Map).cast<String, dynamic>();
      busy = 'pay';
    });
    void status() {
      setState(() {
        busy = '';
        showStatus = true;
      });
      follow(id);
    }

    final options = co['provider'] == 'RAZORPAY' ? (co['options'] as Map?)?.cast<String, dynamic>() : null;
    if (co['payment_session_id'] == null && options == null) return status();
    final (:end, :signed) = options != null ? await openRazorpay(options) : (end: await openCashfree('${co['payment_session_id']}', '${co['environment']}'), signed: const <String, String>{});
    if (!mounted) return;
    if (end == CheckoutEnd.returned) {
      final v = await auth.post('/bills/payments/verify', {'order_id': co['order_id'], ...signed});
      if (!mounted) return;
      if (v.ok) payment = (v.data['payment'] as Map).cast<String, dynamic>();
      return status();
    }
    final c = await auth.post('/bills/payments/$id/cancel');
    if (!mounted) return;
    if (c.ok && c.data['payment']?['state'] == 'CANCELLED') {
      setState(() {
        busy = '';
        payment = null;
        _key = newIdempotencyKey();
        notice = end == CheckoutEnd.failed ? "Couldn't load the secure payment window. Check your connection and try again." : 'Payment cancelled. No money was taken.';
      });
    } else {
      status(); // money may have moved: show what the server knows
    }
  }

  Future<void> saveBiller() async {
    if (!check()) return;
    final repeat = cat!['recurring'] == true;
    final body = {...base, 'nickname': nickname.trim(), if (!repeat) ...{'next_due_date': nextDue.isEmpty ? null : nextDue, 'frequency': repeats.isEmpty ? null : repeats}, if (repeat && amount.isNotEmpty) 'amount': plainAmount};
    final r = await call('save', saved != null ? '/bills/saved/${saved!['id']}' : '/bills/saved', body, method: saved != null ? 'PATCH' : 'POST');
    if (r == null) return;
    if (!r.ok) return refused(r);
    toast('success', r.message);
    app.reload();
    if ((widget.edit || saved == null) && mounted) context.canPop() ? context.pop() : context.go('/dashboard/bill-pay');
  }

  // ── Drawing it ──
  @override
  Widget build(BuildContext context) {
    const back = ('/dashboard/bill-pay', 'Bills & Payments');
    if (pageError.isNotEmpty) return KPage(back: back, title: 'Bills', children: [LoadError(pageError, start)]);
    final c = cat;
    if (c == null || (widget.saved.isNotEmpty && saved == null && banner.isEmpty)) return const KPage(back: back, title: 'Bills', children: [Bone(360)]);
    final title = '${c['emoji']} ${c['name']}';
    if (showStatus) {
      final p = payment;
      return KPage(key: const ValueKey('status'), back: back, title: title, children: [
        KCard(child: p == null ? const Bone(320) : BillReceipt(p)),
        ButtonPair(
          KButton('View receipt', kind: 'secondary', full: true, onTap: p == null ? null : () => context.go('/dashboard/bill-pay/payments/${p['payment_id']}')),
          KButton('Done', full: true, onTap: () => context.go('/dashboard')),
        ),
      ]);
    }
    if (review != null) {
      return PopScope(
        canPop: false,
        onPopInvokedWithResult: (done, _) => done || busy.isNotEmpty ? null : setState(() => review = null),
        child: KPage(key: const ValueKey('review'), title: transfer ? 'Review transfer' : 'Review payment', children: _review(c)),
      );
    }
    // Continuing with saved details shows a summary and asks only for the amount; any problem opens the full form.
    final compact = saved != null && !widget.edit && errors.isEmpty;
    final live = c['live'] == true, flow = c['flow'];
    final canAmount = flow == 'AMOUNT' || flow == 'PLANS' || (flow == 'FETCH' && fetched != null);
    return KPage(key: const ValueKey('form'), back: back, title: title, text: widget.edit ? 'Edit the saved details.' : saved != null ? '${savedName(saved!)} · ${saved!['account_label']}' : null, children: [
      if (!live) Note(tone: 'warn', title: 'Live payment unavailable', text: '${c['reason'] ?? ''}'),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (banner.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 16), child: Note(tone: 'error', text: banner)),
          if (compact) _savedSummary(c) else ...[if (code == 'CREDIT_CARD') _pickCard(), ..._fields()],
          if (flow == 'FETCH' && fetched != null) _billPanel(),
          if (flow == 'PLANS' && plans != null) _planList(),
          if (canAmount) ..._amount(c),
          if (canAmount && !widget.edit) _payWith(),
          const Gap(6),
          if (flow == 'FETCH' && fetched == null) KButton('Fetch bill', full: true, loading: busy == 'fetch', onTap: live ? fetchBill : null),
          if (flow == 'PLANS' && plans == null) Padding(padding: const EdgeInsets.only(bottom: 10), child: KButton('Browse plans', kind: 'secondary', full: true, loading: busy == 'plans', onTap: live ? loadPlans : null)),
          if (canAmount && !widget.edit) KButton(transfer ? 'Review transfer' : 'Review payment', full: true, loading: busy == 'review', onTap: goReview),
          if (!live && flow != 'AMOUNT') Padding(padding: const EdgeInsets.only(top: 12), child: Muted('${flow == 'FETCH' ? 'Fetching bills' : 'Live plans'} need the bill-payment provider. You can still save this biller and get reminders.', size: 12)),
        ]),
      ),
      if (!compact) _saveCard(c),
      CategoryTransferPanel(category: c, bill: saved),
    ]);
  }

  Widget _gap(Widget w) => Padding(padding: const EdgeInsets.only(bottom: 16), child: w);

  Widget _savedSummary(Json c) => _gap(DetailBox([
        Row(children: [
          IconTile(null, emoji: '${c['emoji']}', size: 44, bg: context.c.surface),
          const Gap(12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Eyebrow(transfer ? 'Paying to' : 'Saved details'),
              T(savedName(saved!), size: 16, w: 700, max: 1),
              Muted('${saved!['account_label']}${values['payee_ifsc'] != null ? ' · ${values['payee_ifsc']}' : ''}', max: 2),
            ]),
          ),
        ]),
        const Gap(10),
        KButton('Edit details', kind: 'secondary', small: true, icon: LucideIcons.pencil, onTap: () => context.push(categoryPath(code, '?saved=${saved!['id']}&edit=1'))),
        const Gap(10),
        const Muted('Saved securely — encrypted, account number masked. Kredo never stores your card number, CVV, PIN or OTP.', size: 12),
      ]));

  /// Credit card bill: choose one of the linked cards.
  Widget _pickCard() => cards == null || cards!.isEmpty
      ? const SizedBox.shrink()
      : _gap(FieldShell(
          label: 'Your cards',
          child: Column(children: [
            for (final k in cards!)
              ChoiceTile(on: values['card_last4'] == k['last4'], title: '${k['provider']['short_name']} ${k['masked_number']}', leading: BankLogo((k['provider'] as Map).cast<String, dynamic>(), size: 36), onTap: () {
                set('biller', cardBillerCode(k));
                set('card_last4', '${k['last4']}');
                setState(() => errors = {});
              }),
          ])));

  List<Widget> _fields() => [
        for (final f in fields)
          if (fieldVisible(f, full)) ...[
            _gap(f['type'] == 'biller' && billers == null ? const Bone(74) : _field(f)),
            if (f['key'] == 'payee_account')
              _gap(KField(label: 'Re-enter account number', keyboard: TextInputType.number, allow: RegExp(r'\d'), maxLength: 18, value: again, error: errors[_confirmKey], onChanged: (v) => setState(() {
                again = v;
                errors.remove(_confirmKey);
              }))),
          ],
      ];

  Widget _field(Json f) {
    final type = '${f['type']}', key = '${f['key']}', account = type == 'account';
    final label = account && biller?['account_label'] != null ? '${biller!['account_label']}' : '${f['label']}', hint = account ? '${biller?['account_hint'] ?? f['hint'] ?? ''}' : f['hint'] as String?;
    final optional = f['required'] != true && f['required_if'] == null && f['required_over'] == null, value = '${values[key] ?? ''}', error = errors[key];
    Widget pick(List<Option> options, {String placeholder = 'Select', bool enabled = true, Widget Function(Option o)? leading}) => KSelect(label: label, hint: hint, error: error, optional: optional, value: value, options: options, placeholder: placeholder, enabled: enabled, leading: leading, onChanged: (v) => set(key, v));
    switch (type) {
      case 'biller':
        final wait = states.isNotEmpty && '${values['state'] ?? ''}'.isEmpty;
        final list = states.isNotEmpty ? billers!.where((b) => b['state'] == values['state']) : billers!;
        return pick([for (final b in list) ('${b['code']}', '${b['name']}')], placeholder: wait ? 'Choose your state first' : 'Select ${label.toLowerCase()}', enabled: !wait,
            leading: _operatorCategories.contains(code) ? (o) => OperatorLogo(o.$1, o.$2) : null);
      case 'state':
        return pick([for (final s in states) (s, s)], placeholder: 'Select state');
      case 'select':
        final options = <Option>[for (final o in f['options'] as List) ('${o[0]}', '${o[1]}')];
        return key == 'payee_type' ? FieldShell(label: label, error: error, child: Segmented(full: true, value: value, tabs: options, onChanged: (v) => set(key, v))) : pick(options);
      case 'day':
        return pick([for (var d = 1; d <= 28; d++) ('$d', '$d')], placeholder: 'Select day');
      case 'date':
        return KDate(label: label, hint: hint, error: error, optional: optional, value: value, onChanged: (v) => set(key, v));
    }
    final numeric = ['mobile', 'bank_account', 'digits4'].contains(type);
    return KField(
      key: ValueKey(key), label: label, hint: hint, error: error, optional: optional, placeholder: f['placeholder'] as String?, value: value,
      upper: ['vehicle', 'ifsc', 'pan', 'ref', 'account'].contains(type),
      keyboard: type == 'mobile' ? TextInputType.phone : numeric ? TextInputType.number : type == 'email' || type == 'upi' ? TextInputType.emailAddress : null,
      maxLength: type == 'digits4' ? 4 : type == 'mobile' ? 14 : (toNum(f['max_len']) ?? 60).toInt(),
      onChanged: (v) => set(key, v),
    );
  }

  Widget _billPanel() {
    final b = bill!, tag = code == 'FASTAG', balance = b['extra']?['balance'];
    Widget fact(String k, dynamic v) => v == null ? const SizedBox.shrink() : SizedBox(width: 130, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(k, size: 12, color: Colors.white60), T('$v', w: 600, color: Colors.white)]));
    return _gap(DarkPanel(children: [
      T(tag ? 'FASTAG ACCOUNT' : 'AMOUNT DUE', size: 12, w: 600, ls: 1.6, color: const Color(0xCCB3FFEA)),
      const Gap(4),
      T(tag ? 'Balance ${balance == null ? '—' : fmtINR(balance)}' : fmtINR(b['amount']), size: tag ? 24 : 30, w: 800, color: Colors.white),
      const Gap(12),
      Wrap(spacing: 14, runSpacing: 10, children: [
        fact('Name', b['customer_name']),
        fact('Due date', b['due_date'] == null ? null : fmtDate(b['due_date'])),
        fact('Bill number', b['bill_number']),
        fact('Minimum due', b['min_amount'] == null ? null : fmtINR(b['min_amount'])),
      ]),
      const Gap(8),
      GestureDetector(
        onTap: busy.isEmpty ? fetchBill : null,
        child: Row(mainAxisSize: MainAxisSize.min, children: [const Icon(LucideIcons.refreshCw, size: 14, color: Color(0xFFB3FFEA)), const Gap(6), T(busy == 'fetch' ? 'Fetching…' : 'Fetch again', size: 13, w: 600, color: const Color(0xFFB3FFEA))]),
      ),
    ]));
  }

  Widget _planList() {
    final needle = planQ.trim().toLowerCase(), shown = plans!.where((p) => '${p['amount']} ${p['description']} ${p['validity']}'.toLowerCase().contains(needle)).toList();
    return _gap(Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SearchField(value: planQ, placeholder: 'Search plans', onChanged: (v) => setState(() => planQ = v)),
      const Gap(10),
      if (shown.isEmpty) const Muted('No plans match.')
      else
        ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 340),
          child: ListView(shrinkWrap: true, children: [
            for (final p in shown)
              ChoiceTile(on: plan?['plan_id'] == p['plan_id'], leading: T(inr(p['amount']), w: 700, size: 16), title: '${p['validity'] ?? 'Plan'}', sub: '${p['description'] ?? ''}', onTap: () => setState(() {
                plan = p;
                amount = (toNum(p['amount']) ?? 0).toStringAsFixed(2);
                amountErr = '';
              })),
          ]),
        ),
    ]));
  }

  List<Widget> _amount(Json c) {
    final partial = bill?['partial_allowed'] == true, fixed = bill != null && !partial && c['amount_entered'] != true;
    final quick = partial ? [('Minimum due · ', bill!['min_amount']), ('Total due · ', bill!['amount'])] : [for (final v in c['presets'] as List? ?? const []) ('', v)];
    return [
      _gap(MoneyField(
        label: code == 'FASTAG' ? 'Recharge amount' : c['flow'] == 'PLANS' ? 'Amount — or choose a plan' : transfer ? 'Amount to transfer' : 'Amount',
        hint: partial ? 'You can pay the full amount, the minimum due or any amount in between.' : '₹${groupIn(toNum(c['min_amount']) ?? 0)} – ₹${groupIn(toNum(c['max_amount']) ?? 0)}',
        placeholder: '0.00', value: amount, error: amountErr, enabled: !fixed,
        onChanged: (v) => setState(() {
          amount = v;
          amountErr = '';
          plan = null;
        }),
      )),
      if (quick.any((x) => x.$2 != null))
        _gap(Wrap(spacing: 8, runSpacing: 8, children: [
          for (final x in quick)
            if (x.$2 != null) Chipper('${x.$1}${inr(x.$2)}', onTap: () => setState(() {
              amount = (toNum(x.$2) ?? 0).toStringAsFixed(2);
              amountErr = '';
            })),
        ])),
    ];
  }

  /// A bank account (UPI, net banking, debit card) or one of the linked credit cards. A credit card bill can only be paid from a
  /// bank account.
  Widget _payWith() {
    final bankOnly = code == 'CREDIT_CARD';
    void choose(String v) => setState(() {
          payCard = v;
          cardErr = '';
        });
    return _gap(FieldShell(
      label: 'Pay with',
      error: cardErr,
      hint: "${bankOnly ? "A credit card can't be used to pay off a credit card. " : ''}You'll finish in the payment gateway's secure window. Kredo never sees your card number, CVV, UPI PIN or OTP.",
      child: Column(children: [
        ChoiceTile(on: payCard == 'BANK', leading: const IconTile(LucideIcons.landmark, size: 36), title: 'Bank account', sub: 'UPI, net banking or debit card', onTap: () => choose('BANK')),
        if (!bankOnly)
          if (cards == null) const Bone(56)
          else for (final k in cards!) ChoiceTile(on: payCard == '${k['card_id']}', leading: BankLogo((k['provider'] as Map).cast<String, dynamic>(), size: 36), title: '${k['provider']['short_name']} ${k['masked_number']}', onTap: () => choose('${k['card_id']}')),
      ]),
    ));
  }

  Widget _saveCard(Json c) {
    final recurring = c['recurring'] == true;
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [Icon(LucideIcons.save, size: 17, color: context.c.accent), const Gap(8), Expanded(child: Heading(saved != null ? (transfer ? 'Saved details' : 'Saved biller') : transfer ? 'Save these details' : 'Save this biller', size: 16)), if (saved?['is_favourite'] == true) const Pill('★ Favourite', tone: 'gold')]),
        const Gap(4),
        Muted(recurring ? 'Kredo reminds you before every due date.' : "Pay it in two taps next time and get reminded before it's due."),
        const Gap(16),
        KField(label: 'Nickname', optional: true, maxLength: 60, placeholder: code == 'RENT' ? 'e.g. Flat rent' : 'e.g. Home', value: nickname, error: errors['nickname'], onChanged: (v) => setState(() => nickname = v)),
        const Gap(16),
        if (!recurring)
          _gap(twoUp(KDate(label: 'Next due', optional: true, placeholder: 'None', value: nextDue, error: errors['next_due_date'], onChanged: (v) => setState(() => nextDue = v)), KSelect(label: 'Repeats', value: repeats, options: _freq, error: errors['frequency'], onChanged: (v) => setState(() => repeats = v)))),
        if (saved?['next_due_date'] != null) _gap(Muted('Next due ${fmtDate(saved!['next_due_date'])}${saved!['last_paid_at'] != null ? ' · last paid ${fmtDate(saved!['last_paid_at'])}' : ''}', size: 12)),
        KButton(saved != null ? (transfer ? 'Update details' : 'Update biller') : transfer ? 'Save details' : 'Save biller', kind: widget.edit ? 'primary' : 'secondary', full: true, loading: busy == 'save', onTap: saveBiller),
      ]),
    );
  }

  List<Widget> _review(Json c) {
    final r = review!, upi = full['payee_type'] == 'UPI', acct = '${values['payee_account'] ?? ''}', live = r['live'] == true, paying = busy == 'pay';
    final detail = ['SCHOOL_FEES', 'COLLEGE_FEES', 'EDUCATION', 'EXAM_FEES'].contains(code) ? 'Student' : ['RENT', 'MAINTENANCE'].contains(code) ? 'Property' : 'Details';
    return [
      DetailBox(accent: true, [
        KRow(transfer ? 'For' : 'Bill', '${c['emoji']} ${r['category_name']}'),
        if (!transfer) KRow('Biller', '${r['biller_name']}'),
        KRow(transfer ? detail : 'Account', '${r['account_label']}'),
        if (transfer)
          if (upi) KRow('Paid to (UPI)', '${values['payee_upi'] ?? ''}')
          else ...[
            KRow('Account holder', '${values['payee_name'] ?? ''}'),
            if ('${values['payee_bank'] ?? ''}'.isNotEmpty) KRow('Bank', '${values['payee_bank']}'),
            KRow('Account number', '••••${acct.length > 4 ? acct.substring(acct.length - 4) : acct}'),
            KRow('IFSC', '${values['payee_ifsc'] ?? ''}'.toUpperCase(), mono: true),
          ],
        if (plan != null) KRow('Plan', [plan!['validity'], plan!['description']].where((x) => x != null).join(' · ')),
        if (r['due_date'] != null) KRow('Due date', fmtDate(r['due_date'])),
        FeeLines(r),
        KRow('Pay with', '${r['pay_label']}'),
        KRow('Via', '${r['gateway'] ?? 'Cashfree'} secure checkout${r['mode'] == 'test' ? ' (sandbox)' : ''}'),
      ]),
      SavingsBox(rewards: (r['rewards'] as Map?)?.cast<String, dynamic>(), busy: busy.isNotEmpty, onChange: reprice),
      if (saved == null)
        Column(children: [
          KCheck(value: save, onChanged: (v) => setState(() => save = v), child: T(transfer ? 'Save these details securely for next time' : 'Save this biller for next time')),
          if (save) KField(value: nickname, placeholder: 'Nickname (optional)', semantics: 'Nickname', maxLength: 60, onChanged: (v) => setState(() => nickname = v)),
        ]),
      if (notice.isNotEmpty) Note(tone: 'error', text: notice),
      if (!live) Note(tone: 'warn', text: '${r['reason'] ?? ''}'),
      Muted(
        "${r['gateway'] ?? 'Cashfree'}'s secure window opens next. Your payment details are entered there, never in Kredo.${r['card'] != null ? ' Pay with your ${r['card']['label']} there; if another card or method is used, ${transfer ? "the money isn't sent" : "the bill isn't paid"} and the full amount is refunded.' : code == 'CREDIT_CARD' ? ' Pay by UPI, net banking or debit card; a payment made on credit is refunded in full.' : ''} "
        '${transfer ? 'The transfer is marked done only after ${r['gateway'] ?? 'Cashfree'} confirms the payment and the payout partner confirms the money reached this account.' : 'Your bill is marked paid only after ${r['gateway'] ?? 'Cashfree'} confirms the payment and the biller accepts it.'}',
        size: 12,
      ),
      SlideToPay(label: 'Slide to ${transfer ? 'transfer' : 'pay'} ${fmtINR(r['total'])}', loading: paying, onConfirm: live && busy.isEmpty ? pay : null),
      KButton('Edit', kind: 'ghost', icon: LucideIcons.arrowLeft, full: true, onTap: busy.isEmpty ? () => setState(() => review = null) : null),
    ];
  }
}

/// The dark green panel behind the most important figure on a screen.
class DarkPanel extends StatelessWidget {
  final List<Widget> children;
  final double pad;
  const DarkPanel({super.key, required this.children, this.pad = 18});
  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        padding: EdgeInsets.all(pad),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(22),
          border: Border.all(color: const Color(0x1FFFFFFF)),
          gradient: const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xFF0A0F0D), Color(0xFF14211D), Color(0xFF023D2E)]),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
      );
}
