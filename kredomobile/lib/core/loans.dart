/// Loan types and maths for instant feedback while typing. The rules (fields, limits, rates) come from the server, which
/// works everything out again on save. Mirrors backend/portal/helpers/emi.py and loan_products.py.
library;

import 'dart:math';

import 'bills.dart' show Json, jsonList;
import 'format.dart';

const loanTypes = [
  ('personal', 'Personal Loan', '💰'),
  ('home', 'Home Loan', '🏠'),
  ('business', 'Business Loan', '💼'),
  ('gold', 'Gold Loan', '🪙'),
  ('durable', 'Consumer Durable Loan', '📺'),
  ('two_wheeler', 'Two-Wheeler Loan', '🏍️'),
  ('car', 'Car Loan', '🚗'),
  ('lap', 'Loan Against Property', '🏢'),
  ('education', 'Education Loan', '🎓'),
  ('las', 'Loan Against Securities', '📈'),
];
const emiTypes = [
  ('mobile', 'Mobile Phone EMI', '📱'),
  ('electronics', 'Consumer Electronics EMI', '🎧'),
  ('appliances', 'Home Appliances EMI', '🧺'),
  ('laptop', 'Laptop & Computer EMI', '💻'),
  ('personal', 'Personal Loan EMI', '💸'),
  ('two_wheeler', 'Two-Wheeler Loan EMI', '🛵'),
  ('furniture', 'Furniture EMI', '🛋️'),
  ('home', 'Home Loan EMI', '🔑'),
  ('car', 'Car Loan EMI', '🚙'),
  ('education', 'Education Loan EMI', '📚'),
];

(String, String) emiStatus(Json loan, [DateTime? today]) {
  final days = daysUntil(loan['next_due_date'], today);
  if (loan['status'] == 'OVERDUE' || (days != null && days < 0)) return ('Overdue', 'danger');
  if (days == 0) return ('Due today', 'danger');
  if (days != null) return days <= 5 ? ('Due soon', 'warning') : ('Upcoming', 'neutral');
  return ('No date', 'neutral');
}

/// The customer's nickname, else the product name.
String loanName(Json l) => '${[l['nickname'], l['product_name'], 'Loan'].firstWhere((x) => x != null && '$x'.isNotEmpty)}';
dynamic loanEmi(Json l) => l['next_due_amount'] ?? l['emi_amount'];
String loanMasked(Json l) => '${l['account_last4'] ?? ''}'.isEmpty ? '' : '••${l['account_last4']}';

/// Totals for the top of the Loans page. Closed loans don't count.
({int count, num outstanding, num monthly, num overdue, int overdueCount}) loanTotals(List<Json> loans) {
  final open = loans.where((l) => l['status'] != 'CLOSED').toList();
  num sum(dynamic Function(Json) f) => open.fold<num>(0, (n, l) => n + (toNum(f(l)) ?? 0));
  return (
    count: open.length,
    outstanding: sum((l) => l['outstanding_principal']),
    monthly: sum(loanEmi),
    overdue: sum((l) => l['overdue_amount']),
    overdueCount: open.where((l) => (toNum(l['overdue_count']) ?? 0) > 0).length
  );
}

/// Monthly EMI in rupees, rounded up as lenders do; null when the input isn't valid.
int? calcEmi(dynamic principal, dynamic annualRate, dynamic tenure) {
  final p = toNum(principal), rate = toNum(annualRate), n = toNum(tenure)?.truncate();
  if (p == null || rate == null || n == null || p <= 0 || rate < 0 || n <= 0) return null;
  final r = rate / 1200;
  final emi = r == 0 ? p / n : (p * r * pow(1 + r, n)) / (pow(1 + r, n) - 1);
  return (emi - 1e-9).ceil();
}

typedef Breakdown = ({num emi, num totalInterest, num totalPayable, int instalments});

Breakdown? emiBreakdown(dynamic principal, dynamic annualRate, dynamic tenure, [dynamic override]) {
  final p = toNum(principal), rate = toNum(annualRate);
  final emi = '${override ?? ''}'.isEmpty ? calcEmi(principal, annualRate, tenure) : toNum(override);
  if (emi == null || emi <= 0 || p == null || p <= 0 || rate == null || rate < 0) return null;
  final r = rate / 1200, emiP = (emi * 100).round();
  var bal = (p * 100).round(), interest = 0, k = 0;
  while (bal > 0 && k < 600) {
    final i = (bal * r).round(), pay = bal + i <= emiP ? bal + i : emiP;
    if (pay - i <= 0) return null; // below the month's interest: never repaid
    interest += i;
    bal -= pay - i;
    k++;
  }
  return (emi: emi, totalInterest: interest / 100, totalPayable: p + interest / 100, instalments: k);
}

/// How many EMI dates have already passed.
int emisFallenDue(String? first, dynamic tenure, [DateTime? today]) {
  final f = first == null ? null : DateTime.tryParse(first);
  if (f == null) return 0;
  final now = today ?? DateTime.now(), t = DateTime(now.year, now.month, now.day);
  var count = 0;
  for (var k = 0; k < (toNum(tenure) ?? 0); k++) {
    final last = DateTime(f.year, f.month + k + 1, 0).day;
    if (DateTime(f.year, f.month + k, min(f.day, last)).isAfter(t)) break;
    count++;
  }
  return count;
}

Json? ruleFor(Json? products, String category, String? key) {
  final cat = products?[category];
  return ((cat?[key] ?? cat?['other']) as Map?)?.cast<String, dynamic>();
}

double ltvCap(List tiers, num amount) {
  for (final t in tiers) {
    if (t[0] == null || amount <= t[0]) return (t[1] as num).toDouble();
  }
  return (tiers.last[1] as num).toDouble();
}

/// The largest loan an EMI can repay over the tenure.
num maxLoanForEmi(num emi, num annualRate, num n) {
  final r = annualRate / 1200;
  return r == 0 ? emi * n : emi * (1 - pow(1 + r, -n)) / r;
}

class ProductCheck {
  num? principal;
  final checks = <(bool, String)>[];
  final errors = <String, String>{};
  bool derived = false;
}

/// Checks a loan type's own fields and works out its figures.
ProductCheck evaluateProduct(Json? rule, Json raw, dynamic principal, dynamic rate, num? tenure) {
  final out = ProductCheck()..principal = toNum(principal);
  if (rule == null) return out;
  final vals = <String, dynamic>{};
  for (final f in jsonList(rule['fields'])) {
    final key = '${f['key']}', label = '${f['label']}', v = raw[key];
    if (v == null || '$v'.trim().isEmpty) {
      if (f['required'] == true) out.errors[key] = f['type'] == 'select' ? 'Choose the ${label.toLowerCase()}.' : 'Enter the ${lowerFirst(label)}.';
      continue;
    }
    if (f['type'] == 'select') {
      if (!(f['options'] as List).any((o) => '${o[0]}' == '$v')) {
        out.errors[key] = 'Choose the ${label.toLowerCase()}.';
        continue;
      }
      vals[key] = '$v';
    } else {
      final n = toNum(v);
      if (n == null || n < 0 || n > 1e10) {
        out.errors[key] = 'Enter a valid ${label.toLowerCase()}.';
        continue;
      }
      if (f['type'] == 'number' && n != n.truncate()) {
        out.errors[key] = 'Enter a whole number for the ${label.toLowerCase()}.';
        continue;
      }
      vals[key] = n;
    }
  }
  if (out.errors.isNotEmpty) return out;

  num n(String k) => toNum(vals[k]) ?? 0;
  num r2(num x) => (x * 100).round() / 100;
  int pct(num x) => (x * 100).round();
  void push(bool ok, String text) => out.checks.add((ok, text));
  final p = out.principal ?? 0, has = p > 0, rt = toNum(rate);
  final name = '${rule['name']}'.toLowerCase();
  final ltv = rule['ltv'] as List?;

  switch (rule['funding']) {
    case 'down':
      final price = n('price'), down = n('down_payment');
      if (price <= 0) {
        out.errors['price'] = 'Enter the price.';
      } else if (down >= price) {
        out.errors['down_payment'] = 'The down payment must be less than the price.';
      } else {
        final loan = r2(price - down);
        out.principal = loan;
        out.derived = true;
        if (ltv != null) {
          final cap = ltvCap(ltv, price), ok = loan <= price * cap;
          push(ok, 'Financing ${pct(loan / price)}% of the price${ok ? '' : ' — lenders usually fund up to ${pct(cap)}% (down payment of at least ${inr(price * (1 - cap))})'}');
        }
      }
    case 'property':
      if (!has) break;
      final value = n('property_value');
      if (value <= 0) {
        out.errors['property_value'] = 'Enter the property value.';
        break;
      }
      final cap = ltvCap(ltv!, p), x = p / value;
      push(x <= cap, 'Loan-to-value ${pct(x)}%${x <= cap ? ' — within the ${pct(cap)}% limit' : ' — above the ${pct(cap)}% limit: lenders lend at most ${inr(value * cap)} on this property'}');
    case 'gold':
      final value = n('gold_grams') * n('purity') / 24 * n('gold_rate');
      num best = 0;
      for (final t in ltv!) {
        final num lend = value * (t[1] as num);
        best = max(best, t[0] == null ? lend : min(lend, t[0] as num));
      }
      push(!has || p <= best, 'Gold worth ${inr(value)}: up to ${inr(best)} can be lent (RBI LTV)${!has || p <= best ? '' : ' — this loan is above that'}');
    case 'securities':
      final cap = toNum(rule['ltv_by_type'][vals['security_type']]) ?? 0, best = n('portfolio_value') * cap;
      push(!has || p <= best, 'Up to ${inr(best)} (${pct(cap)}% of the securities)${has && p > best ? ' — this loan is above that' : ''}');
    case 'moratorium':
      if (!has || rt == null) break;
      final m = n('course_months') + n('grace_months');
      if (m > 120) {
        out.errors['course_months'] = 'The course and grace period can be at most 10 years.';
        break;
      }
      final interest = r2(p * rt / 100 * (m / 12));
      if (vals['moratorium_interest'] == 'capitalised') {
        out.principal = r2(p + interest);
        out.derived = true;
        push(true, '${inr(interest)} interest over the $m-month moratorium is added: you repay ${inr(out.principal)}');
      } else {
        push(true, 'Interest of ${inr(m == 0 ? 0 : interest / m)} a month during the $m-month moratorium, then EMIs on ${inr(p)}');
      }
    case 'income':
      if (!has || rt == null || (tenure ?? 0) <= 0 || n('monthly_income') <= 0) break;
      final foir = rule['foir'] as num, room = n('monthly_income') * foir - n('existing_emis');
      final num best = room > 0 ? max(0, maxLoanForEmi(room, rt, tenure!)) : 0;
      push(p <= best, 'At ${pct(foir)}% of income for EMIs you can borrow about ${inr(best)} over $tenure months${p <= best ? '' : ' — this loan is above that'}');
    case 'business':
      if (vals['annual_turnover'] != null) {
        final t = n('annual_turnover'), ok = t >= rule['min_turnover'];
        push(ok, 'Turnover ${inr(t)}${ok ? ' meets' : ' is below'} the usual ${inr(rule['min_turnover'])} minimum');
      }
      if (vals['vintage_years'] != null) {
        final y = n('vintage_years'), ok = y >= rule['min_vintage'];
        push(ok, '$y years in business${ok ? ' meets' : ' is below'} the usual ${rule['min_vintage']}-year minimum');
      }
  }
  final lo = rule['rate'][0] as num, hi = rule['rate'][1] as num;
  if (rt != null && !(rt >= lo && rt <= hi)) push(false, '$rt% is outside the typical $lo%–$hi% for a $name — check your loan agreement');
  return out;
}

/// The type's hard limits on the amount and the tenure.
Map<String, String> limitErrors(Json? rule, num? principal, num? tenure) {
  final e = <String, String>{};
  if (rule == null) return e;
  final name = '${rule['name']}'.toLowerCase(), a = rule['amount'], t = rule['tenure'];
  if (principal != null && !(principal >= a[0] && principal <= a[1])) e['principal'] = 'A $name can be ${inr(a[0])} to ${inr(a[1])}.';
  if (tenure != null && tenure != 0 && !(tenure >= t[0] && tenure <= t[1])) e['tenure'] = 'A $name runs ${t[0]} to ${t[1]} months.';
  return e;
}

/// "6 months to 8 years"
String tenureRange(List r) {
  String t(int m) => m % 12 == 0 && m >= 12 ? plural(m ~/ 12, 'year') : '$m months';
  return '${t(r[0])} to ${t(r[1])}';
}

/// Only the chosen type's own fields, as entered.
Json detailsPayload(Json? rule, Json raw) => {
      for (final f in jsonList(rule?['fields']))
        if ('${raw[f['key']] ?? ''}'.trim().isNotEmpty) '${f['key']}': '${raw[f['key']]}'.replaceAll(',', '').trim(),
    };
