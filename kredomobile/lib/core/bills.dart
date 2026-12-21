/// Bills & Payments rules. They mirror backend/portal/helpers/bill_forms.py; the server checks everything again.
library;

import 'format.dart';

typedef Json = Map<String, dynamic>;

/// A list of objects from the server (empty when missing).
List<Json> jsonList(dynamic v) => v is List ? v.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList() : [];

const billState = {
  'PAID': ('Paid', 'success'),
  'PROCESSING': ('Processing', 'warning'),
  'AWAITING_PAYMENT': ('Awaiting payment', 'neutral'),
  'FAILED': ('Failed', 'danger'),
  'CANCELLED': ('Cancelled', 'neutral'),
};
const dueState = {
  'OVERDUE': ('Overdue', 'danger'),
  'DUE_TODAY': ('Due today', 'danger'),
  'DUE_SOON': ('Due soon', 'warning'),
  'UPCOMING': ('Upcoming', 'neutral'),
};

final _rx = {
  'mobile': RegExp(r'^[6-9]\d{9}$'),
  'email': RegExp(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$"),
  'upi': RegExp(r'^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}$'),
  'bank_account': RegExp(r'^\d{9,18}$'),
  'ifsc': RegExp(r'^[A-Z]{4}0[A-Z0-9]{6}$'),
  'pan': RegExp(r'^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$'),
  'vehicle': RegExp(r'^([A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}|\d{2}BH\d{4}[A-Z]{1,2})$'),
  'digits4': RegExp(r'^\d{4}$'),
  'name': RegExp(r"^[A-Za-z][A-Za-z .'-]{1,79}$"),
  'ref': RegExp(r'^[A-Za-z0-9/-]{2,30}$'),
};
const _msg = {
  'mobile': 'Enter a valid 10-digit mobile number.',
  'email': 'Enter a valid email address.',
  'upi': 'Enter a valid UPI ID (like name@bank).',
  'bank_account': 'Enter a valid bank account number (9 to 18 digits).',
  'ifsc': 'Enter a valid 11-character IFSC (like HDFC0001234).',
  'pan': 'Enter a valid PAN (like ABCPE1234F).',
  'vehicle': 'Enter a valid vehicle number (like MH12AB1234).',
  'digits4': 'Enter exactly 4 digits.',
  'name': 'Enter a valid name.',
  'ref': 'Use letters, numbers, / and - only.',
};

/// What was typed, tidied into the value the server expects.
String normalizeField(String type, dynamic v) {
  final s = '${v ?? ''}'.trim();
  if (type == 'mobile') {
    final d = s.replaceAll(RegExp(r'\D'), '');
    return d.length > 10 ? d.substring(d.length - 10) : d;
  }
  if (['ifsc', 'pan', 'vehicle', 'ref', 'account'].contains(type)) return s.replaceAll(RegExp(r'[\s-]'), '').toUpperCase();
  if (type == 'bank_account') return s.replaceAll(RegExp(r'\s'), '');
  if (type == 'email' || type == 'upi') return s.toLowerCase();
  return s.replaceAll(RegExp(r'\s+'), ' ');
}

/// Whether a field applies given the others (a UPI ID only when paying to UPI, say).
bool fieldVisible(Json f, Json values) => f['required_if'] == null || values[f['required_if'][0]] == f['required_if'][1];

String validateField(Json f, dynamic raw, {Json values = const {}, Json? biller, num? amount}) {
  if (!fieldVisible(f, values)) return '';
  final type = '${f['type']}', label = '${f['label']}', v = normalizeField(type, raw);
  final over = toNum(f['required_over']);
  final required = f['required'] == true || f['required_if'] != null || (over != null && over > 0 && (amount ?? 0) > over);
  if (v.isEmpty) {
    if (!required) return '';
    return ['select', 'state', 'biller'].contains(type) ? 'Choose the ${label.toLowerCase()}.' : 'Enter the ${lowerFirst(label)}.';
  }
  if (_rx[type] != null) return _rx[type]!.hasMatch(v) ? '' : _msg[type]!;
  switch (type) {
    case 'account':
      final l = '${biller?['account_label'] ?? label}', hint = '${biller?['account_hint'] ?? ''}';
      final rx = RegExp('^(?:${biller?['account_pattern'] ?? '[A-Za-z0-9/-]{4,25}'})\$', caseSensitive: false);
      return rx.hasMatch(v) && v.length <= 40 ? '' : 'Enter a valid ${l.toLowerCase()}.${hint.isEmpty ? '' : ' ($hint)'}';
    case 'day':
      final n = int.tryParse(v);
      return n != null && n >= 1 && n <= 28 ? '' : 'Choose a day between 1 and 28.';
    case 'text':
      final max = (f['max_len'] ?? 200) as num;
      return v.length <= max && v.length >= 2 ? '' : 'Keep it between 2 and $max characters.';
    case 'select':
      return (f['options'] as List).any((o) => '${o[0]}' == v) ? '' : 'Choose the ${label.toLowerCase()}.';
  }
  return '';
}

Map<String, String> validateForm(Json category, Json values, {Json? biller, num? amount}) {
  final errors = <String, String>{};
  for (final f in jsonList(category['fields'])) {
    if (f['type'] == 'biller') {
      if ('${values['biller'] ?? ''}'.isEmpty) errors['biller'] = 'Choose the ${'${f['label']}'.toLowerCase()}.';
      continue;
    }
    final e = validateField(f, values[f['key']], values: values, biller: biller, amount: amount);
    if (e.isNotEmpty) errors['${f['key']}'] = e;
  }
  return errors;
}

/// The details sent to the server: no biller, no hidden fields, values tidied.
Json detailsFrom(Json category, Json values) {
  final out = <String, dynamic>{};
  for (final f in jsonList(category['fields'])) {
    if (f['type'] == 'biller' || !fieldVisible(f, values)) continue;
    final v = normalizeField('${f['type']}', values[f['key']]);
    if (v.isNotEmpty) out['${f['key']}'] = f['type'] == 'day' ? int.parse(v) : v;
  }
  return out;
}

String _rs(num n) => '₹${groupIn(n, n == n.roundToDouble() ? 0 : 2)}';

String validateBillAmount(String raw, Json category, [Json? bill]) {
  final s = raw.replaceAll(',', '').trim();
  if (s.isEmpty) return 'Enter the amount to pay.';
  if (!RegExp(r'^\d+(\.\d{1,2})?$').hasMatch(s)) return 'Enter a valid amount (up to 2 decimals).';
  final n = num.parse(s);
  if (bill != null && category['amount_entered'] != true) {
    final due = toNum(bill['amount']) ?? 0, min = toNum(bill['min_amount']);
    if (bill['partial_allowed'] != true && n != due) return 'This biller accepts only the full amount due (${_rs(due)}).';
    if (bill['partial_allowed'] == true && min != null && min > 0 && n < min) return 'Pay at least ${_rs(min)}.';
  }
  final lo = toNum(category['min_amount']) ?? 0, hi = toNum(category['max_amount']) ?? 0;
  return n < lo || n > hi ? 'Enter an amount between ${_rs(lo)} and ${_rs(hi)}.' : '';
}

/// The credit-card-bill biller for a linked card.
String cardBillerCode(Json card) => 'CREDIT_CARD:${card['provider']?['code'] ?? ''}';

/// The gateway a payment was made with (payment.provider).
String gatewayName(dynamic provider) => switch (provider) { 'RAZORPAY' => 'Razorpay', 'CASHFREE' => 'Cashfree', _ => 'Payment gateway' };
