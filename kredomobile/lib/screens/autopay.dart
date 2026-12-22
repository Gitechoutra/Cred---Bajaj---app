/// Autopay for card bills and saved bills: what to pay, the most it may be, and how many days before the due date.
/// Kredo never pays on its own until the payment gateway turns on recurring payments for Kredo's account: until then,
/// on the autopay date the customer gets a notification and approves the payment.
library;

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart' show Json;
import '../core/format.dart';
import '../ui/kit.dart';
import 'cards.dart' show FormKit, SheetForm;

const _status = {'ACTIVE': ('On', 'success'), 'PAUSED': ('Paused', 'warning'), 'CANCELLED': ('Cancelled', 'neutral')};
const _run = {
  'ACTION_NEEDED': 'Waiting for you to approve',
  'CHARGED': 'Paid automatically',
  'OVER_LIMIT': 'Over your limit, not paid',
  'NOTHING_DUE': 'Nothing due',
  'ALREADY_PAID': 'Already paid',
};
String _clean(String v) => v.replaceAll(RegExp(r'[^\d.]'), '');
String _when(int n) => n == 0 ? 'On the due date' : '$n day${n == 1 ? '' : 's'} before the due date';

class AutopayScreen extends StatefulWidget {
  const AutopayScreen({super.key});
  @override
  State<AutopayScreen> createState() => _AutopayScreenState();
}

class _AutopayScreenState extends State<AutopayScreen> {
  Json? d;
  String error = '', busy = '';

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    final r = await auth.api('/autopay');
    if (!mounted) return;
    setState(() {
      error = r.ok ? '' : r.message;
      if (r.ok) d = r.data;
    });
  }

  List<Json> _list(dynamic x) => ((x as List?) ?? const []).map((e) => (e as Map).cast<String, dynamic>()).toList();

  Future<void> act(Json r, String what) async {
    setState(() => busy = '${r['id']}$what');
    final res = await auth.post('/autopay/${r['id']}/$what');
    if (!mounted) return;
    setState(() => busy = '');
    if (res.ok) {
      toast('success', {'pause': 'Autopay paused.', 'resume': 'Autopay is on again.', 'cancel': 'Autopay cancelled.'}[what]!);
      load();
    } else {
      toast('error', res.message);
    }
  }

  Future<void> edit([Json? rule]) async {
    final lock = ValueNotifier(false);
    final msg = await showSheet<String>(context, title: rule == null ? 'Set up autopay' : 'Change autopay', subtitle: rule?['name'] as String?, busy: lock,
        builder: (_) => _AutopayForm(d!, rule, lock));
    if (msg != null) {
      toast('success', msg);
      load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final x = d;
    final avail = x == null ? 0 : _list(x['available']['cards']).length + _list(x['available']['saved_bills']).length;
    return KPage(
      back: ('/dashboard/cards', 'Cards'),
      title: 'Autopay',
      text: 'Choose what to pay, your limit and how many days before the due date. You can pause or cancel any time.',
      onRefresh: load,
      action: avail > 0 ? KButton('Set up', small: true, icon: LucideIcons.plus, onTap: () => edit()) : null,
      children: [
        if (x == null)
          error.isNotEmpty ? LoadError(error, load) : const Bones(2, 140)
        else ...[
          if (x['charging']['available'] != true) Note(title: 'Kredo asks before it pays', text: '${x['charging']['reason']}', icon: LucideIcons.info),
          if (_list(x['rules']).isEmpty)
            Empty(
              icon: LucideIcons.repeat,
              title: 'No autopay yet',
              text: avail > 0 ? 'Set up autopay for a card bill or a saved bill.' : 'Link a card, or save a bill with a due date, to set up autopay.',
              action: avail > 0 ? KButton('Set up autopay', small: true, icon: LucideIcons.plus, onTap: () => edit()) : KButton('Go to cards', small: true, kind: 'secondary', onTap: () => context.go('/dashboard/cards')),
            )
          else
            for (final r in _list(x['rules'])) _rule(r),
        ],
      ],
    );
  }

  Widget _rule(Json r) {
    final st = _status[r['status']] ?? _status['ACTIVE']!, last = r['last_run'] as Map?;
    final days = (toNum(r['days_before']) ?? 0).toInt();
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Icon(LucideIcons.repeat, size: 18, color: context.c.primary),
          const Gap(8),
          Expanded(child: T('${r['name']}', w: 700)),
          Pill(r['paused_until'] != null ? '${st.$1} until ${fmtDate(r['paused_until'])}' : st.$1, tone: st.$2),
        ]),
        const Gap(6),
        KRow('Pays', r['amount_rule'] == 'FIXED' ? '${fmtINR(r['fixed_amount'])} each time' : '${r['amount_rule_label']}'),
        KRow('Limit per bill', fmtINR(r['max_amount'])),
        KRow('When', _when(days)),
        if (r['bill_due_date'] != null) KRow('This bill', '${fmtINR(r['bill_amount'])} · due ${fmtDate(r['bill_due_date'])}') else Muted('${r['note'] ?? ''}', size: 12),
        if (r['next_on'] != null) KRow('Autopay date', fmtDate(r['next_on'])),
        if (r['over_limit'] == true) Muted("This bill is more than your limit, so autopay won't pay it.", size: 12),
        if (last != null) Muted('Last: ${_run[last['status']] ?? last['status']} (${fmtDate(last['due_date'])}).', size: 12),
        const Gap(10),
        Wrap(spacing: 8, runSpacing: 8, children: [
          if (last?['status'] == 'ACTION_NEEDED') KButton('Approve payment', small: true, onTap: () => context.push('${r['pay_path']}')),
          KButton('Change', small: true, kind: 'secondary', onTap: () => edit(r)),
          if (r['status'] == 'ACTIVE')
            KButton('Pause', small: true, kind: 'ghost', icon: LucideIcons.pause, loading: busy == '${r['id']}pause', onTap: () => act(r, 'pause'))
          else
            KButton('Resume', small: true, kind: 'ghost', icon: LucideIcons.play, loading: busy == '${r['id']}resume', onTap: () => act(r, 'resume')),
          KButton('Cancel autopay', small: true, kind: 'ghost', icon: LucideIcons.trash2, onTap: () async {
            final yes = await confirm(context, title: 'Cancel autopay?', message: 'Autopay for ${r['name']} stops. Bills already paid are not affected.', label: 'Cancel autopay', danger: true);
            if (yes) act(r, 'cancel');
          }),
        ]),
      ]),
    );
  }
}

class _AutopayForm extends SheetForm {
  final Json d;
  final Json? rule;
  const _AutopayForm(this.d, this.rule, ValueNotifier<bool> busy) : super(busy);
  @override
  State<_AutopayForm> createState() => _AutopayFormState();
}

class _AutopayFormState extends State<_AutopayForm> with FormKit {
  late final List<Option> targets = [
    for (final c in (widget.d['available']['cards'] as List)) ('c:${c['card_id']}', '${c['name']}'),
    for (final s in (widget.d['available']['saved_bills'] as List)) ('s:${s['saved_biller_id']}', '${s['name']}${s['amount'] != null ? ' · usually ${fmtINR(s['amount'])}' : ''}'),
  ];
  late String target = widget.rule == null && targets.isNotEmpty ? targets.first.$1 : '';
  late String rule = '${widget.rule?['amount_rule'] ?? (target.startsWith('c:') ? 'TOTAL' : 'FIXED')}';
  late String fixed = '${widget.rule?['fixed_amount'] ?? ''}';
  late String max = '${widget.rule?['max_amount'] ?? '50000'}';
  late String days = '${widget.rule?['days_before'] ?? 2}';
  bool get isCard => widget.rule != null ? widget.rule!['target_type'] == 'CARD' : target.startsWith('c:');

  Future<void> save() async {
    final body = <String, dynamic>{
      'amount_rule': rule, 'max_amount': _clean(max), 'days_before': int.tryParse(days) ?? 2,
      if (rule == 'FIXED') 'fixed_amount': _clean(fixed),
      if (widget.rule == null) ...(target.startsWith('c:') ? {'card_id': target.substring(2)} : {'saved_biller_id': target.substring(2)}),
    };
    final r = await run(() => widget.rule != null ? auth.api('/autopay/${widget.rule!['id']}', method: 'PATCH', body: body) : auth.post('/autopay', body));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) => form([
        if (widget.rule == null)
          KSelect(label: 'Pay automatically', value: target, options: targets, error: errors['target'], onChanged: (v) => setState(() {
                target = v;
                rule = v.startsWith('c:') ? 'TOTAL' : 'FIXED';
              })),
        KSelect(
          label: 'How much',
          value: rule,
          error: errors['amount_rule'],
          options: [if (isCard) ...[('TOTAL', 'Full amount due'), ('MINIMUM', 'Minimum due')] else ('TOTAL', 'The usual amount'), ('FIXED', 'A fixed amount')],
          onChanged: (v) => setState(() => rule = v),
        ),
        if (rule == 'FIXED') MoneyField(label: 'Fixed amount', value: fixed, error: errors['fixed_amount'], onChanged: (v) => setState(() => fixed = v)),
        MoneyField(label: 'Never pay more than', hint: "If a bill is more than this, autopay won't pay it and tells you.", value: max, error: errors['max_amount'], onChanged: (v) => setState(() => max = v)),
        KSelect(label: 'When', value: days, error: errors['days_before'], options: [for (var n = 0; n <= 5; n++) ('$n', _when(n))], onChanged: (v) => setState(() => days = v)),
        KButton(widget.rule == null ? 'Turn on autopay' : 'Save', full: true, loading: working == 'save', onTap: working.isEmpty ? save : null),
      ]);
}
