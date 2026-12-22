/// Several credit card bills in one payment. Pick cards, Kredo asks each bank for the bill, then one secure checkout
/// (UPI, net banking or debit card) collects the total. Each bill keeps its own transaction ID, receipt and refund.
/// Everything shown comes from the server: the gateway window closing proves nothing.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import 'checkout.dart';

const _open = ['AWAITING_PAYMENT', 'PROCESSING'];
const _basketState = {...billState, 'PARTLY_PAID': ('Partly paid', 'warning')};
String _clean(String v) => v.replaceAll(RegExp(r'[^\d.]'), '');

class PayCardBillsScreen extends StatefulWidget {
  const PayCardBillsScreen({super.key});
  @override
  State<PayCardBillsScreen> createState() => _PayCardBillsScreenState();
}

class _PayCardBillsScreenState extends State<PayCardBillsScreen> {
  Json? data, review, basket;
  String error = '', notice = '', busy = '';
  final picked = <String>{};
  Map<String, Json>? bills; // card_id → fetched bill (with bill_token)
  final amounts = <String, String>{};
  String _key = newIdempotencyKey();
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

  List<Json> get cards => ((data?['cards'] as List?) ?? const []).map((e) => (e as Map).cast<String, dynamic>()).toList();
  List<Json> get chosen => cards.where((c) => picked.contains(c['card_id'])).toList();

  Future<void> load() async {
    final r = await auth.api('/bills/baskets/cards');
    if (!mounted) return;
    setState(() {
      error = r.ok ? '' : r.message;
      if (!r.ok) return;
      data = r.data;
      picked
        ..clear()
        ..addAll(cards.where((c) => c['payable'] == true && c['bill'] != null && c['bill']['status'] != 'PAID').map((c) => '${c['card_id']}'));
    });
  }

  void changed() => setState(() {
        review = null;
        _key = newIdempotencyKey();
      });

  Future<void> fetch() async {
    setState(() {
      busy = 'fetch';
      notice = '';
      review = null;
    });
    final r = await auth.post('/bills/baskets/cards/fetch', {'card_ids': chosen.map((c) => c['card_id']).toList()});
    if (!mounted) return;
    setState(() {
      busy = '';
      if (!r.ok) {
        notice = r.message;
        return;
      }
      final list = ((r.data['bills'] as List?) ?? const []).map((e) => (e as Map).cast<String, dynamic>());
      bills = {for (final b in list) '${b['card_id']}': b};
      amounts.clear();
      for (final b in list.where((b) => b['error'] == null)) {
        final kredo = toNum(b['kredo_remaining']) ?? 0;
        amounts['${b['card_id']}'] = '${kredo > 0 ? b['kredo_remaining'] : b['amount_due']}';
      }
      _key = newIdempotencyKey();
    });
  }

  List<Json> get items => chosen
      .where((c) => bills?[c['card_id']] != null && bills![c['card_id']]!['error'] == null)
      .map((c) => <String, dynamic>{'card_id': c['card_id'], 'amount': _clean(amounts['${c['card_id']}'] ?? ''), 'bill_token': bills![c['card_id']]!['bill_token']})
      .toList();

  Future<void> doReview() async {
    setState(() {
      busy = 'review';
      notice = '';
    });
    final r = await auth.post('/bills/baskets/review', {'items': items});
    if (!mounted) return;
    setState(() {
      busy = '';
      if (r.ok) {
        review = r.data;
      } else {
        notice = r.message;
      }
    });
  }

  Future<void> follow(String ref, [int tries = 0]) async {
    _next?.cancel();
    final r = await auth.api('/bills/baskets/$ref');
    if (!mounted) return;
    if (r.ok) setState(() => basket = (r.data['basket'] as Map).cast<String, dynamic>());
    final open = r.ok ? _open.contains(basket!['state']) : r.offline;
    if (open && tries < 40) _next = Timer(const Duration(seconds: 3), () => follow(ref, tries + 1));
    if (r.ok && !open) app.reload();
  }

  Future<void> pay() async {
    final r0 = review!;
    ApiResult? made;
    setState(() => notice = '');
    final ok = await askMpin(context, subtitle: 'Pay ${fmtINR(r0['total'])} · ${r0['count']} card bill${r0['count'] == 1 ? '' : 's'}', onSubmit: (mpin) async {
      made = await auth.post('/bills/baskets/session', {'items': items, 'mpin': mpin, 'idempotency_key': _key});
      return ['MPIN_INVALID', 'MPIN_REQUIRED'].contains(made!.code) ? made!.message : null;
    });
    if (!ok || made == null || !mounted) return;
    final r = made!;
    if (!r.ok) return setState(() => notice = r.message);
    final b = (r.data['basket'] as Map).cast<String, dynamic>(), co = (r.data['checkout'] as Map? ?? const {}).cast<String, dynamic>();
    final ref = '${b['basket_ref']}', first = '${(b['payments'] as List).first['payment_id']}';
    setState(() {
      basket = b;
      busy = 'pay';
    });
    final options = co['provider'] == 'RAZORPAY' ? (co['options'] as Map?)?.cast<String, dynamic>() : null;
    if (co['payment_session_id'] == null && options == null) {
      setState(() => busy = '');
      return follow(ref);
    }
    final (:end, :signed) = options != null ? await openRazorpay(options) : (end: await openCashfree('${co['payment_session_id']}', '${co['environment']}'), signed: const <String, String>{});
    if (!mounted) return;
    if (end == CheckoutEnd.returned) {
      await auth.post('/bills/payments/verify', {'order_id': co['order_id'], ...signed});
      if (!mounted) return;
      setState(() => busy = '');
      return follow(ref);
    }
    final c = await auth.post('/bills/payments/$first/cancel');
    if (!mounted) return;
    final all = ((c.data['payments'] as List?) ?? const []);
    if (c.ok && all.isNotEmpty && all.every((p) => p['state'] == 'CANCELLED')) {
      setState(() {
        busy = '';
        basket = null;
        _key = newIdempotencyKey();
        notice = end == CheckoutEnd.failed ? "Couldn't load the secure payment window. Check your connection and try again." : 'Payment cancelled. No money was taken.';
      });
    } else {
      setState(() => busy = '');
      follow(ref); // money may have moved: show what the server knows
    }
  }

  @override
  Widget build(BuildContext context) {
    const back = ('/dashboard/cards', 'Cards');
    const text = 'Choose the cards, check each bill, then pay them all in one go by UPI, net banking or debit card.';
    if (basket != null) return KPage(back: back, title: 'Pay card bills together', children: [_result(basket!)]);
    final d = data;
    return KPage(back: back, title: 'Pay card bills together', text: text, onRefresh: load, children: [
      if (d == null)
        error.isNotEmpty ? LoadError(error, load) : const Bones(3, 72)
      else if (cards.isEmpty)
        Empty(icon: LucideIcons.creditCard, title: 'No linked cards', text: 'Link your credit cards first, then pay their bills here.', action: KButton('Go to cards', small: true, onTap: () => context.go('/dashboard/cards')))
      else ...[
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Eyebrow('All card bills'),
            KRow('Left to pay', T(fmtINR(d['total_remaining']), w: 700)),
            KRow('Minimum due', fmtINR(d['minimum_remaining'])),
            KRow('Cards with a bill', '${d['with_bills']} of ${cards.length}'),
            if (d['mode'] == 'test') Muted('${d['gateway']} test mode: no real money moves.', size: 12),
          ]),
        ),
        for (final c in cards) _card(c),
        if (d['live'] != true) Note(tone: 'warn', icon: LucideIcons.triangleAlert, text: '${d['reason'] ?? ''}'),
        if (notice.isNotEmpty) Note(tone: 'danger', icon: LucideIcons.circleAlert, text: notice),
        if (d['live'] == true && bills == null)
          KButton('Get the latest bills (${chosen.length})', icon: LucideIcons.refreshCw, full: true, loading: busy == 'fetch', onTap: chosen.isEmpty || busy.isNotEmpty ? null : fetch),
        if (d['live'] == true && bills != null && review == null)
          KButton('Review ${items.length} bill${items.length == 1 ? '' : 's'}', full: true, loading: busy == 'review',
              onTap: items.isEmpty || items.any((i) => (num.tryParse('${i['amount']}') ?? 0) <= 0) || busy.isNotEmpty ? null : doReview),
        if (review != null) _review(review!),
      ],
    ]);
  }

  Widget _card(Json c) {
    final id = '${c['card_id']}', b = c['bill'] as Map?, f = bills?[id], can = c['payable'] == true;
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        KCheck(
          value: picked.contains(id),
          onChanged: !can || busy.isNotEmpty
              ? null
              : (v) {
                  setState(() {
                    v ? picked.add(id) : picked.remove(id);
                    bills = null;
                  });
                  changed();
                },
          child: Row(children: [
            BankLogo((c['provider'] as Map).cast<String, dynamic>(), size: 36),
            const Gap(10),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                T('${c['label']}', w: 600),
                Muted(b != null ? 'Left to pay ${fmtINR(b['remaining'])} · due ${fmtDate(b['due_date'])}' : can ? 'No bill added' : "Kredo can't pay this bank's card bills yet", size: 12),
              ]),
            ),
          ]),
        ),
        if (f != null) ...[
          const Gap(8),
          if (f['error'] != null)
            Muted('${f['error']}', size: 13)
          else ...[
            KRow('Bank says due', fmtINR(f['amount_due'])),
            if (f['minimum_due'] != null) KRow('Minimum', fmtINR(f['minimum_due'])),
            if (f['customer_name'] == 'TEST BILL') const Muted('Test bill (sandbox)', size: 12),
            MoneyField(label: 'Amount to pay', value: amounts[id] ?? '', enabled: f['partial_allowed'] == true && busy.isEmpty, onChanged: (v) {
              amounts[id] = _clean(v);
              changed();
            }),
          ],
        ],
      ]),
    );
  }

  Widget _review(Json r) => KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Eyebrow('One payment for ${r['count']} bill${r['count'] == 1 ? '' : 's'}'),
          for (final l in ((r['bills'] as List?) ?? const []).map((e) => (e as Map).cast<String, dynamic>())) ...[
            KRow('${l['label']}', fmtINR(l['total'])),
            if ((toNum(l['fee']) ?? 0) + (toNum(l['tax']) ?? 0) > 0) Muted('${fmtINR(l['amount'])} + fee ${fmtINR((toNum(l['fee']) ?? 0) + (toNum(l['tax']) ?? 0))}', size: 12, align: TextAlign.right),
          ],
          const Divider(),
          KRow('Total', T(fmtINR(r['total']), w: 800, size: 18), strong: true),
          const Gap(6),
          Muted("${r['gateway']}'s secure window opens next. Pay by ${r['pay_label']}; a credit card can't pay a credit card bill. "
              "Each bill gets its own receipt. If a bank refuses one, only that bill's amount is refunded.", size: 12),
          const Gap(12),
          SlideToPay(label: 'Slide to pay ${fmtINR(r['total'])}', loading: busy == 'pay', onConfirm: busy.isEmpty ? pay : null),
        ]),
      );

  Widget _result(Json b) {
    final st = _basketState[b['state']] ?? _basketState['PROCESSING']!, open = _open.contains(b['state']);
    final pays = ((b['payments'] as List?) ?? const []).map((e) => (e as Map).cast<String, dynamic>());
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Icon(b['state'] == 'PAID' ? LucideIcons.circleCheck : LucideIcons.layers, size: 30, color: b['state'] == 'PAID' ? context.c.successFg : context.c.subtle),
          const Gap(10),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              T(fmtINR(b['total']), size: 20, w: 800),
              Muted('${pays.length} card bills · ref ${b['basket_ref']}', size: 12),
            ]),
          ),
          Pill(st.$1, tone: st.$2),
        ]),
        if (open) ...[const Gap(10), const Muted("Checking with the payment provider and the banks… please don't pay again.", size: 13)],
        const Gap(8),
        for (final p in pays)
          LineItem(
            title: '${p['biller_name']} · ${p['account_label']}',
            sub: '${p['transaction_id']}${p['refund_status'] != null && p['refund_status'] != 'NONE' ? ' · refund ${'${p['refund_status']}'.toLowerCase()}' : ''}',
            trailing: Pill((billState[p['state']] ?? billState['PROCESSING']!).$1, tone: (billState[p['state']] ?? billState['PROCESSING']!).$2),
            onTap: () => context.push('/dashboard/bill-pay/payments/${p['payment_id']}'),
          ),
        if (!open) ...[
          const Gap(10),
          KButton('Done', kind: 'secondary', full: true, onTap: () {
            setState(() {
              basket = null;
              review = null;
              bills = null;
            });
            load();
          }),
        ],
      ]),
    );
  }
}
