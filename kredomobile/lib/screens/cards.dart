/// Cards: linked credit cards, what is due on each, and their details.
library;

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';
import 'bills.dart' show payCardPath;

Json _bank(Json card) => (card['provider'] as Map).cast<String, dynamic>();

/// The card details form in a sheet, for screens outside Cards (the card insights page). Gives back the saved message.
Future<String?> editCardDetails(BuildContext context, Json c) {
  final lock = ValueNotifier(false);
  return showSheet<String>(context, title: 'Card details', subtitle: '${_bank(c)['name']} ${c['masked_number']}', busy: lock, builder: (_) => _DetailsForm(c, lock));
}
int _left(Json bill) => (toNum(bill['days_left']) ?? 0).toInt();
bool _open(Json card) => card['bill'] != null && card['bill']['status'] != 'PAID';

/// Bill state as words and a tone.
(String, String) billBadge(Json bill) {
  if (bill['status'] == 'PAID') return ('Paid', 'success');
  final d = _left(bill);
  return (dueLabel(d), d <= 0 ? 'danger' : d <= 5 ? 'warning' : 'neutral');
}

/// Share of a card's limit in use. Over 30% is amber, over 75% red; the number is always shown beside it.
class Utilization extends StatelessWidget {
  final dynamic value;
  const Utilization(this.value, {super.key});
  @override
  Widget build(BuildContext context) {
    final v = toNum(value);
    if (v == null) return const SizedBox.shrink();
    return Padding(padding: const EdgeInsets.only(top: 6), child: Meter(v / 100, label: 'Credit used', color: v > 75 ? KColors.danger : v > 30 ? KColors.warning : context.c.accent));
  }
}

class Meter extends StatelessWidget {
  final double value; // 0–1
  final Color? color;
  final double height;
  final String label;
  const Meter(num value, {super.key, this.color, this.height = 6, this.label = ''}) : value = value + 0.0;
  @override
  Widget build(BuildContext context) => Semantics(
        label: label.isEmpty ? null : '$label ${(value * 100).round()}%',
        child: ClipRRect(
          borderRadius: BorderRadius.circular(99),
          child: TweenAnimationBuilder<double>(
            tween: Tween(begin: 0, end: value.clamp(0, 1)),
            duration: Duration(milliseconds: context.calm ? 0 : 800),
            curve: Curves.easeOutCubic,
            builder: (_, v, _) => ExcludeSemantics(child: LinearProgressIndicator(value: v, minHeight: height, color: color ?? context.c.accent, backgroundColor: context.c.surface2)),
          ),
        ),
      );
}

class CardsScreen extends StatefulWidget {
  const CardsScreen({super.key});
  @override
  State<CardsScreen> createState() => _CardsScreenState();
}

class _CardsScreenState extends State<CardsScreen> with Loads {
  List<Json>? cards;
  Json? summary;
  String error = '', front = '', busy = '';

  @override
  Future<void> load() async {
    final r = await auth.api('/cards');
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) {
        cards = jsonList(r.data['cards']);
        summary = (r.data['summary'] as Map?)?.cast<String, dynamic>();
      }
    });
  }

  Future<void> link() async {
    final done = await showSheet<bool>(context, title: 'Link a credit card', subtitle: 'Choose your bank or card provider.', builder: (sheet) => CardLinker(onLinked: (_) => Navigator.pop(sheet, true)));
    if (done == true) saved('Card linked.');
  }

  void saved(String message) {
    toast('success', message);
    app.reload();
  }

  Future<void> primary(Json c) async {
    setState(() => busy = '${c['card_id']}');
    final r = await auth.post('/cards/${c['card_id']}/primary');
    put(() => busy = '');
    r.ok ? saved('${_bank(c)['short_name']} ${c['masked_number']} is now your primary card.') : toast('error', r.message);
  }

  Future<void> remove(Json c) async {
    final ok = await confirm(context, title: 'Remove this card?', danger: true, label: 'Remove card', message: 'Your ${_bank(c)['name']} card ${c['masked_number']} will be removed from your account.', onConfirm: () async {
      final r = await auth.api('/cards/${c['card_id']}', method: 'DELETE');
      return r.ok ? null : r.message;
    });
    if (ok) saved('Card removed.');
  }

  Future<void> sheet(String title, String sub, Widget Function(ValueNotifier<bool> busy) body) async {
    final lock = ValueNotifier(false);
    final msg = await showSheet<String>(context, title: title, subtitle: sub, busy: lock, builder: (_) => body(lock));
    if (msg != null) saved(msg);
  }

  void bill(Json c) => sheet(_open(c) ? 'Edit card bill' : 'Add card bill', '${_bank(c)['name']} ${c['masked_number']} — from your latest card statement.', (b) => _BillForm(c, b));
  void paid(Json c) => sheet('Mark bill as paid', "A payment you made to ${_bank(c)['short_name']} outside Kredo (net banking, the bank's app…).", (b) => _PaidForm(c, b));
  void details(Json c) => sheet('Card details', '${_bank(c)['name']} ${c['masked_number']}', (b) => _DetailsForm(c, b));
  void history(Json c) => showSheet<void>(context, title: 'Bill history', subtitle: '${_bank(c)['name']} ${c['masked_number']}', builder: (_) => _BillHistory(c));

  @override
  Widget build(BuildContext context) {
    final list = cards;
    return KPage(
      back: ('/dashboard', 'Home'),
      title: 'Cards',
      text: "Your credit cards, what's due on each and when. Add a bill from your statement to get reminders.",
      action: list != null && list.isNotEmpty ? KButton('Link card', icon: LucideIcons.plus, small: true, onTap: link) : null,
      onRefresh: load,
      children: [
        if (error.isNotEmpty) LoadError(error, load)
        else if (list == null) const Bones(2, 230)
        else if (list.isEmpty) Empty(icon: LucideIcons.creditCard, title: 'No linked cards', text: 'Link your credit cards to track their bills and due dates.', action: KButton('Link a card', icon: LucideIcons.plus, small: true, onTap: link))
        else ..._body(list),
      ],
    );
  }

  List<Widget> _body(List<Json> list) {
    final top = list.where((c) => '${c['card_id']}' == front).firstOrNull ?? list.where((c) => c['is_primary'] == true).firstOrNull ?? list.first;
    final open = list.where(_open).toList()..sort((a, b) => '${a['bill']['due_date']}'.compareTo('${b['bill']['due_date']}'));
    final unknown = list.where((c) => c['outstanding'] == null).length, known = list.length > unknown;
    final total = toNum(summary?['total_outstanding']) ?? open.fold<num>(0, (n, c) => n + (toNum(c['bill']['remaining']) ?? 0));
    final limited = list.where((c) => c['available_credit'] != null).toList();
    final b = _open(top) ? (top['bill'] as Map).cast<String, dynamic>() : null, name = '${_bank(top)['short_name']} ${top['masked_number']}';
    return [
      CardStack(cards: list, frontId: '${top['card_id']}', holder: '${auth.user?['full_name'] ?? ''}', onFront: (id) => setState(() => front = id)),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (top['credit_limit'] != null) ...[
            Row(children: [const Expanded(child: Muted('Used of limit')), T('${top['utilization'] != null ? '${top['utilization']}% of ' : ''}${inr(top['credit_limit'])}', w: 700)]),
            Utilization(top['utilization']),
            const Gap(8),
          ] else ...[
            _addLimit(top),
            const Gap(10),
          ],
          KRow(name, b != null ? fmtINR(b['remaining']) : top['bill'] != null ? 'All paid' : 'No bill added', strong: true),
          if (b != null) ...[
            KRow('Due date', Wrap(alignment: WrapAlignment.end, crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, runSpacing: 4, children: [T(fmtDate(b['due_date'])), Pill(billBadge(b).$1, tone: billBadge(b).$2)])),
            const Gap(8),
            KButton('Pay ${fmtINR(b['remaining'])}', full: true, onTap: () => context.push(payCardPath(top))),
          ],
        ]),
      ),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Eyebrow('Card bills'),
          KRow('Total outstanding', known ? T(fmtINR(total), w: 700) : const Muted('Add a bill to see it')),
          if (known && unknown > 0) Muted('${unknown == 1 ? '1 card has' : '$unknown cards have'} no bill added', size: 12, align: TextAlign.right),
          KRow('Cards with a bill due', '${open.length} of ${list.length}'),
          if (limited.isNotEmpty) KRow('Available credit', fmtINR(limited.fold<num>(0, (n, c) => n + (toNum(c['available_credit']) ?? 0)))),
          KRow('Next due', open.isEmpty ? '—' : '${_bank(open.first)['short_name']} · ${fmtDate(open.first['bill']['due_date'])}'),
          const Gap(8),
          KButton('Pay card bills together', kind: 'secondary', icon: LucideIcons.layers, full: true, onTap: () => context.push('/dashboard/cards/pay')),
          const Gap(6),
          KButton('Autopay', kind: 'ghost', icon: LucideIcons.repeat, full: true, onTap: () => context.push('/dashboard/autopay')),
          const Gap(6),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(top['confirmed'] == true ? LucideIcons.shieldCheck : LucideIcons.info, size: 14, color: top['confirmed'] == true ? context.c.primary : context.c.subtle),
            const Gap(6),
            Expanded(child: Muted('$name: ${top['verification_label']}', size: 12)),
          ]),
        ]),
      ),
      for (final c in list) _cardPanel(c),
    ];
  }

  /// Banks don't share a card's limit, so the customer adds it once; until then say so plainly and make adding it one tap.
  Widget _addLimit(Json c) {
    final col = context.c;
    return Material(
      color: col.accentSoft,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => details(c),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 10, 10),
          child: Row(children: [
            Icon(LucideIcons.gauge, size: 18, color: col.accent),
            const Gap(10),
            const Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                T('Credit limit not added', w: 700, size: 14),
                Muted('Add it to see available credit and how much you have used', size: 12),
              ]),
            ),
            const Gap(8),
            T('Add', w: 700, size: 14, color: col.accent),
            Icon(LucideIcons.chevronRight, size: 16, color: col.accent),
          ]),
        ),
      ),
    );
  }

  Widget _cardPanel(Json c) {
    final col = context.c, bank = _bank(c), id = '${c['card_id']}', owed = toNum(c['outstanding']), nick = '${c['nickname'] ?? ''}';
    return KCard(
      pad: const EdgeInsets.all(15),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          BankLogo(bank),
          const Gap(12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              T(nick.isEmpty ? '${bank['name']}' : nick, w: 700, size: 15, max: 2),
              Muted('${c['masked_number']}', size: 13),
              const Gap(4),
              Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                if (c['is_primary'] == true) const Pill('Primary', tone: 'gold', icon: LucideIcons.star),
                Muted([if (nick.isNotEmpty) bank['name'], if (bank['card_product_name'] != null) bank['card_product_name'], 'Linked ${fmtDate(c['verified_at'])}'].join(' · '), size: 12),
              ]),
            ]),
          ),
          const Gap(8),
          Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
            const Muted('Outstanding', size: 12),
            owed == null ? T('No bill added', size: 13, color: col.subtle) : T(fmtINR(owed), size: 17, w: 800, color: owed > 0 ? col.fg : col.successFg),
          ]),
        ]),
        if (c['credit_limit'] != null) ...[
          const Gap(12),
          Mixed([if (c['available_credit'] != null) ...[B(inr(c['available_credit'])), ' available of '], '${inr(c['credit_limit'])} limit', if (c['utilization'] != null) ' · ${c['utilization']}% used'], size: 12),
          Utilization(c['utilization']),
        ] else ...[
          const Gap(10),
          _addLimit(c),
        ],
        Wrap(spacing: 16, children: [
          KButton(c['credit_limit'] != null ? 'Card details' : 'Add limit and details', kind: 'link', onTap: () => details(c)),
          KButton('View card insights', kind: 'link', onTap: () => context.push('/dashboard/cards/$id')),
          KButton('Payments', kind: 'link', onTap: () => context.push('/dashboard/history?card=$id')),
          if (c['is_primary'] != true) KButton('Make primary', kind: 'link', loading: busy == id, onTap: () => primary(c)),
          KButton('Remove', kind: 'link', onTap: () => remove(c)),
        ]),
        const Gap(8),
        _billStrip(c),
      ]),
    );
  }

  Widget _billStrip(Json c) {
    final col = context.c;
    if (c['bill'] == null) {
      return Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(border: Border.all(color: col.lineStrong), borderRadius: BorderRadius.circular(16)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Muted('No bill added yet — add it from your statement to get reminders.'),
          const Gap(10),
          KButton('Add bill', kind: 'secondary', small: true, icon: LucideIcons.plus, onTap: () => bill(c)),
        ]),
      );
    }
    final b = (c['bill'] as Map).cast<String, dynamic>(), open = _open(c), d = _left(b), st = billBadge(b), tone = toneOf(col, open && d < 0 ? 'danger' : open && d <= 5 ? 'warning' : 'neutral');
    final min = toNum(b['minimum_remaining']) ?? 0;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(color: tone.bg, border: Border.all(color: tone.line), borderRadius: BorderRadius.circular(16)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Muted(open ? ((toNum(b['paid_amount']) ?? 0) > 0 ? 'Left to pay' : 'Total due') : 'Last bill', size: 12),
              T(fmtINR(open ? b['remaining'] : b['total_due']), size: 20, w: 800),
              Muted('${open && min > 0 ? 'Minimum ${fmtINR(min)} · ' : ''}Due ${fmtDate(b['due_date'])}${b['source'] == 'BBPS' ? ' · fetched from your bank' : ''}', size: 12),
            ]),
          ),
          Pill(st.$1, tone: st.$2, icon: open ? LucideIcons.calendarClock : LucideIcons.circleCheck),
        ]),
        const Gap(12),
        Wrap(spacing: 8, runSpacing: 8, children: [
          if (open) ...[
            KButton('Pay bill', small: true, onTap: () => context.push(payCardPath(c))),
            KButton('Mark as paid', kind: 'secondary', small: true, onTap: () => paid(c)),
            KButton('Edit', kind: 'ghost', small: true, icon: LucideIcons.pencil, onTap: () => bill(c)),
          ] else
            KButton('Add next bill', kind: 'secondary', small: true, icon: LucideIcons.plus, onTap: () => bill(c)),
          KButton('History', kind: 'ghost', small: true, icon: LucideIcons.history, onTap: () => history(c)),
        ]),
      ]),
    );
  }
}

/// A form in a sheet: values, errors and a busy flag that stops the sheet from closing mid-save.
abstract class SheetForm extends StatefulWidget {
  final ValueNotifier<bool> busy;
  const SheetForm(this.busy, {super.key});
}

mixin FormKit<W extends SheetForm> on State<W> {
  Map<String, String> errors = {};
  String banner = '', working = '';

  Future<ApiResult> run(Future<ApiResult> Function() call, [String what = 'save']) async {
    setState(() {
      working = what;
      banner = '';
      widget.busy.value = true;
    });
    final r = await call();
    widget.busy.value = false;
    if (mounted) {
      setState(() {
        working = '';
        if (!r.ok) r.errors.isNotEmpty ? errors = r.errors : banner = r.message;
      });
    }
    return r;
  }

  Widget form(List<Widget> xs) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (banner.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 14), child: Note(tone: 'error', text: banner)),
        for (final (i, w) in xs.indexed) Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 16), child: w),
      ]);
}

Widget twoUp(Widget a, Widget b) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: a), const Gap(12), Expanded(child: b)]);

class _BillForm extends SheetForm {
  final Json card;
  const _BillForm(this.card, super.busy);
  @override
  State<_BillForm> createState() => _BillFormState();
}

class _BillFormState extends State<_BillForm> with FormKit {
  late final Json? open = _open(widget.card) ? (widget.card['bill'] as Map).cast<String, dynamic>() : null;
  late final f = <String, String>{for (final k in ['total_due', 'minimum_due', 'due_date', 'statement_date']) k: '${open?[k] ?? ''}'};
  void set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });

  Future<void> save() async {
    final total = toNum(f['total_due']) ?? 0, min = toNum(f['minimum_due']) ?? 0;
    final e = {
      if (total <= 0) 'total_due': 'Enter the total amount due.',
      if (f['due_date']!.isEmpty) 'due_date': 'Enter the due date.',
      if (min > total && total > 0) 'minimum_due': 'The minimum due cannot be more than the total due.',
    };
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    final r = await run(() => auth.api('/cards/${widget.card['card_id']}/bill', method: 'PUT', body: {
          'total_due': f['total_due']!.replaceAll(',', ''), 'minimum_due': f['minimum_due']!.isEmpty ? '0' : f['minimum_due']!.replaceAll(',', ''), 'due_date': f['due_date'],
          if (f['statement_date']!.isNotEmpty) 'statement_date': f['statement_date'],
        }));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  Future<void> remove() async {
    final r = await run(() => auth.api('/cards/${widget.card['card_id']}/bill', method: 'DELETE'), 'delete');
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) => form([
        twoUp(MoneyField(label: 'Total due', placeholder: '25,400', value: f['total_due']!, error: errors['total_due'], onChanged: (v) => set('total_due', v)),
            MoneyField(label: 'Minimum due', optional: true, placeholder: '1,270', value: f['minimum_due']!, error: errors['minimum_due'], onChanged: (v) => set('minimum_due', v))),
        twoUp(KDate(label: 'Due date', value: f['due_date']!, error: errors['due_date'], onChanged: (v) => set('due_date', v)),
            KDate(label: 'Statement', optional: true, value: f['statement_date']!, error: errors['statement_date'], last: DateTime.now(), onChanged: (v) => set('statement_date', v))),
        const Muted('Kredo reminds you before the due date (Settings → Notifications). Paying through Bills & Payments updates this automatically.', size: 12),
        Row(children: [
          if (open != null) Padding(padding: const EdgeInsets.only(right: 8), child: KButton('Remove', kind: 'ghost', icon: LucideIcons.trash2, loading: working == 'delete', onTap: working.isEmpty ? remove : null)),
          Expanded(child: KButton('Save bill', full: true, loading: working == 'save', onTap: working.isEmpty ? save : null)),
        ]),
      ]);
}

class _PaidForm extends SheetForm {
  final Json card;
  const _PaidForm(this.card, super.busy);
  @override
  State<_PaidForm> createState() => _PaidFormState();
}

class _PaidFormState extends State<_PaidForm> with FormKit {
  String choice = 'full', custom = '';
  Json get b => (widget.card['bill'] as Map).cast<String, dynamic>();

  Future<void> save() async {
    final amount = choice == 'full' ? '${b['remaining']}' : choice == 'min' ? '${b['minimum_remaining']}' : custom.replaceAll(',', '');
    if ((toNum(amount) ?? 0) <= 0) return setState(() => errors = {'amount': 'Enter the amount you paid.'});
    final r = await run(() => auth.post('/cards/${widget.card['card_id']}/bill/payments', {'amount': amount}));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) {
    final min = toNum(b['minimum_remaining']) ?? 0;
    Widget option(String k, String label, [dynamic v]) => ChoiceTile(on: choice == k, title: label, sub: v == null ? null : fmtINR(v), leading: IconTile(k == 'custom' ? LucideIcons.pencil : LucideIcons.wallet, size: 36), onTap: () => setState(() {
          choice = k;
          errors = {};
        }));
    return form([
      Column(children: [option('full', 'Full amount', b['remaining']), if (min > 0 && min < (toNum(b['remaining']) ?? 0)) option('min', 'Minimum due', min), option('custom', 'Other amount')]),
      if (choice == 'custom') MoneyField(label: 'Amount paid', placeholder: '0.00', autofocus: true, value: custom, error: errors['amount'], onChanged: (v) => setState(() {
        custom = v;
        errors = {};
      }))
      else if (errors['amount'] != null) Note(tone: 'error', text: errors['amount']),
      KButton('Mark paid', full: true, loading: working.isNotEmpty, onTap: save),
    ]);
  }
}

class _BillHistory extends StatefulWidget {
  final Json card;
  const _BillHistory(this.card);
  @override
  State<_BillHistory> createState() => _BillHistoryState();
}

class _BillHistoryState extends State<_BillHistory> with Loads {
  List<Json>? rows;
  @override
  Future<void> load() async {
    final r = await auth.api('/cards/${widget.card['card_id']}/bills');
    put(() => rows = jsonList(r.data['bills']));
  }

  @override
  Widget build(BuildContext context) => rows == null
      ? const Bone(120)
      : rows!.isEmpty
          ? const Muted('No bills yet.')
          : Lined([
              for (final b in rows!)
                LineItem(
                  title: fmtINR(b['total_due']),
                  sub: 'Due ${fmtDate(b['due_date'])}${b['paid_at'] != null ? ' · paid ${fmtDate(b['paid_at'])}' : ''}${b['source'] == 'BBPS' ? ' · fetched from your bank' : ''}',
                  trailing: Pill(billBadge(b).$1, tone: billBadge(b).$2),
                ),
            ]);
}

/// Card details the customer fills in (never the card number or CVV).
class _DetailsForm extends SheetForm {
  final Json card;
  const _DetailsForm(this.card, super.busy);
  @override
  State<_DetailsForm> createState() => _DetailsFormState();
}

class _DetailsFormState extends State<_DetailsForm> with FormKit {
  static const _keys = ['nickname', 'network', 'holder_name', 'expiry_month', 'expiry_year', 'credit_limit', 'statement_day', 'due_day'];
  late final f = {for (final k in _keys) k: '${widget.card[k] ?? ''}'};
  void set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });

  Future<void> save() async {
    // Only what changed is sent, so an untouched field can't be rejected.
    final body = <String, dynamic>{for (final k in _keys) if (f[k] != '${widget.card[k] ?? ''}') k: f[k]!.trim().isEmpty ? null : f[k]!.trim()};
    if (body['credit_limit'] != null) body['credit_limit'] = '${body['credit_limit']}'.replaceAll(',', '');
    if (body.isEmpty) return Navigator.pop(context);
    final r = await run(() => auth.api('/cards/${widget.card['card_id']}', method: 'PATCH', body: body));
    if (r.ok && mounted) Navigator.pop(context, 'Card details saved.');
  }

  @override
  Widget build(BuildContext context) {
    final year = DateTime.now().year;
    Widget text(String k, String label, {String? hint, String? placeholder, int max = 40, RegExp? allow}) =>
        KField(label: label, optional: true, hint: hint, placeholder: placeholder, maxLength: max, allow: allow, keyboard: allow == null ? null : TextInputType.number, value: f[k]!, error: errors[k], onChanged: (v) => set(k, v));
    Widget pick(String k, String label, List<Option> options) => KSelect(label: label, optional: true, placeholder: '—', value: f[k]!, error: errors[k], options: [('', '—'), ...options], onChanged: (v) => set(k, v));
    return form([
      text('nickname', 'Nickname', placeholder: 'e.g. Travel card'),
      pick('network', 'Network', const [('VISA', 'Visa'), ('MASTERCARD', 'Mastercard'), ('RUPAY', 'RuPay'), ('AMEX', 'American Express'), ('DINERS', 'Diners Club')]),
      text('holder_name', 'Name on card', max: 80),
      MoneyField(label: 'Credit limit', optional: true, placeholder: '2,00,000', value: f['credit_limit']!, error: errors['credit_limit'], onChanged: (v) => set('credit_limit', v)),
      twoUp(pick('expiry_month', 'Expiry month', [for (var i = 1; i <= 12; i++) ('$i', two(i))]), pick('expiry_year', 'Expiry year', [for (var i = 0; i <= 20; i++) ('${year + i}', '${year + i}')])),
      twoUp(text('statement_day', 'Statement day', hint: 'Day of the month', placeholder: '1 to 31', max: 2, allow: RegExp(r'\d')), text('due_day', 'Due day', hint: 'Day of the month', placeholder: '1 to 31', max: 2, allow: RegExp(r'\d'))),
      const Muted("Don't enter your card number or CVV anywhere in Kredo.", size: 12),
      ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton('Save', full: true, loading: working.isNotEmpty, onTap: save)),
    ]);
  }
}
