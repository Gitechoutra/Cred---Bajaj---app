/// Loans & EMIs the customer tracks: what is owed, what is due, schedules and payments. Kredo doesn't move this money; the lender
/// is paid directly and the customer records it here.
library;

import 'dart:math';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/loans.dart';
import '../ui/kit.dart';
import '../ui/shared.dart';
import 'bills.dart' show DarkPanel;
import 'cards.dart' show FormKit, Meter, SheetForm, twoUp;

const _rowStatus = {'PAID': ('Paid', 'success'), 'OVERDUE': ('Overdue', 'danger'), 'DUE': ('Next', 'warning'), 'UPCOMING': ('Upcoming', 'neutral')};
const _loanStatus = {'ACTIVE': ('Active', 'success'), 'OVERDUE': ('Overdue', 'danger'), 'CLOSED': ('Closed', 'neutral')};
// EMI products that are really loans are tracked as loans.
const _emiIsLoan = {'personal', 'home', 'car', 'two_wheeler', 'education'};
String _today() => isoDay(DateTime.now());
String _inr0(dynamic v) => fmtINR(v, decimals: 0);

/// Each loan type's fields, limits and typical rates, loaded once.
Json? _products;
Future<Json?> loadProducts() async {
  if (_products != null) return _products;
  final r = await auth.api('/tracked-loans/products');
  return r.ok ? _products = (r.data['products'] as Map).cast<String, dynamic>() : null;
}

class LoansScreen extends StatefulWidget {
  const LoansScreen({super.key});
  @override
  State<LoansScreen> createState() => _LoansScreenState();
}

class _LoansScreenState extends State<LoansScreen> with Loads {
  List<Json>? loans;
  String error = '';

  @override
  Future<void> load() async {
    final r = await auth.api('/tracked-loans');
    String late(Json l) => l['status'] == 'CLOSED' ? '9999' : '${l['next_due_date'] ?? '9998'}';
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) loans = jsonList(r.data['loans'])..sort((a, b) => late(a).compareTo(late(b)));
    });
  }

  Future<void> add(String kind) async {
    final busy = ValueNotifier(false);
    final saved = await showSheet<(Json, String)>(context, title: kind == 'emi' ? 'Add an EMI' : 'Add a loan', subtitle: "Calculate the EMI, then track the loan's dues and repayments.", busy: busy, builder: (_) => TrackLoanForm(kind, busy));
    if (saved == null || !mounted) return;
    toast('success', saved.$2);
    app.reload();
    context.push('/dashboard/tracked/${saved.$1['id']}');
  }

  @override
  Widget build(BuildContext context) {
    final list = loans, c = context.c;
    final buttons = Wrap(spacing: 8, runSpacing: 8, children: [
      KButton('Add loan', icon: LucideIcons.plus, small: true, onTap: () => add('loan')),
      KButton('Add EMI', kind: 'secondary', icon: LucideIcons.plus, small: true, onTap: () => add('emi')),
    ]);
    return KPage(
      back: ('/dashboard', 'Home'),
      title: 'Loans & EMIs',
      text: 'Add your loans and purchases on EMI to see their dues, schedule and interest. You keep paying your lender as usual.',
      action: list != null && list.isNotEmpty ? buttons : null,
      onRefresh: load,
      children: [
        if (error.isNotEmpty) LoadError(error, load)
        else if (list == null) ...const [Bone(100), Bone(190)]
        else if (list.isEmpty) Empty(icon: LucideIcons.landmark, title: 'No loans or EMIs yet', text: 'Add one with its amount, interest rate and tenure. Kredo works out the EMI, schedule and dues.', action: buttons)
        else ...[
          Builder(builder: (_) {
            final t = loanTotals(list);
            Widget fig(String k, String v, [Color? color]) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Muted(k, size: 12), FittedBox(fit: BoxFit.scaleDown, child: T(v, size: 20, w: 800, color: color))]);
            return KCard(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                twoUp(fig('Outstanding', _inr0(t.outstanding)), fig('EMIs per month', _inr0(t.monthly))),
                const Gap(14),
                twoUp(fig('Active', '${t.count}'), fig('Overdue', t.overdueCount > 0 ? _inr0(t.overdue) : 'None', t.overdueCount > 0 ? c.dangerFg : c.successFg)),
              ]),
            );
          }),
          KCard(pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 4), child: Lined([for (final l in list) _row(l)])),
          const _FinePrint("Worked out by Kredo from the terms you entered. Your lender's statement is the final word."),
        ],
      ],
    );
  }

  Widget _row(Json l) {
    final closed = l['status'] == 'CLOSED', st = emiStatus(l);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: LineItem(
        leading: const IconTile(LucideIcons.landmark, size: 44),
        title: '${loanName(l)} ${loanMasked(l)}'.trim(),
        sub: '${l['lender_name']} · ${l['instalments_paid']} of ${l['instalments_total']} EMIs paid',
        below: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (!closed) Muted('EMI ${fmtINR(loanEmi(l))} · due ${fmtDate(l['next_due_date'])} · ${_inr0(l['outstanding_principal'])} left', size: 12),
          const Gap(6),
          Wrap(spacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Pill(closed ? 'Closed' : st.$1, tone: closed ? 'neutral' : st.$2),
            if (!closed) KButton('Mark paid', kind: 'secondary', small: true, onTap: () => markPaid(context, l)),
          ]),
        ]),
        arrow: true,
        onTap: () => context.push('/dashboard/tracked/${l['id']}'),
      ),
    );
  }
}

/// Records the next EMI as paid, after a confirmation.
Future<void> markPaid(BuildContext context, Json l) async {
  var said = '';
  final ok = await confirm(context,
      title: 'Mark EMI as paid?',
      label: 'Mark paid',
      message: "${loanName(l)} · EMI of ${fmtINR(loanEmi(l))} due ${fmtDate(l['next_due_date'])} will be recorded as paid today. Pay your lender directly — you can undo this on the loan's page.",
      onConfirm: () async {
        final r = await auth.post('/tracked-loans/${l['id']}/payments', {'kind': 'EMI'});
        said = r.message;
        return r.ok ? null : r.message;
      });
  if (!ok) return;
  toast('success', said);
  app.reload();
}

class _FinePrint extends StatelessWidget {
  final String text;
  final IconData icon;
  const _FinePrint(this.text, [this.icon = LucideIcons.calculator]);
  @override
  Widget build(BuildContext context) => Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Padding(padding: const EdgeInsets.only(top: 2), child: Icon(icon, size: 14, color: context.c.subtle)), const Gap(6), Expanded(child: Muted(text, size: 12))]);
}

/// Principal vs interest in the total payable.
class SplitBar extends StatelessWidget {
  final num principal, interest;
  final Color? text;
  const SplitBar(this.principal, this.interest, {super.key, this.text});
  @override
  Widget build(BuildContext context) {
    final total = principal + interest, pct = total > 0 ? principal / total * 100 : 100.0;
    Widget key(Color dot, String s) => Row(mainAxisSize: MainAxisSize.min, children: [Container(width: 8, height: 8, decoration: BoxDecoration(color: dot, shape: BoxShape.circle)), const Gap(6), T(s, size: 12, color: text ?? context.c.muted)]);
    return Column(children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(99),
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: 0, end: pct / 100),
          duration: Duration(milliseconds: context.calm ? 0 : 600),
          curve: Curves.easeOutCubic,
          builder: (_, v, _) => ExcludeSemantics(child: LinearProgressIndicator(value: v, minHeight: 10, color: const Color(0xFF00D9A3), backgroundColor: KColors.gold300)),
        ),
      ),
      const Gap(6),
      Wrap(alignment: WrapAlignment.spaceBetween, spacing: 16, children: [key(const Color(0xFF00D9A3), 'Principal ${pct.round()}%'), key(KColors.gold300, 'Interest ${(100 - pct).round()}%')]),
    ]);
  }
}

/// Days until the EMI, as a ring that fills up over the last 30 days.
class DueRing extends StatelessWidget {
  final int? days;
  final String tone;
  final double size;
  const DueRing(this.days, this.tone, {super.key, this.size = 72});
  @override
  Widget build(BuildContext context) {
    final c = context.c, d = days;
    if (d == null) return Icon(LucideIcons.calendarClock, color: c.subtle, size: size / 2);
    final fill = d < 0 ? 1.0 : ((30 - min(d, 30)) / 30).clamp(0.04, 1.0);
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        padding: const EdgeInsets.all(5),
        decoration: BoxDecoration(color: c.surface, shape: BoxShape.circle),
        child: Stack(fit: StackFit.expand, alignment: Alignment.center, children: [
          TweenAnimationBuilder<double>(
            tween: Tween(begin: 0, end: fill),
            duration: Duration(milliseconds: context.calm ? 0 : 1000),
            curve: Curves.easeOutCubic,
            builder: (_, v, _) => CircularProgressIndicator(value: v, strokeWidth: 5, strokeCap: StrokeCap.round, backgroundColor: c.surface2, color: tone == 'danger' ? KColors.danger : tone == 'warning' ? KColors.warning : c.primary),
          ),
          Center(child: Column(mainAxisSize: MainAxisSize.min, children: [T('${d.abs()}', size: 19, w: 800, h: 1), T(d < 0 ? 'late' : d == 1 ? 'day' : 'days', size: 11, w: 600, color: c.muted)])),
        ]),
      ),
    );
  }
}

// ── The fields shared by "add" and "edit" ──
class _NumField extends StatelessWidget {
  final String label, value;
  final String? hint, error, placeholder;
  final ValueChanged<String> onChanged;
  final bool optional, whole, percent;
  const _NumField(this.label, this.value, this.onChanged, {this.hint, this.error, this.placeholder, this.optional = false, this.whole = false, this.percent = false});
  @override
  Widget build(BuildContext context) => KField(
      label: label, hint: hint, error: error, placeholder: placeholder, optional: optional, value: value, onChanged: onChanged, maxLength: 14,
      keyboard: TextInputType.numberWithOptions(decimal: !whole), allow: RegExp(whole ? r'\d' : r'[\d.,]'),
      suffix: percent ? Center(widthFactor: 1, child: Padding(padding: const EdgeInsets.only(right: 14), child: T('% / yr', size: 13, color: context.c.muted))) : null);
}

/// One of a loan type's own fields: money, a number or a choice.
class _ProductField extends StatelessWidget {
  final Json f;
  final String value;
  final String? error;
  final ValueChanged<String> onChanged;
  const _ProductField(this.f, this.value, this.error, this.onChanged);
  @override
  Widget build(BuildContext context) {
    final label = '${f['label']}', hint = f['hint'] as String?, optional = f['required'] != true;
    if (f['type'] == 'select') return KSelect(label: label, hint: hint, error: error, optional: optional, value: value, options: [for (final o in f['options'] as List) ('${o[0]}', '${o[1]}')], onChanged: onChanged);
    if (f['type'] == 'money') return MoneyField(label: label, hint: hint, error: error, optional: optional, placeholder: f['placeholder'] as String?, value: value, onChanged: onChanged);
    return _NumField(label, value, onChanged, hint: hint, error: error, optional: optional, placeholder: f['placeholder'] as String?, whole: f['type'] == 'number');
  }
}

class _Checks extends StatelessWidget {
  final List<(bool, String)> checks;
  const _Checks(this.checks);
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return Semantics(
      liveRegion: true,
      child: Column(children: [
        for (final x in checks)
          Container(
            margin: const EdgeInsets.only(bottom: 6),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
            decoration: BoxDecoration(color: x.$1 ? c.successSoft : c.warningSoft, borderRadius: BorderRadius.circular(12)),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(x.$1 ? LucideIcons.circleCheck : LucideIcons.triangleAlert, size: 16, color: x.$1 ? c.successFg : c.warningFg), const Gap(8), Expanded(child: T(x.$2, h: 1.4))]),
          ),
      ]),
    );
  }
}

/// Eligibility, rates and fees for the chosen type.
class _ProductInfo extends StatelessWidget {
  final Json rule;
  const _ProductInfo(this.rule);
  @override
  Widget build(BuildContext context) {
    final who = rule['eligibility'] as List? ?? const [], notes = rule['notes'] as List? ?? const [];
    if (who.isEmpty && notes.isEmpty) return const SizedBox.shrink();
    Widget list(String title, List xs) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [const Gap(10), T(title, w: 600), for (final x in xs) Padding(padding: const EdgeInsets.only(top: 4), child: Muted('• $x'))]);
    return Container(
      decoration: BoxDecoration(color: context.c.surface2, border: Border.all(color: context.c.line), borderRadius: BorderRadius.circular(16)),
      clipBehavior: Clip.antiAlias,
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: Material(
          color: Colors.transparent,
          child: ExpansionTile(
            tilePadding: const EdgeInsets.symmetric(horizontal: 14),
            childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
            expandedCrossAxisAlignment: CrossAxisAlignment.start,
            iconColor: context.c.muted,
            collapsedIconColor: context.c.muted,
            leading: Icon(LucideIcons.shieldCheck, size: 17, color: context.c.accent),
            title: T('${rule['name']}: eligibility, rates & fees', w: 600),
            children: [
              KRow('Typical rate', '${rule['rate'][0]}% – ${rule['rate'][1]}% a year'),
              KRow('Tenure', tenureRange(rule['tenure'] as List)),
              KRow('Amount', '${inr(rule['amount'][0])} – ${inr(rule['amount'][1])}'),
              if (rule['fee'] != null) KRow('Fees', '${rule['fee']}'),
              if (who.isNotEmpty) list('Who can get one', who),
              if (notes.isNotEmpty) list('Good to know', notes),
              const Gap(10),
              const Muted("Typical market figures — your lender's offer and agreement decide the actual terms.", size: 12),
            ],
          ),
        ),
      ),
    );
  }
}

bool _isPrice(Json f) => f['key'] == 'price' || f['key'] == 'down_payment';

/// Step 1 is an EMI calculator built from the chosen type's rules; step 2 adds the loan's details and saves it. The server checks
/// the same rules again and keeps the schedule.
class TrackLoanForm extends SheetForm {
  final String kind; // loan | emi
  const TrackLoanForm(this.kind, super.busy, {super.key});
  @override
  State<TrackLoanForm> createState() => _TrackLoanFormState();
}

class _TrackLoanFormState extends State<TrackLoanForm> with FormKit {
  bool get emi => widget.kind == 'emi';
  late final types = emi ? emiTypes : loanTypes;
  late String key = types.first.$1;
  late final f = {'principal': '', 'annual_rate': emi ? '0' : '', 'tenure': '', 'lender_name': '', 'emi_amount': '', 'account_last4': '', 'nickname': ''};
  Json details = {};
  Json? products;
  String unit = 'months', first = isoDay(DateTime(DateTime.now().year, DateTime.now().month + 1, 5));
  String? paid; // null: follow the EMIs already due
  bool unitTouched = false, second = false;

  String get category => emi && !_emiIsLoan.contains(key) ? 'EMI' : 'LOAN';
  Json? get rule => ruleFor(products, category, key);
  bool get down => rule?['funding'] == 'down';

  @override
  void initState() {
    super.initState();
    loadProducts().then((p) => mounted
        ? setState(() {
            products = p;
            unit = '${rule?['tenure_unit'] ?? unit}';
          })
        : null);
  }

  void set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });
  void detail(String k, String v) => setState(() {
        details = {...details, k: v};
        errors.remove(k);
        errors.remove('principal');
      });

  int get months => ((toNum(f['tenure']) ?? 0) * (unit == 'years' ? 12 : 1)).round();
  num get entered => toNum(f['principal']) ?? 0;
  ProductCheck get ev => evaluateProduct(rule, details, down ? null : f['principal'], f['annual_rate'], months);

  bool check(ProductCheck ev, num principal) {
    final e = {...ev.errors};
    if (!down && !(entered >= 500 && entered <= 1e8)) e['principal'] = 'Enter the loan amount (₹500 to ₹10 crore).';
    final r = toNum(f['annual_rate']);
    if (r == null || r < 0 || r > 60) e['annual_rate'] = 'Enter the interest rate per year (0% to 60%).';
    if (months < 1 || months > 360) e['tenure'] = 'Enter the tenure (1 to 360 months).';
    if (e.isEmpty) {
      final lim = limitErrors(rule, principal, months);
      if (lim['principal'] != null && down) {
        e['price'] = '${lim['principal']} This works out to ${inr(principal)}.';
      } else {
        e.addAll(lim);
      }
    }
    setState(() => errors = e);
    return e.isEmpty;
  }

  Future<void> save(ProductCheck ev, num principal, Breakdown? b, int due) async {
    if (!check(ev, principal)) return;
    final total = b?.instalments ?? months, n = paid == null ? due : (toNum(paid) ?? 0).toInt();
    final e = {
      if (f['lender_name']!.trim().isEmpty) 'lender_name': 'Enter the lender name.',
      if (f['account_last4']!.isNotEmpty && f['account_last4']!.length != 4) 'account_last4': 'Enter exactly 4 characters.',
      if (paid == '') 'emis_paid': 'Enter how many EMIs you have already paid (0 if none).' else if (n > total) 'emis_paid': 'This ${emi ? 'EMI' : 'loan'} has only ${plural(total, 'EMI')}.',
    };
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    String plain(String k) => f[k]!.replaceAll(',', '').trim();
    final amount = down ? principal : entered;
    final r = await run(() => auth.post('/tracked-loans', {
          'category': category, 'product_key': key, 'lender_name': f['lender_name']!.trim(),
          'principal': amount == amount.truncate() ? '${amount.truncate()}' : '$amount', // e.g. 500000, not 500000.0
          'annual_rate': plain('annual_rate'), 'tenure_months': months, 'first_emi_date': first, 'emis_paid': n,
          if (plain('emi_amount').isNotEmpty) 'emi_amount': plain('emi_amount'),
          if (plain('account_last4').isNotEmpty) 'account_last4': plain('account_last4'),
          if (plain('nickname').isNotEmpty) 'nickname': f['nickname']!.trim(),
          if (rule != null) 'details': detailsPayload(rule, details),
        }));
    if (!mounted) return;
    if (r.ok) return Navigator.pop(context, ((r.data['loan'] as Map).cast<String, dynamic>(), r.message));
    if (r.errors.isNotEmpty) {
      setState(() {
        if (r.errors['tenure_months'] != null) errors = {...errors, 'tenure': r.errors['tenure_months']!};
        // Something from the first step: go back to where it can be fixed.
        if (['principal', 'annual_rate', 'tenure_months', for (final x in jsonList(rule?['fields'])) '${x['key']}'].any(r.errors.containsKey)) second = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final rl = rule, e = ev, fields = jsonList(rl?['fields']), dr = rl?['default_tenure'];
    final principal = e.principal ?? (down ? 0 : entered), b = emiBreakdown(principal, f['annual_rate'], months, f['emi_amount']!.replaceAll(',', ''));
    final due = emisFallenDue(first, b?.instalments ?? months);
    final rateHint = emi && rl != null && rl['rate'][0] == 0 ? '0% for no-cost EMI' : rl != null && rl['funding'] != 'plain' ? 'Typical ${rl['rate'][0]}–${rl['rate'][1]}% · reducing balance' : 'Reducing balance, per year';
    Widget product(Json x) => _ProductField(x, '${details[x['key']] ?? ''}', errors['${x['key']}'], (v) => detail('${x['key']}', v));
    Widget fact(String k, num v) => Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(k, size: 12, color: Colors.white60), FittedBox(fit: BoxFit.scaleDown, child: T(_inr0(v), w: 700, color: Colors.white))]));
    return form([
      KSelect(
        label: emi ? 'What did you buy on EMI?' : 'Loan type',
        value: key,
        options: [for (final t in types) (t.$1, '${t.$3}  ${t.$2}'), ('other', emi ? '🗓️  Something else' : '🏦  Other loan')],
        onChanged: (v) => setState(() {
          key = v;
          details = {};
          errors = {};
          if (!unitTouched) unit = '${rule?['tenure_unit'] ?? 'months'}';
        }),
      ),
      if (!second && rl != null) _ProductInfo(rl),
      if (down) for (final x in fields.where(_isPrice)) product(x)
      else MoneyField(label: '${rl?['amount_label'] ?? (emi ? 'Amount financed' : 'Loan amount')}', placeholder: '${rl?['amount_placeholder'] ?? (emi ? '60,000' : '5,00,000')}', value: f['principal']!, error: errors['principal'], onChanged: (v) => set('principal', v)),
      _NumField('Interest rate', f['annual_rate']!, (v) => set('annual_rate', v), percent: true, error: errors['annual_rate'], hint: rateHint, placeholder: '${rl?['default_rate'] ?? '10.5'}'),
      Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Expanded(child: _NumField('Tenure', f['tenure']!, (v) => set('tenure', v), placeholder: dr == null ? (unit == 'years' ? '5' : '60') : unit == 'years' ? '${(dr / 12).round()}' : '$dr')),
        const Gap(10),
        SizedBox(width: 190, child: Segmented(full: true, value: unit, tabs: const [('months', 'Months'), ('years', 'Years')], onChanged: (v) => setState(() {
          unitTouched = true;
          unit = v;
          errors.remove('tenure');
        }))),
      ]),
      if (errors['tenure'] != null) T(errors['tenure']!, size: 12, color: context.c.dangerFg) else if (rl != null) Muted(tenureRange(rl['tenure'] as List), size: 12),
      for (final x in fields.where((x) => !(down && _isPrice(x)))) product(x),
      DarkPanel(children: [
        Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [const T('MONTHLY EMI', size: 12, w: 600, ls: 1.6, color: Color(0xCCB3FFEA)), T(b == null ? '—' : _inr0(b.emi), size: 30, w: 800, color: Colors.white)])),
          if (b != null) T(plural(b.instalments, 'EMI'), color: Colors.white70),
        ]),
        if (b != null) ...[
          const Gap(14),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (e.derived) ...[fact(down ? 'Amount financed' : 'Amount to repay', principal), const Gap(8)],
            fact('Total interest', b.totalInterest),
            const Gap(8),
            fact('Total payable', b.totalPayable),
          ]),
          const Gap(14),
          SplitBar(principal, b.totalInterest, text: Colors.white70),
        ],
      ]),
      if (e.checks.isNotEmpty) _Checks(e.checks),
      if (!second)
        ButtonPair(KButton('Close', kind: 'secondary', full: true, onTap: () => Navigator.pop(context)), KButton('Track this ${emi ? 'EMI' : 'loan'}', full: true, onTap: () {
          if (check(e, principal)) setState(() => second = true);
        }))
      else ...[
        Heading(emi ? 'EMI details' : 'Loan details', size: 16),
        KField(label: emi ? 'Financed by (bank / NBFC / card)' : 'Lender (bank / NBFC)', maxLength: 80, placeholder: emi ? 'e.g. HDFC Bank Credit Card' : 'e.g. HDFC Bank', value: f['lender_name']!, error: errors['lender_name'], onChanged: (v) => set('lender_name', v)),
        KDate(label: 'First EMI date', hint: 'From your loan agreement', first: DateTime(1990), value: first, error: errors['first_emi_date'], onChanged: (v) => setState(() {
          first = v;
          errors.remove('first_emi_date');
        })),
        _NumField('EMIs already paid', paid ?? '$due', (v) => setState(() {
          paid = v.length > 3 ? v.substring(0, 3) : v;
          errors.remove('emis_paid');
        }), whole: true, error: errors['emis_paid'], placeholder: '0', hint: '${due > 0 ? '${plural(due, 'EMI')} fallen due so far' : 'None due yet'} · include any paid in advance'),
        MoneyField(label: 'EMI on your statement', optional: true, hint: 'Only if it differs from the calculated EMI', placeholder: '${calcEmi(principal, f['annual_rate'], months) ?? ''}', value: f['emi_amount']!, error: errors['emi_amount'], onChanged: (v) => set('emi_amount', v)),
        KField(label: 'Account last 4', optional: true, placeholder: '4821', upper: true, maxLength: 4, allow: RegExp('[A-Za-z0-9]'), value: f['account_last4']!, error: errors['account_last4'], onChanged: (v) => set('account_last4', v)),
        KField(label: 'Nickname', optional: true, maxLength: 60, placeholder: emi ? 'e.g. iPhone 16' : 'e.g. Home renovation', value: f['nickname']!, error: errors['nickname'], onChanged: (v) => set('nickname', v)),
        const _FinePrint('Kredo calculates the schedule, dues and interest from these terms. You keep paying your lender as usual and mark each EMI paid here.', LucideIcons.info),
        ButtonPair(KButton('Back', kind: 'secondary', icon: LucideIcons.arrowLeft, full: true, onTap: working.isEmpty ? () => setState(() => second = false) : null), KButton('Start tracking', full: true, loading: working.isNotEmpty, onTap: () => save(e, principal, b, due))),
      ],
    ]);
  }
}

// ── One loan ──
class TrackedLoanScreen extends StatefulWidget {
  final String id;
  const TrackedLoanScreen({super.key, required this.id});
  @override
  State<TrackedLoanScreen> createState() => _TrackedLoanScreenState();
}

class _TrackedLoanScreenState extends State<TrackedLoanScreen> with Loads {
  Json? loan;
  String error = '';
  bool all = false, undoing = false;
  String get path => '/tracked-loans/${widget.id}';

  @override
  Future<void> load() async {
    final r = await auth.api(path);
    if (!mounted) return;
    if (r.code == 'NOT_FOUND') return context.go('/dashboard/loans');
    setState(() {
      error = r.ok ? '' : r.message;
      if (r.ok) loan = (r.data['loan'] as Map).cast<String, dynamic>();
    });
  }

  void done(String message) {
    toast('success', message);
    app.reload();
  }

  Future<void> open(String title, String? sub, Widget Function(ValueNotifier<bool>) body) async {
    final busy = ValueNotifier(false);
    final said = await showSheet<String>(context, title: title, subtitle: sub, busy: busy, builder: (_) => body(busy));
    if (said != null) done(said);
  }

  void pay(String kind) => open(kind == 'EMI' ? 'Mark EMI paid' : 'Record a part-prepayment',
      kind == 'EMI' ? "Record EMIs you've paid to your lender." : 'Extra principal paid to your lender. Your EMI stays the same and the loan ends sooner.', (b) => _PaymentForm(loan!, kind, b));

  Future<void> undo(Json p) async {
    setState(() => undoing = true);
    final r = await auth.api('$path/payments/${p['id']}', method: 'DELETE');
    put(() => undoing = false);
    r.ok ? done(r.message) : toast('error', r.message);
  }

  Future<void> remove() async {
    var said = '';
    final ok = await confirm(context, title: 'Remove this loan?', danger: true, label: 'Remove', message: 'The loan, its schedule and every payment recorded on it will be deleted from Kredo. This does not affect the loan with your lender.', onConfirm: () async {
      final r = await auth.api(path, method: 'DELETE');
      said = r.message;
      return r.ok ? null : r.message;
    });
    if (!ok || !mounted) return;
    toast('success', said);
    context.go('/dashboard/loans');
    app.reload();
  }

  @override
  Widget build(BuildContext context) {
    const back = ('/dashboard/loans', 'Loans & EMIs');
    final l = loan;
    if (l == null) return KPage(back: back, title: 'Loan', onRefresh: load, children: [error.isNotEmpty ? LoadError(error, load) : const Bone(290, radius: 26)]);
    final closed = l['status'] == 'CLOSED', days = daysUntil(l['next_due_date']), st = emiStatus(l), late = (toNum(l['overdue_count']) ?? 0).toInt();
    final pct = ((toNum(l['principal_paid']) ?? 0) / (toNum(l['principal']) ?? 1) * 100).clamp(0, 100).toDouble();
    final payments = jsonList(l['payments']), latest = payments.where((p) => p['kind'] == 'EMI').firstOrNull?['id'], saved = toNum(l['interest_saved']) ?? 0;
    return KPage(
      back: back,
      title: loanName(l),
      text: '${l['lender_name']}${loanMasked(l).isEmpty ? '' : ' · ${loanMasked(l)}'} · ${l['product_name']} · Tracked by you',
      action: KButton('Edit', kind: 'secondary', small: true, icon: LucideIcons.pencil, onTap: () => open('Edit loan', null, (b) => _EditForm(l, b))),
      onRefresh: load,
      children: [
        if (late > 0)
          Note(tone: 'error', title: '${plural(late, 'EMI')} overdue · ${fmtINR(l['overdue_amount'])}', text: 'Pay your lender to avoid late fees and a hit to your credit score, then mark the EMIs paid here.', action: KButton('Mark paid', small: true, onTap: () => pay('EMI'))),
        DarkPanel(pad: 22, children: closed
            ? [
                Row(children: [
                  const Icon(LucideIcons.circleCheck, size: 46, color: Color(0xFF7DFFDD)),
                  const Gap(14),
                  Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [const T('Loan closed', size: 22, w: 800, color: Colors.white), T('Closed on ${fmtDate(l['closed_on'])} · ${fmtINR(l['principal_paid'])} principal and ${fmtINR(l['interest_paid'])} interest repaid', color: Colors.white70, h: 1.4)])),
                ]),
              ]
            : [
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      T('NEXT EMI · #${(toNum(l['instalments_paid']) ?? 0) + 1} OF ${l['instalments_total']}', size: 12, w: 600, ls: 1.2, color: const Color(0xCCB3FFEA)),
                      const Gap(4),
                      FittedBox(fit: BoxFit.scaleDown, child: CountUp(toNum(l['next_due_amount']) ?? 0, format: fmtINR, style: kText(size: 34, w: 800, color: Colors.white, spacing: -1))),
                      const Gap(4),
                      T('Due ${fmtDate(l['next_due_date'])}${days == null ? '' : ' · ${dueLabel(days)}'}', color: Colors.white70),
                    ]),
                  ),
                  const Gap(10),
                  DueRing(days, st.$2),
                ]),
                const Gap(20),
                Wrap(spacing: 10, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  KButton('Mark EMI paid', icon: LucideIcons.calendarCheck, onTap: () => pay('EMI')),
                  KButton('Prepay', kind: 'secondary', icon: LucideIcons.piggyBank, onTap: () => pay('PREPAYMENT')),
                  Pill(st.$1, tone: st.$2),
                ]),
              ]),
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [const Expanded(child: Heading('Repayment')), Muted('${l['instalments_paid']} of ${l['instalments_total']} EMIs paid', size: 13)]),
            const Gap(10),
            Meter(pct / 100, height: 10, label: 'Principal repaid'),
            const Gap(6),
            Mixed([B('${pct.round()}%'), ' of the principal repaid'], size: 12),
            const Gap(18),
            SplitBar(toNum(l['principal']) ?? 0, toNum(l['total_interest']) ?? 0),
            if (saved > 0) ...[const Gap(14), Note(tone: 'success', icon: LucideIcons.piggyBank, child: Mixed(['Your prepayments save ', B(fmtINR(saved)), ' in interest and end the loan ${plural(toNum(l['months_saved']) ?? 0, 'month')} sooner.']))],
          ]),
        ),
        KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [const Heading('EMI schedule'), const Gap(8), ..._schedule(jsonList(l['schedule']))])),
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Heading('Payments recorded'),
            const Gap(6),
            if (payments.isEmpty) const Muted('No payments recorded yet.')
            else
              Lined([
                for (final p in payments)
                  LineItem(
                    leading: IconTile(p['kind'] == 'EMI' ? LucideIcons.wallet : LucideIcons.piggyBank, size: 36),
                    title: '${fmtINR(p['amount'])} · ${p['kind'] == 'EMI' ? 'EMI' : 'Prepayment'}',
                    sub: '${fmtDate(p['paid_on'])}${'${p['note'] ?? ''}'.isEmpty ? '' : ' · ${p['note']}'}',
                    trailing: p['kind'] == 'PREPAYMENT' || p['id'] == latest ? KButton('Undo', kind: 'ghost', small: true, icon: LucideIcons.undo2, onTap: undoing ? null : () => undo(p)) : null,
                  ),
              ]),
          ]),
        ),
        KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _details(l, closed))),
      ],
    );
  }

  /// The schedule as cards of two lines, so nothing has to be scrolled sideways.
  List<Widget> _schedule(List<Json> rows) {
    final open = rows.indexWhere((r) => r['status'] != 'PAID'), start = all ? 0 : max(0, (open < 0 ? rows.length : open) - 2);
    final c = context.c;
    return [
      for (final r in rows.skip(start).take(all ? rows.length : 12))
        Container(
          padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 8),
          decoration: BoxDecoration(color: r['status'] == 'DUE' ? c.accentSoft : r['status'] == 'OVERDUE' ? c.dangerSoft : null, border: Border(top: BorderSide(color: c.line))),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              SizedBox(width: 34, child: Muted('${r['n']}', size: 13)),
              Expanded(
                child: Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, runSpacing: 4, children: [
                  T(fmtDate(r['due_date']), w: 600),
                  Wrap(spacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [T(fmtINR(r['payment']), w: 700), Pill((_rowStatus[r['status']] ?? ('', '')).$1, tone: _rowStatus[r['status']]?.$2 ?? 'neutral')]),
                ]),
              ),
            ]),
            const Gap(3),
            Padding(
              padding: const EdgeInsets.only(left: 34),
              child: Muted('Principal ${fmtINR(r['principal'])} · Interest ${fmtINR(r['interest'])} · Balance ${fmtINR(r['closing'])}${(toNum(r['prepayment']) ?? 0) > 0 ? ' · +${_inr0(r['prepayment'])} prepaid' : ''}', size: 12),
            ),
          ]),
        ),
      if (rows.length > 12) Align(alignment: Alignment.centerLeft, child: KButton(all ? 'Show fewer' : 'Show all ${rows.length} EMIs', kind: 'link', onTap: () => setState(() => all = !all))),
    ];
  }

  List<Widget> _details(Json l, bool closed) {
    final st = _loanStatus[l['status']] ?? _loanStatus['ACTIVE']!, view = l['details_view'] as List? ?? const [];
    Widget line() => Divider(height: 20, color: context.c.line);
    return [
      const Heading('Loan details'),
      const Gap(6),
      KRow('Status', Pill(st.$1, tone: st.$2)),
      KRow((l['details'] as Map?)?['disbursed'] != null ? 'Amount to repay' : 'Loan amount', fmtINR(l['principal'])),
      KRow('Interest rate', '${trimNum(l['annual_rate'])}% per year'),
      KRow('Tenure', '${l['tenure_months']} months'),
      KRow('EMI', '${fmtINR(l['emi_amount'])}${l['emi_is_custom'] == true ? ' (as on your statement)' : ''}', strong: true),
      KRow('First EMI', fmtDate(l['first_emi_date'])),
      KRow('Last EMI', fmtDate(l['ends_on'])),
      if (view.isNotEmpty) ...[line(), Eyebrow('${l['product_name']}'), for (final x in view) KRow('${x[0]}', '${x[1]}')],
      line(),
      KRow('Outstanding principal', fmtINR(l['outstanding_principal']), strong: true),
      KRow('Principal repaid', fmtINR(l['principal_paid'])),
      KRow('Interest paid', fmtINR(l['interest_paid'])),
      if ((toNum(l['prepaid_total']) ?? 0) > 0) KRow('Prepaid', fmtINR(l['prepaid_total'])),
      KRow('Total interest', fmtINR(l['total_interest'])),
      KRow('Total payable', fmtINR(l['total_payable'])),
      if (!closed) KRow('Foreclosure (approx.)', fmtINR(l['foreclosure_amount'])),
      const Gap(12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        if (!closed) KButton('Close loan', kind: 'secondary', small: true, icon: LucideIcons.circleCheck, onTap: () => open('Close this loan', "Use this once you've repaid the loan in full (foreclosure) to your lender.", (b) => _CloseForm(l, b))),
        KButton('Remove', kind: 'ghost', small: true, icon: LucideIcons.trash2, onTap: remove),
      ]),
      const Gap(12),
      const _FinePrint("Figures are calculated by Kredo from the terms you entered (reducing balance). Your lender's statement is the final word."),
    ];
  }
}

class _PaymentForm extends SheetForm {
  final Json loan;
  final String kind;
  const _PaymentForm(this.loan, this.kind, super.busy);
  @override
  State<_PaymentForm> createState() => _PaymentFormState();
}

class _PaymentFormState extends State<_PaymentForm> with FormKit {
  bool get emi => widget.kind == 'EMI';
  late final left = jsonList(widget.loan['schedule']).where((r) => r['status'] != 'PAID').toList(), late = (toNum(widget.loan['overdue_count']) ?? 0).toInt();
  late int count = max(1, min(late == 0 ? 1 : late, left.length));
  String amount = '', paidOn = _today(), note = '';

  Future<void> save() async {
    final a = toNum(amount) ?? 0;
    if (!emi && a <= 0) return setState(() => errors = {'amount': 'Enter the prepayment amount.'});
    final r = await run(() => auth.post('/tracked-loans/${widget.loan['id']}/payments', {'kind': widget.kind, 'paid_on': paidOn, if (note.trim().isNotEmpty) 'note': note.trim(), if (emi) 'count': count else 'amount': amount.replaceAll(',', '')}));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) {
    final owed = toNum(widget.loan['outstanding_principal']) ?? 0, a = toNum(amount) ?? 0;
    return form([
      if (emi)
        KSelect(
          label: 'How many EMIs?', value: '$count', error: errors['count'], hint: '${plural(left.length, 'EMI')} left${late > 0 ? ' · $late overdue' : ''}',
          options: [for (var n = 1; n <= min(left.length, 24); n++) ('$n', n == 1 ? '1 — EMI #${left[0]['n']}' : '$n — EMIs #${left[0]['n']}–#${left[n - 1]['n']}')],
          onChanged: (v) => setState(() => count = int.parse(v)),
        )
      else
        MoneyField(label: 'Amount', autofocus: true, hint: 'Outstanding principal ${fmtINR(owed)}', value: amount, error: errors['amount'], onChanged: (v) => setState(() {
          amount = v;
          errors = {};
        })),
      KDate(label: 'Paid on', first: DateTime(1990), last: DateTime.now(), value: paidOn, error: errors['paid_on'], onChanged: (v) => setState(() => paidOn = v)),
      KField(label: 'Note', optional: true, maxLength: 120, placeholder: 'e.g. Paid via NetBanking', value: note, error: errors['note'], onChanged: (v) => setState(() => note = v)),
      DetailBox([if (emi) KRow('Total', fmtINR(left.take(count).fold<num>(0, (s, r) => s + (toNum(r['payment']) ?? 0))), strong: true) else KRow('Principal after this', a > 0 && a <= owed ? fmtINR(owed - a) : '—', strong: true)]),
      ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton(emi ? 'Mark paid' : 'Record', full: true, loading: working.isNotEmpty, onTap: save)),
    ]);
  }
}

class _CloseForm extends SheetForm {
  final Json loan;
  const _CloseForm(this.loan, super.busy);
  @override
  State<_CloseForm> createState() => _CloseFormState();
}

class _CloseFormState extends State<_CloseForm> with FormKit {
  String paidOn = _today();
  @override
  Widget build(BuildContext context) {
    final l = widget.loan, late = toNum(l['overdue_count']) ?? 0;
    return form([
      DetailBox([
        KRow('Outstanding principal', fmtINR(l['outstanding_principal'])),
        if (late > 0) KRow(plural(late, 'overdue EMI'), fmtINR(l['overdue_amount'])),
        KRow('Approx. foreclosure amount', fmtINR(l['foreclosure_amount']), strong: true),
      ]),
      KDate(label: 'Closed on', first: DateTime(1990), last: DateTime.now(), value: paidOn, error: errors['paid_on'], onChanged: (v) => setState(() => paidOn = v)),
      const Muted('Your lender may add interest for the days since your last EMI and a foreclosure charge — check the final amount with them.', size: 12),
      ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton('Close loan', full: true, loading: working.isNotEmpty, onTap: () async {
        final r = await run(() => auth.post('/tracked-loans/${l['id']}/foreclose', {'paid_on': paidOn}));
        if (r.ok && context.mounted) Navigator.pop(context, r.message);
      })),
    ]);
  }
}

class _EditForm extends SheetForm {
  final Json loan;
  const _EditForm(this.loan, super.busy);
  @override
  State<_EditForm> createState() => _EditFormState();
}

class _EditFormState extends State<_EditForm> with FormKit {
  Json get l => widget.loan;
  late final stored = (l['details'] as Map? ?? const {}).cast<String, dynamic>();
  // Loans saved before per-type details existed keep their entered amount; their type's fields are optional here.
  late final legacy = stored.isEmpty;
  late final terms = (l['payments'] as List).isEmpty;
  late final f = {
    'lender_name': '${l['lender_name'] ?? ''}', 'nickname': '${l['nickname'] ?? ''}', 'account_last4': '${l['account_last4'] ?? ''}',
    // Education: the amount saved includes the moratorium interest; the amount disbursed is what is edited.
    'principal': '${stored['disbursed'] ?? l['principal']}', 'annual_rate': '${l['annual_rate']}', 'tenure_months': '${l['tenure_months']}',
    'first_emi_date': '${l['first_emi_date']}', 'emi_amount': l['emi_is_custom'] == true ? '${l['emi_amount']}' : '',
  };
  late Json details = {...stored};
  Json? rule;

  @override
  void initState() {
    super.initState();
    loadProducts().then((p) => mounted ? setState(() => rule = ruleFor(p, '${l['category']}', '${l['product_key']}')) : null);
  }

  List<Json> get fields => jsonList(rule?['fields']).where((x) => !(legacy && rule!['funding'] == 'down' && _isPrice(x))).toList();
  bool get down => rule?['funding'] == 'down' && !legacy;
  void set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });

  Future<void> save(ProductCheck ev) async {
    String plain(String k) => f[k]!.replaceAll(',', '').trim();
    final body = <String, dynamic>{'lender_name': f['lender_name'], 'nickname': f['nickname'], 'account_last4': f['account_last4']};
    if (terms) {
      body.addAll({'principal': down && ev.principal != null ? '${ev.principal}' : plain('principal'), 'annual_rate': plain('annual_rate'), 'tenure_months': plain('tenure_months'), 'first_emi_date': f['first_emi_date'], 'emi_amount': plain('emi_amount').isEmpty ? null : plain('emi_amount')});
      final d = detailsPayload(rule, details);
      if (rule != null && fields.isNotEmpty && (!legacy || d.isNotEmpty)) body['details'] = d;
    }
    final r = await run(() => auth.api('/tracked-loans/${l['id']}', method: 'PATCH', body: body));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) {
    final ev = evaluateProduct(rule, details, down ? null : f['principal'], f['annual_rate'], toNum(f['tenure_months']));
    Widget product(Json x) => _ProductField(x, '${details[x['key']] ?? ''}', errors['${x['key']}'], (v) => setState(() {
          details = {...details, '${x['key']}': v};
          errors.remove('${x['key']}');
        }));
    return form([
      KField(label: 'Lender', maxLength: 80, value: f['lender_name']!, error: errors['lender_name'], onChanged: (v) => set('lender_name', v)),
      KField(label: 'Nickname', optional: true, maxLength: 60, value: f['nickname']!, error: errors['nickname'], onChanged: (v) => set('nickname', v)),
      KField(label: 'Account last 4', optional: true, upper: true, maxLength: 4, allow: RegExp('[A-Za-z0-9]'), value: f['account_last4']!, error: errors['account_last4'], onChanged: (v) => set('account_last4', v)),
      if (!terms) const _FinePrint('The loan terms are locked once a payment is recorded. Undo the payments to change them.', LucideIcons.info)
      else ...[
        if (down) for (final x in fields.where(_isPrice)) product(x)
        else MoneyField(label: '${rule?['amount_label'] ?? 'Loan amount'}', value: f['principal']!, error: errors['principal'], onChanged: (v) => set('principal', v)),
        _NumField('Interest rate', f['annual_rate']!, (v) => set('annual_rate', v), percent: true, error: errors['annual_rate']),
        _NumField('Tenure (months)', f['tenure_months']!, (v) => set('tenure_months', v), whole: true, error: errors['tenure_months']),
        KDate(label: 'First EMI date', first: DateTime(1990), value: f['first_emi_date']!, error: errors['first_emi_date'], onChanged: (v) => set('first_emi_date', v)),
        for (final x in fields.where((x) => !(down && _isPrice(x)))) product(x),
        if (ev.checks.isNotEmpty) _Checks(ev.checks),
        MoneyField(label: 'EMI on your statement', optional: true, hint: 'Leave empty to use the calculated EMI', value: f['emi_amount']!, error: errors['emi_amount'], onChanged: (v) => set('emi_amount', v)),
      ],
      ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton('Save', full: true, loading: working.isNotEmpty, onTap: () => save(ev))),
    ]);
  }
}
