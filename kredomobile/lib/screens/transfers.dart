/// Credit card → the customer's OWN verified bank account, through an authorised provider. While no provider is set up the server
/// refuses and nothing is charged. The status shown always comes from the server, which confirms it with the provider.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';
import 'bills.dart' show savedName;
import 'cards.dart' show FormKit, SheetForm, twoUp;
import 'checkout.dart';

const _state = {
  'CREATED': ('Awaiting authorisation', 'neutral'),
  'PROCESSING': ('Processing', 'warning'),
  'SUCCESS': ('Transferred', 'success'),
  'FAILED': ('Failed', 'danger'),
  'CANCELLED': ('Cancelled', 'neutral'),
};
const _accounts = '/dashboard/bill-pay/bank-accounts';
String _bankName(dynamic b) => '${b['bank_name'] ?? b['ifsc']} ${b['masked_number']}';

Future<Json> _config() async {
  final r = await auth.api('/card-transfers/config');
  return r.ok ? r.data : {'available': false, 'reason': r.message.isEmpty ? 'Card transfers are unavailable right now.' : r.message};
}

/// Shown wherever transfers can be started while only practice mode is on.
Widget practiceNote(Json? c) => c?['practice'] == true ? Note(tone: 'warn', title: 'Test – no money sent', text: '${c!['practice_note'] ?? ''}') : const SizedBox.shrink();

class TransferRow extends StatelessWidget {
  final Json t;
  const TransferRow(this.t, {super.key});
  @override
  Widget build(BuildContext context) {
    final st = _state[t['status']] ?? _state['PROCESSING']!, bill = t['bill']?['name'];
    return LineItem(
      leading: const IconTile(LucideIcons.arrowRightLeft, size: 42),
      title: '${fmtINR(t['amount'])}${bill == null ? '' : ' · $bill'}',
      sub: 'Card ${t['card']['masked_number']} → Bank ${t['bank_account']['masked_number']}',
      below: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [if (t['test'] == true) const Pill('Test', tone: 'warning'), Pill(st.$1, tone: st.$2), T(fmtDateTime(t['created_at']), size: 12, color: context.c.subtle)]),
      arrow: true,
      onTap: () => context.push('/dashboard/bill-pay/transfers/${t['transfer_id']}'),
    );
  }
}

/// Opens the transfer sheet, then the provider's page when there is one, then the status screen.
Future<void> startTransfer(BuildContext context, {required Json config, Json? bill, Json? category}) async {
  final busy = ValueNotifier(false);
  final t = await showSheet<Json>(context,
      busy: busy,
      title: bill != null ? 'Pay / Transfer' : category != null ? 'Credit card → bank transfer' : 'Transfer to self',
      subtitle: bill != null ? '${savedName(bill)} · ${bill['category_name']}' : category != null ? '${category['emoji']} ${category['name']} · to your own bank account' : 'From your credit card to your own bank account',
      builder: (_) => _TransferForm(config, bill, category, busy));
  if (t == null) return;
  final url = Uri.tryParse('${t['checkout_url'] ?? ''}');
  if (url != null && url.scheme == 'https') await openPartnerPage(url);
  app.reload();
  if (context.mounted) context.push('/dashboard/bill-pay/transfers/${t['transfer_id']}');
}

class _TransferForm extends SheetForm {
  final Json config;
  final Json? bill, category;
  const _TransferForm(this.config, this.bill, this.category, super.busy);
  @override
  State<_TransferForm> createState() => _TransferFormState();
}

class _TransferFormState extends State<_TransferForm> with FormKit {
  List<Json>? cards, banks;
  String card = '', bank = '', _key = '';
  late String amount = widget.bill?['amount'] == null ? '' : trimNum(widget.bill!['amount']);
  bool adding = false;
  Json? review;

  @override
  void initState() {
    super.initState();
    if (widget.config['available'] != true) return;
    auth.api('/cards').then((r) => mounted
        ? setState(() {
            cards = jsonList(r.data['cards']).where((c) => c['status'] == 'LINKED').toList();
            card = '${(cards!.where((c) => c['is_primary'] == true).firstOrNull ?? cards!.firstOrNull)?['card_id'] ?? ''}';
          })
        : null);
    loadBanks();
  }

  Future<void> loadBanks() async {
    final r = await auth.api('/card-transfers/bank-accounts');
    if (!mounted) return;
    setState(() {
      banks = jsonList(r.data['bank_accounts']);
      if (bank.isEmpty && banks!.isNotEmpty) bank = '${banks!.first['id']}';
    });
  }

  Json get body => {
        'card_id': card, 'bank_account_id': bank, 'amount': amount.replaceAll(',', '').trim(),
        if (widget.bill != null) 'saved_biller_id': widget.bill!['id'] else if (widget.category != null) 'category': widget.category!['code'],
      };

  Future<void> check() async {
    setState(() => errors = {});
    final r = await run(() => auth.post('/card-transfers/review', body));
    if (r.ok && mounted) {
      setState(() {
        review = r.data;
        _key = newIdempotencyKey();
      });
    }
  }

  Future<void> send() async {
    ApiResult? made;
    setState(() => banner = '');
    final ok = await askMpin(context, subtitle: 'Transfer ${fmtINR(review!['amount'])} to your bank account', note: 'This approves the transfer.', onSubmit: (mpin) async {
      made = await auth.post('/card-transfers', {...body, 'mpin': mpin, 'idempotency_key': _key});
      return ['MPIN_INVALID', 'MPIN_REQUIRED'].contains(made!.code) ? made!.message : null;
    });
    if (!ok || made == null || !mounted) return;
    final r = made!;
    if (r.ok) return Navigator.pop(context, (r.data['transfer'] as Map).cast<String, dynamic>());
    if (r.code == 'TRANSFER_IN_PROGRESS' && r.data['transfer_id'] != null) return Navigator.pop(context, {'transfer_id': r.data['transfer_id']});
    setState(() => banner = r.message);
  }

  @override
  Widget build(BuildContext context) {
    if (widget.config['available'] != true) {
      return form([
        Note(tone: 'warn', title: 'Not available', text: '${widget.config['reason'] ?? ''}'),
        const Muted('This option becomes available once an authorised provider for credit card to bank transfers is set up.'),
        KButton('Close', kind: 'secondary', full: true, onTap: () => Navigator.pop(context)),
      ]);
    }
    final busy = working.isNotEmpty, q = review;
    if (q != null) {
      final pct = toNum(q['fee_percent']) ?? 0;
      return form([
        if (widget.config['practice'] == true) practiceNote(widget.config),
        DetailBox([
          if (q['for'] != null) KRow('For', '${q['for']}'),
          KRow('From card', '${q['card']['masked_number']}'),
          KRow('To your bank account', _bankName(q['bank_account'])),
          FeeLines(q, amountLabel: 'Amount to your account', feeLabel: pct > 0 ? 'Fee (${trimNum(pct)}%)' : 'Platform fee', totalLabel: 'Charged to your card'),
        ]),
        Muted(widget.config['practice'] == true ? 'Test mode – no card is charged and no money is sent.'
            : "You'll authorise the charge on your card on the provider's secure page. Your card issuer may treat this as a cash-advance-type transaction and charge its own fees and interest.", size: 12),
        SlideToPay(label: 'Slide to pay ${fmtINR(q['total'])}', loading: busy, onConfirm: send),
        KButton('Back', kind: 'ghost', full: true, onTap: () => setState(() => review = null)),
      ]);
    }
    final lim = widget.config['limits'] as Map?, usedToday = widget.config['used']?['today'];
    return form([
      FieldShell(
        label: 'Credit card',
        error: errors['card_id'],
        child: cards == null
            ? const Bone(56)
            : cards!.isEmpty
                ? const Note(text: 'Link a credit card first on the Cards page.')
                : Column(children: [
                    for (final c in cards!)
                      ChoiceTile(on: card == '${c['card_id']}', leading: BankLogo((c['provider'] as Map).cast<String, dynamic>(), size: 36), title: '${c['provider']['short_name'] ?? c['provider']['name']} ${c['masked_number']}', sub: c['is_primary'] == true ? 'Primary card' : null, onTap: () => setState(() => card = '${c['card_id']}')),
                  ]),
      ),
      FieldShell(
        label: 'Your bank account',
        error: errors['bank_account_id'],
        child: banks == null
            ? const Bone(56)
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                for (final b in banks!) ChoiceTile(on: bank == '${b['id']}', leading: const IconTile(LucideIcons.landmark, size: 36), title: _bankName(b), sub: '${b['holder_name']} · ${b['test'] == true ? 'Test only – not checked by a bank' : 'Verified'}', onTap: () => setState(() => bank = '${b['id']}')),
                if (adding)
                  BankAccountForm(onCancel: () => setState(() => adding = false), onSaved: (b) {
                    setState(() {
                      adding = false;
                      bank = '${b['id']}';
                    });
                    loadBanks();
                  })
                else
                  KButton('Add a bank account', kind: 'secondary', small: true, icon: LucideIcons.plus, onTap: () => setState(() => adding = true)),
              ]),
      ),
      MoneyField(
        label: 'Amount', placeholder: '0.00', value: amount, error: errors['amount'],
        hint: lim == null ? null : 'Between ${inr(lim['min'])} and ${inr(lim['max'])}. Used today: ${fmtINR(usedToday)} of ${inr(lim['daily'])}.',
        onChanged: (v) => setState(() {
          amount = v;
          errors.remove('amount');
        }),
      ),
      KButton('Review transfer', full: true, loading: busy, onTap: card.isEmpty || bank.isEmpty || amount.isEmpty || adding ? null : check),
    ]);
  }
}

/// Add a bank account, or with `account` replace a saved one with corrected details (verified again).
class BankAccountForm extends StatefulWidget {
  final Json? account;
  final ValueChanged<Json> onSaved;
  final VoidCallback onCancel;
  const BankAccountForm({super.key, this.account, required this.onSaved, required this.onCancel});
  @override
  State<BankAccountForm> createState() => _BankAccountFormState();
}

class _BankAccountFormState extends State<BankAccountForm> {
  late final f = {'holder_name': '${auth.user?['full_name'] ?? ''}', 'account_number': '', 'confirm_account_number': '', 'ifsc': '${widget.account?['ifsc'] ?? ''}'};
  Map<String, String> errors = {};
  String notice = '';
  bool busy = false;

  Future<void> save() async {
    setState(() {
      busy = true;
      errors = {};
      notice = '';
    });
    final a = widget.account;
    final r = await auth.api('/card-transfers/bank-accounts${a == null ? '' : '/${a['id']}'}', method: a == null ? 'POST' : 'PUT', body: f);
    if (!mounted) return;
    setState(() {
      busy = false;
      errors = r.errors;
      notice = r.ok || r.errors.isNotEmpty ? '' : r.message;
    });
    if (!r.ok) return;
    toast('success', r.message);
    widget.onSaved((r.data['bank_account'] as Map).cast<String, dynamic>());
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.account;
    Widget field(String k, String label, {bool number = false, String? placeholder}) => Padding(
        padding: const EdgeInsets.only(top: 14),
        child: KField(label: label, placeholder: placeholder, value: f[k]!, error: errors[k], upper: k == 'ifsc', maxLength: k == 'ifsc' ? 11 : number ? 18 : 80, keyboard: number ? TextInputType.number : null, allow: number ? RegExp(r'\d') : k == 'ifsc' ? RegExp('[A-Za-z0-9]') : null, onChanged: (v) => setState(() {
          f[k] = v;
          errors.remove(k);
        })));
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(border: Border.all(color: context.c.line), borderRadius: BorderRadius.circular(16)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        T(a == null ? 'Add your bank account' : 'Update ${_bankName(a)}', w: 600),
        const Gap(4),
        Muted("It must be in your own name. The bank confirms the account and the name on it before it can be used.${a == null ? '' : " Enter the full account number again — it's never shown back. Past transfers keep the old details."}", size: 12),
        field('holder_name', 'Account holder name'),
        field('account_number', 'Account number', number: true),
        field('confirm_account_number', 'Confirm account number', number: true),
        field('ifsc', 'IFSC', placeholder: 'HDFC0001234'),
        if (notice.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 14), child: Note(tone: 'error', text: notice)),
        const Gap(16),
        ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: busy ? null : widget.onCancel), KButton(a == null ? 'Verify & add' : 'Verify & save', full: true, loading: busy, onTap: save)),
      ]),
    );
  }
}

// ── Home → Transfer to self ──
class SelfTransferScreen extends StatefulWidget {
  const SelfTransferScreen({super.key});
  @override
  State<SelfTransferScreen> createState() => _SelfTransferScreenState();
}

class _SelfTransferScreenState extends State<SelfTransferScreen> with Loads {
  Json? cfg;
  List<Json>? list;
  @override
  Future<void> load() => Future.wait([
        _config().then((c) => put(() => cfg = c)),
        auth.api('/card-transfers?limit=20').then((r) => put(() => list = jsonList(r.data['transfers']))),
      ]);

  @override
  Widget build(BuildContext context) {
    final c = cfg, lim = c?['limits'] as Map?;
    return KPage(back: ('/dashboard', 'Home'), title: 'Transfer to self', text: 'Move money from your linked credit card to your own verified bank account.', onRefresh: load, children: [
      if (c != null && c['available'] != true) Note(tone: 'warn', title: "Transfer to self isn't available yet", text: '${c['reason'] ?? ''}'),
      if (c?['practice'] == true) practiceNote(c),
      KButton('Transfer to my bank', icon: LucideIcons.arrowRightLeft, large: true, full: true, onTap: c == null ? null : () => startTransfer(context, config: c)),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Heading('Your transfers'),
          const Gap(8),
          if (list == null) const Bones(2, 60)
          else if (list!.isEmpty) const Empty(icon: LucideIcons.arrowRightLeft, title: 'No transfers yet', text: 'Transfers from your credit card to your bank account appear here with their status.')
          else Lined([for (final t in list!) TransferRow(t)]),
        ]),
      ),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Heading('Fees & limits', size: 16),
          const Gap(4),
          if (c == null) const Bone(80)
          else if (lim == null) const Muted('Shown once transfers are available.')
          else ...[
            KRow('Per transfer', '${inr(lim['min'])} – ${inr(lim['max'])}'),
            KRow('Daily limit', inr(lim['daily'])),
            if (c['used'] != null) KRow('Used today', fmtINR(c['used']['today'])),
          ],
          const Gap(8),
          const Muted('Fees are shown before you confirm. Your card issuer may treat this as a cash-advance-type transaction and charge its own fees and interest.', size: 12),
        ]),
      ),
    ]);
  }
}

// ── Bills → Other Bills ──
class OtherBillsScreen extends StatefulWidget {
  const OtherBillsScreen({super.key});
  @override
  State<OtherBillsScreen> createState() => _OtherBillsScreenState();
}

class _OtherBillsScreenState extends State<OtherBillsScreen> with Loads {
  Json? cfg;
  List<Json>? bills;
  List<Json> transfers = [];
  String error = '';
  @override
  Future<void> load() => Future.wait([
        _config().then((c) => put(() => cfg = c)),
        auth.api('/bills/saved').then((r) => put(() {
              error = r.ok ? '' : r.message;
              if (r.ok) bills = jsonList(r.data['billers']);
            })),
        auth.api('/card-transfers?limit=10').then((r) => put(() => transfers = jsonList(r.data['transfers']))),
      ]);

  @override
  Widget build(BuildContext context) {
    final c = cfg;
    return KPage(
      back: ('/dashboard/bill-pay', 'Bills & Payments'),
      title: 'Other Bills',
      text: "All the bills you've added. Pay / Transfer moves money from your linked credit card to your own bank account.",
      action: KButton('Saved bank accounts', kind: 'link', icon: LucideIcons.landmark, onTap: () => context.push(_accounts)),
      onRefresh: load,
      children: [
        if (c != null && c['available'] != true) Note(tone: 'warn', title: "Credit card to bank transfers aren't available", text: '${c['reason'] ?? ''}'),
        if (c?['practice'] == true) practiceNote(c),
        if (error.isNotEmpty) LoadError(error, load)
        else
          KCard(
            pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: bills == null
                ? const Bones(2, 60)
                : bills!.isEmpty
                    ? Empty(icon: LucideIcons.receiptText, title: 'No bills added yet', text: 'Add a bill from Bills & Payments — it will appear here with its due date and amount.', action: KButton('Go to Bills & Payments', kind: 'link', onTap: () => context.push('/dashboard/bill-pay')))
                    : Lined([
                        for (final s in bills!)
                          Padding(
                            padding: const EdgeInsets.symmetric(vertical: 6),
                            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                              LineItem(
                                leading: IconTile(null, emoji: '${s['emoji']}', size: 42, bg: context.c.surface2),
                                title: savedName(s),
                                sub: '${s['category_name']} · ${s['next_due_date'] == null ? 'No due date' : 'Due ${fmtDate(s['next_due_date'])}'}',
                                trailing: s['amount'] == null ? const Muted('Amount not set', size: 12) : T(fmtINR(s['amount']), w: 700),
                                below: dueState[s['due_state']] == null ? null : Align(alignment: Alignment.centerLeft, child: Pill(s['due_state'] == 'UPCOMING' ? dueText(s['next_due_date']) : dueState[s['due_state']]!.$1, tone: dueState[s['due_state']]!.$2)),
                              ),
                              KButton('Pay / Transfer', small: true, icon: LucideIcons.arrowRightLeft, full: true, onTap: c == null ? null : () => startTransfer(context, config: c, bill: s)),
                              const Gap(6),
                            ]),
                          ),
                      ]),
          ),
        if (transfers.isNotEmpty) KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [const Heading('Recent transfers'), Lined([for (final t in transfers) TransferRow(t)])])),
      ],
    );
  }
}

/// "Credit card → bank transfer" below a bill type's form. Availability, limits, fees and status come from the server.
class CategoryTransferPanel extends StatefulWidget {
  final Json category;
  final Json? bill;
  const CategoryTransferPanel({super.key, required this.category, this.bill});
  @override
  State<CategoryTransferPanel> createState() => _CategoryTransferPanelState();
}

class _CategoryTransferPanelState extends State<CategoryTransferPanel> with Loads {
  Json? cfg;
  List<Json> recent = [];
  @override
  Future<void> load() => Future.wait([
        _config().then((c) => put(() => cfg = c)),
        auth.api('/card-transfers?${widget.bill != null ? 'saved_biller_id=${Uri.encodeQueryComponent('${widget.bill!['id']}')}' : 'category=${Uri.encodeQueryComponent('${widget.category['code']}')}'}&limit=5').then((r) => put(() => recent = jsonList(r.data['transfers']))),
      ]);

  @override
  Widget build(BuildContext context) {
    final c = cfg, on = c?['available'] == true, lim = c?['limits'] as Map?, fee = toNum(c?['fee_percent']) ?? 0;
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [const IconTile(LucideIcons.arrowRightLeft, size: 42), const Gap(12), const Expanded(child: Heading('Credit card → bank transfer', size: 16)), if (c != null) Pill(on ? 'Available' : 'Unavailable', tone: on ? 'success' : 'neutral')]),
        const Gap(8),
        Muted('Move money from your linked credit card to your own verified bank account for ${widget.bill != null ? savedName(widget.bill!) : 'your ${'${widget.category['name']}'.toLowerCase()}'}.'),
        const Gap(12),
        if (c == null) const Bone(44)
        else if (!on) Note(tone: 'warn', title: 'Not available right now', text: '${c['reason'] ?? ''}')
        else if (lim != null) Muted("${inr(lim['min'])} – ${inr(lim['max'])} per transfer · ${inr(lim['daily'])} a day${fee > 0 ? ' · ${trimNum(fee)}% fee' : ''}.${c['practice'] == true ? ' Test mode – no card is charged and no money is sent.' : " You authorise every charge on the provider's secure page — your card number, CVV and PIN never reach Kredo."}", size: 12),
        const Gap(14),
        twoUp(KButton('Bank accounts', kind: 'secondary', small: true, full: true, onTap: () => context.push(_accounts)), KButton('Transfer', small: true, full: true, icon: LucideIcons.arrowRightLeft, onTap: c == null ? null : () => startTransfer(context, config: c, bill: widget.bill, category: widget.bill == null ? widget.category : null))),
        if (recent.isNotEmpty) ...[const Gap(16), const Eyebrow('Recent transfers'), Lined([for (final t in recent) TransferRow(t)]), KButton('All transfers', kind: 'link', onTap: () => context.push('/dashboard/history?tab=transfers'))],
      ]),
    );
  }
}

// ── Saved bank accounts ──
class BankAccountsScreen extends StatefulWidget {
  const BankAccountsScreen({super.key});
  @override
  State<BankAccountsScreen> createState() => _BankAccountsScreenState();
}

class _BankAccountsScreenState extends State<BankAccountsScreen> with Loads {
  Json? cfg, data;
  String error = '', mode = ''; // '' | add | the id being edited
  @override
  Future<void> load() => Future.wait([
        _config().then((c) => put(() => cfg = c)),
        auth.api('/card-transfers/bank-accounts').then((r) => put(() {
              error = r.ok ? '' : r.message;
              if (r.ok) data = r.data;
            })),
      ]);

  Future<void> remove(Json b) async {
    final ok = await confirm(context, title: 'Remove this bank account?', danger: true, label: 'Remove', message: '${_bankName(b)} will no longer be available for transfers. Past transfers to it stay in your history.', onConfirm: () async {
      final r = await auth.api('/card-transfers/bank-accounts/${b['id']}', method: 'DELETE');
      return r.ok ? null : r.message;
    });
    if (!ok) return;
    toast('success', 'Bank account removed.');
    load();
  }

  void done(Json _) {
    setState(() => mode = '');
    load();
  }

  @override
  Widget build(BuildContext context) {
    final on = cfg?['available'] == true, list = jsonList(data?['bank_accounts']), max = (toNum(data?['max']) ?? 5).toInt(), full = list.length >= max;
    void cancel() => setState(() => mode = '');
    return KPage(back: ('/dashboard/bill-pay', 'Bills & Payments'), title: 'Saved bank accounts', text: 'Your own bank accounts that credit card transfers can be sent to. Each one is verified with the bank in your name.', onRefresh: load, children: [
      if (cfg != null && !on) Note(tone: 'warn', title: "Credit card to bank transfers aren't available", text: "${cfg!['reason'] ?? ''} Accounts can't be added or updated until then."),
      if (cfg?['practice'] == true) practiceNote(cfg),
      if (error.isNotEmpty) LoadError(error, load)
      else if (data == null) const Bones(2, 80)
      else ...[
        if (list.isEmpty && mode.isEmpty) Empty(icon: LucideIcons.landmark, title: 'No saved bank accounts', text: on ? 'Add your own bank account to receive money from your credit card.' : 'You can add one once transfers are available.'),
        for (final b in list)
          mode == '${b['id']}'
              ? BankAccountForm(account: b, onCancel: cancel, onSaved: done)
              : KCard(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    Row(children: [
                      const IconTile(LucideIcons.landmark, size: 42),
                      const Gap(12),
                      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(_bankName(b), w: 700, max: 1), Muted('${b['holder_name']} · IFSC ${b['ifsc']}', size: 12, max: 1)])),
                    ]),
                    const Gap(10),
                    Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                      b['test'] == true ? const Pill('Test only – not checked by a bank', tone: 'warning') : Pill('Verified${b['verified_at'] == null ? '' : ' ${fmtDate(b['verified_at'])}'}', tone: 'success'),
                      Muted('${(toNum(b['transfers']) ?? 0) > 0 ? plural(toNum(b['transfers'])!, 'transfer') : 'Not used yet'}${b['last_used_at'] == null ? '' : ' · last ${fmtDate(b['last_used_at'])}'}', size: 12),
                    ]),
                    const Gap(12),
                    twoUp(KButton('Edit', kind: 'secondary', small: true, full: true, icon: LucideIcons.pencil, onTap: on && mode.isEmpty ? () => setState(() => mode = '${b['id']}') : null),
                        KButton('Remove', kind: 'secondary', small: true, full: true, icon: LucideIcons.trash2, onTap: mode.isEmpty ? () => remove(b) : null)),
                  ]),
                ),
        if (mode == 'add') BankAccountForm(onCancel: cancel, onSaved: done)
        else KButton('Add a bank account', kind: 'secondary', icon: LucideIcons.plus, full: true, onTap: !on || full || mode.isNotEmpty ? null : () => setState(() => mode = 'add')),
        if (full && mode.isEmpty) Muted('You can save up to $max accounts. Remove one to add another.', size: 12),
      ],
    ]);
  }
}

// ── Transfer status ──
class TransferScreen extends StatefulWidget {
  final String id;
  const TransferScreen({super.key, required this.id});
  @override
  State<TransferScreen> createState() => _TransferScreenState();
}

class _TransferScreenState extends State<TransferScreen> {
  Json? t;
  String error = '';
  Timer? _next;
  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    _next?.cancel();
    super.dispose();
  }

  Future<void> load([int tries = 0]) async {
    _next?.cancel();
    final r = await auth.api('/card-transfers/${widget.id}');
    if (!mounted) return;
    setState(() {
      if (r.ok) t = (r.data['transfer'] as Map).cast<String, dynamic>();
      error = r.ok ? '' : r.message;
    });
    final open = r.ok ? ['CREATED', 'PROCESSING'].contains(t!['status']) : r.offline && tries > 0;
    if (open && tries < 40) _next = Timer(const Duration(seconds: 3), () => load(tries + 1));
    if (r.ok && !open && tries > 0) app.reload();
  }

  @override
  Widget build(BuildContext context) {
    final x = t;
    Widget body() {
      if (x == null) return error.isNotEmpty ? LoadError(error, load) : const Bone(320);
      final s = '${x['status']}', st = _state[s] ?? _state['PROCESSING']!;
      final message = x['test'] == true ? switch (s) {
        'SUCCESS' => 'Test transfer finished. No card was charged and no money was sent to your bank.',
        'FAILED' => '${x['failure_reason'] ?? 'Test transfer declined. No money was moved.'}',
        _ => 'Test transfer in progress. No card is charged and no money is sent.',
      } : switch (s) {
        'SUCCESS' => 'The provider confirmed the money was credited to your bank account.',
        'CREATED' => "Waiting for you to authorise the charge on the provider's secure page.",
        'FAILED' => '${x['failure_reason'] ?? "The transfer didn't go through. If your card was charged, the provider reverses it."}',
        'CANCELLED' => 'This transfer was cancelled before your card was charged.',
        _ => "Your card was charged and the provider is crediting your bank account. This updates automatically — please don't transfer again.",
      };
      return KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Center(child: StatusMark({'SUCCESS': 'success', 'FAILED': 'failed', 'CANCELLED': 'cancelled'}[s] ?? 'pending', size: s == 'SUCCESS' ? 92 : 64)),
          const Gap(12),
          Center(child: T(fmtINR(x['amount']), size: 30, w: 800)),
          const Gap(8),
          Center(child: Pill(st.$1, tone: st.$2)),
          if (x['test'] == true) ...[const Gap(6), const Center(child: Pill('Test – no money sent', tone: 'warning'))],
          const Gap(12),
          Muted(message, align: TextAlign.center),
          const Gap(20),
          DetailBox([
            const T('Transaction details', w: 600),
            KRow('Transaction ID', '${x['transaction_id']}', mono: true),
            if (x['bill']?['name'] != null) KRow('For bill', '${x['bill']['name']}'),
            KRow('From card', '${x['card']['provider_name'] ?? ''} ${x['card']['masked_number']}'.trim()),
            KRow('To bank account', _bankName(x['bank_account'])),
            FeeLines(x, totalLabel: 'Charged to card'),
            if (x['bank_ref'] != null) KRow('Bank reference (UTR)', '${x['bank_ref']}', mono: true),
            KRow('Created', fmtDateTime(x['created_at'])),
            if (x['completed_at'] != null) KRow('Completed', fmtDateTime(x['completed_at'])),
            if (x['provider_mode'] == 'test') T('Sandbox (test mode) — no real money moved.', size: 12, color: context.c.warningFg),
          ]),
          if (['SUCCESS', 'FAILED'].contains(s)) Padding(padding: const EdgeInsets.only(top: 16), child: DownloadButton.receipt('transfer-${x['transfer_id']}', x['transaction_id'], full: true)),
        ]),
      );
    }

    return KPage(back: ('/dashboard/bill-pay/other', 'Other Bills'), title: 'Transfer status', onRefresh: load, children: [body()]);
  }
}
