// The same cases as the website's unit tests (frontend/src/app/utils/*.test.js), so both behave alike.
import 'package:flutter_test/flutter_test.dart';
import 'package:kredo/core/bills.dart';
import 'package:kredo/core/format.dart';
import 'package:kredo/core/loans.dart';
import 'package:kredo/core/upi.dart';
import 'package:kredo/core/validation.dart';

Json f(String key, String label, String type, {bool required = false, List? options, List? requiredIf, num? over}) =>
    {'key': key, 'label': label, 'type': type, 'required': required, 'options': ?options, 'required_if': ?requiredIf, 'required_over': ?over};

final Json rent = {
  'code': 'RENT', 'min_amount': 500, 'max_amount': 1000000,
  'fields': [
    f('landlord_name', "Landlord's name", 'name', required: true),
    f('payee_type', 'Pay to', 'select', required: true, options: [['UPI', 'UPI ID'], ['BANK', 'Bank account']]),
    f('payee_upi', 'UPI ID', 'upi', requiredIf: ['payee_type', 'UPI']),
    f('payee_account', 'Bank account number', 'bank_account', requiredIf: ['payee_type', 'BANK']),
    f('payee_ifsc', 'IFSC', 'ifsc', requiredIf: ['payee_type', 'BANK']),
    f('landlord_pan', "Landlord's PAN", 'pan', over: 50000),
    f('due_day', 'Rent due on (day of month)', 'day', required: true),
  ],
};
final Json elec = {
  'code': 'ELECTRICITY', 'min_amount': 1, 'max_amount': 500000,
  'fields': [f('state', 'State', 'state', required: true), f('biller', 'Electricity board', 'biller', required: true), f('account', 'Account number', 'account', required: true)],
};
final Json msedcl = {'code': 'ELECTRICITY:MSEDCL', 'account_label': 'Consumer number', 'account_pattern': r'\d{12}', 'account_hint': '12 digits'};

final Json bike = {'name': 'Two-Wheeler Loan', 'funding': 'down', 'amount': [10000, 2500000], 'tenure': [6, 60], 'rate': [9, 28], 'ltv': [[null, 0.95]],
  'fields': [f('price', 'On-road price', 'money', required: true), f('down_payment', 'Down payment', 'money')]};
final Json home = {'name': 'Home Loan', 'funding': 'property', 'amount': [100000, 100000000], 'tenure': [12, 360], 'rate': [7.5, 12],
  'ltv': [[3000000, 0.9], [7500000, 0.8], [null, 0.75]], 'fields': [f('property_value', 'Property value', 'money', required: true)]};
final Json gold = {'name': 'Gold Loan', 'funding': 'gold', 'amount': [1000, 20000000], 'tenure': [3, 48], 'rate': [8.5, 26], 'ltv': [[250000, 0.85], [500000, 0.8], [null, 0.75]],
  'fields': [f('gold_grams', 'Gold weight (grams)', 'decimal', required: true), f('purity', 'Purity', 'select', required: true, options: [['22', '22 carat'], ['24', '24 carat'], ['18', '18 carat']]), f('gold_rate', 'Gold rate', 'money', required: true)]};
final Json edu = {'name': 'Education Loan', 'funding': 'moratorium', 'amount': [50000, 20000000], 'tenure': [12, 180], 'rate': [8, 16],
  'fields': [f('course_months', 'Course length (months)', 'number', required: true), f('grace_months', 'Grace period', 'select', required: true, options: [['6', '6'], ['12', '12'], ['0', 'None']]),
    f('moratorium_interest', 'Interest during the course', 'select', required: true, options: [['capitalised', 'Added'], ['paid', 'Paid']])]};
final Json personal = {'name': 'Personal Loan', 'funding': 'income', 'amount': [5000, 5000000], 'tenure': [3, 96], 'rate': [9.99, 24], 'foir': 0.5,
  'fields': [f('monthly_income', 'Net monthly income', 'money'), f('existing_emis', 'Other EMIs you pay', 'money')]};

void main() {
  test('money is grouped the Indian way', () {
    expect(fmtINR('1234567.5'), '₹12,34,567.50');
    expect(fmtINR('-250'), '-₹250.00');
    expect(fmtINR(null), '—');
    expect(inr(99.5), '₹100');
    expect(inr(100000), '₹1,00,000');
  });

  test('bill input is tidied like the server does', () {
    expect(normalizeField('mobile', '+91 98765 43210'), '9876543210');
    expect(normalizeField('vehicle', 'mh 12-ab 1234'), 'MH12AB1234');
    expect(normalizeField('upi', ' RK@OKHDFC '), 'rk@okhdfc');
  });

  test('bill fields are checked by type', () {
    expect(validateField(f('m', 'Mobile number', 'mobile', required: true), '12345'), contains('10-digit'));
    for (final v in ['KA01MX4321', '22BH1234AA']) {
      expect(validateField(f('v', 'Vehicle', 'vehicle', required: true), v), '');
    }
    expect(validateField(f('i', 'IFSC', 'ifsc', required: true), 'HDFC0001234'), '');
    expect(validateField(f('a', 'Account', 'account', required: true), '1234', biller: msedcl), matches('consumer number.*12 digits'));
    expect(validateField(f('a', 'Account', 'account', required: true), '123456789012', biller: msedcl), '');
  });

  test('E-Challan needs a vehicle number; the challan number is optional', () {
    final c = {'code': 'ECHALLAN', 'fields': [f('biller', 'Traffic authority', 'biller', required: true), f('vehicle_number', 'Vehicle registration number', 'vehicle', required: true), f('challan_number', 'Challan number', 'ref')]};
    expect(validateForm(c, {'biller': 'X'}), {'vehicle_number': 'Enter the vehicle registration number.'});
    expect(validateForm(c, {'biller': 'X', 'vehicle_number': 'BIKE123'}).keys, ['vehicle_number']);
    expect(validateForm(c, {'biller': 'X', 'vehicle_number': 'ka 05 hx 4321'}), isEmpty);
    expect(detailsFrom(c, {'biller': 'X', 'vehicle_number': 'ka 05 hx 4321', 'challan_number': ''}), {'vehicle_number': 'KA05HX4321'});
  });

  test('payee fields follow the chosen method, and PAN is needed above ₹50,000', () {
    final upi = {'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc', 'due_day': '5'};
    expect(fieldVisible(jsonList(rent['fields'])[3], upi), false);
    expect(validateForm(rent, upi, amount: 20000), isEmpty);
    expect(validateForm(rent, upi, amount: 60000).keys, contains('landlord_pan'));
    expect(validateForm(rent, {...upi, 'payee_type': 'BANK'}).keys, contains('payee_account'));
    expect(detailsFrom(rent, {...upi, 'payee_account': '123'}), {'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc', 'due_day': 5});
    expect(validateForm(elec, {'state': 'Maharashtra', 'account': '123456789012'}, biller: msedcl).keys, ['biller']);
  });

  test('bill amounts respect the limits and the fetched bill', () {
    expect(validateBillAmount('', elec), contains('Enter'));
    expect(validateBillAmount('10.555', elec), contains('2 decimals'));
    expect(validateBillAmount('600000', elec), contains('between'));
    expect(validateBillAmount('100', elec, {'amount': '1450.00', 'partial_allowed': false}), contains('full amount'));
    expect(validateBillAmount('1450', elec, {'amount': '1450.00', 'partial_allowed': false}), '');
    expect(validateBillAmount('500', elec, {'amount': '25400.00', 'partial_allowed': true, 'min_amount': '1270.00'}), contains('at least'));
  });

  test('due dates in words', () {
    final today = DateTime(2026, 12, 3);
    expect(dueText('2026-12-01', today), '2 days overdue');
    expect(dueText('2026-12-03', today), 'Due today');
    expect(dueText('2026-12-04', today), 'Due in 1 day');
    expect(dueLabel(null), '');
  });

  test('EMIs match bank calculators and the server', () {
    expect(calcEmi(500000, 10.5, 60), 10747);
    expect(calcEmi(100000, 12, 12), 8885);
    expect(calcEmi('25,00,000', '8.5', 240), 21696);
    expect(calcEmi(60000, 0, 12), 5000);
    for (final bad in [(0, 10, 12), (1000, -1, 12), (1000, 10, 0), ('abc', 10, 12)]) {
      expect(calcEmi(bad.$1, bad.$2, bad.$3), isNull);
    }
    final b = emiBreakdown(100000, 12, 12)!;
    expect((b.emi, b.instalments), (8885, 12));
    expect(b.totalInterest, closeTo(6618.4, 0.5));
    expect(b.totalPayable, closeTo(100000 + b.totalInterest, 0.01));
    expect(emiBreakdown(100000, 12, 12, 500), isNull);
  });

  test('EMIs fallen due, statuses and totals', () {
    final today = DateTime(2026, 3, 20);
    expect(emisFallenDue('2026-01-10', 12, today), 3);
    expect(emisFallenDue('2026-03-25', 12, today), 0);
    expect(emisFallenDue('2025-01-31', 6, today), 6);
    final d = DateTime(2026, 10, 27);
    String st(String? due, [String s = 'ACTIVE']) => emiStatus({'next_due_date': due, 'status': s}, d).$1;
    expect([st('2026-11-05', 'OVERDUE'), st('2026-10-20'), st('2026-10-27'), st('2026-10-30'), st('2026-11-05'), st(null)], ['Overdue', 'Overdue', 'Due today', 'Due soon', 'Upcoming', 'No date']);
    expect(loanName({'nickname': 'Bike', 'product_name': 'X'}), 'Bike');
    expect(loanName({'product_name': 'X'}), 'X');
    Json t([Json x = const {}]) => {'status': 'ACTIVE', 'outstanding_principal': '1000.00', 'emi_amount': '100.00', 'next_due_amount': '90.00', 'overdue_count': 0, 'overdue_amount': '0.00', ...x};
    expect(loanTotals([t(), t({'overdue_count': 2, 'overdue_amount': '180.00'}), t({'status': 'CLOSED'})]), (count: 2, outstanding: 2000, monthly: 180, overdue: 180, overdueCount: 1));
  });

  test("each loan type's own rules", () {
    final r = evaluateProduct(bike, {'price': '1,20,000', 'down_payment': '20000'}, '', 12, 24);
    expect((r.principal, r.derived, r.checks.first), (100000, true, (true, 'Financing 83% of the price')));
    expect(evaluateProduct(bike, {'price': '50000', 'down_payment': '60000'}, null, null, null).errors['down_payment'], contains('less than the price'));
    expect(evaluateProduct(bike, {}, null, null, null).errors['price'], 'Enter the on-road price.');
    expect(evaluateProduct(home, {'property_value': '50,00,000'}, 4000000, 8.5, 240).checks.first.$1, true);
    final over = evaluateProduct(home, {'property_value': '3000000'}, 2800000, 8.5, 240).checks.first;
    expect((over.$1, over.$2.contains(inr(2700000))), (false, true));
    expect(evaluateProduct(gold, {'gold_grams': '40', 'purity': '22', 'gold_rate': '7200'}, 220000, 10, 12).checks.first, (true, 'Gold worth ₹2,64,000: up to ₹2,24,400 can be lent (RBI LTV)'));
    expect(evaluateProduct(gold, {'gold_grams': 'x', 'purity': '21'}, null, null, null).errors.keys, unorderedEquals(['gold_grams', 'gold_rate', 'purity']));
    final d = {'course_months': '24', 'grace_months': '12', 'moratorium_interest': 'capitalised'};
    expect(evaluateProduct(edu, d, 1000000, 10, 120).principal, 1300000);
    expect(evaluateProduct(edu, {...d, 'moratorium_interest': 'paid'}, 1000000, 10, 120).principal, 1000000);
    expect(evaluateProduct(personal, {'monthly_income': '100000'}, 500000, 12, 36).checks.map((c) => c.$1), [true]);
    final tight = evaluateProduct(personal, {'monthly_income': '20000', 'existing_emis': '8000'}, 500000, 30, 36).checks;
    expect(tight.map((c) => c.$1), [false, false]);
    expect(tight[1].$2, contains('outside the typical 9.99%–24%'));
  });

  test('loan limits and what is sent', () {
    expect(limitErrors(personal, 300000, 240)['tenure'], 'A personal loan runs 3 to 96 months.');
    expect(limitErrors(home, 4000000, 240), isEmpty);
    expect(limitErrors(bike, 5000, 24)['principal'], contains('₹10,000 to ₹25,00,000'));
    expect(tenureRange([12, 360]), '1 year to 30 years');
    expect(tenureRange([3, 96]), '3 months to 8 years');
    final p = {'LOAN': {'home': home, 'other': personal}};
    expect((ruleFor(p, 'LOAN', 'home')?['name'], ruleFor(p, 'LOAN', 'x')?['name'], ruleFor(null, 'LOAN', 'home')), ('Home Loan', 'Personal Loan', null));
    expect(detailsPayload(bike, {'price': '1,20,000', 'down_payment': '', 'junk': '1'}), {'price': '120000'});
  });

  test('UPI codes', () {
    final p = classifyQr('upi://pay?pa=merchant.shop@okaxis&pn=Sri%20Ganesh%20Stores&mc=5411&tn=Order%2042&am=250.50&cu=INR').payee!;
    expect((p.vpa, p.name, p.amount, p.merchantCode), ('merchant.shop@okaxis', 'Sri Ganesh Stores', '250.50', '5411'));
    final open = classifyQr('upi://pay?pa=asha@ybl&pn=Asha');
    expect(open.payee!.amount, isNull);
    expect(buildUpiLink(open, '99.5'), 'upi://pay?pa=asha@ybl&pn=Asha&am=99.50&cu=INR');
    const signed = 'upi://pay?pa=mstore@icici&pn=M&am=10.00&cu=INR&sign=ABC123';
    expect(buildUpiLink(classifyQr(signed), '50'), signed);
    for (final bad in ['pay?pa=not-a-vpa', 'pay?pa=asha@okhdfc&am=-5', 'pay?pa=asha@okhdfc&am=1e5', 'pay?pa=asha@okhdfc&cu=USD', 'mandate?pa=asha@okhdfc']) {
      expect(classifyQr('upi://$bad').kind, QrKind.invalidUpi, reason: bad);
    }
    expect(classifyQr('upi://pay?pa=asha@okhdfc&pn=%3Cscript%3EBad').payee!.name, 'scriptBad');
    final u = classifyQr('https://example.com/x');
    expect((u.kind, u.raw, u.host), (QrKind.url, 'https://example.com/x', 'example.com'));
    expect(classifyQr('javascript:alert(1)').kind, QrKind.text);
    expect(buildUpiLink(classifyQr('upi://pay?pa=asha@okhdfc'), 'abc'), isNull);
    final m = upiFromId(' asha@okaxis ', amount: '120.5', note: 'Lunch & tea');
    expect((m.kind, m.manual, m.payee!.vpa, m.payee!.amount, m.payee!.note), (QrKind.upi, true, 'asha@okaxis', '120.50', 'Lunch & tea'));
    for (final v in ['', 'asha', 'asha@', 'a@b', 'x@ok&am=1', 'x@ok?pn=y']) {
      expect(upiFromId(v, amount: '1').kind, QrKind.invalidUpi, reason: v);
    }
  });

  test('sign-up and card rules mirror the server', () {
    for (final ok in [validateMobile('9876543210'), validateMobile('+91 98765 43210'), validateMpin('4826'), validateEmail('a@b.co'), validatePassword('secret123'), validateOtp('048213'), validateIdentifier('ab 1234-5678', r'AB\d{8}', 'Reference number'), validateIdentifier('4321', r'\d{4}', 'Last 4')]) {
      expect(ok, '');
    }
    for (final bad in [validateMobile('5876543210'), validateMpin('1111'), validateMpin('1234'), validateMpin('48261'), validateEmail('nope'), validatePassword('short1'), validatePassword('onlyletters'), validatePassword('12345678'), validatePassword('a1' * 65), validatePassword(''), validateOtp('04821'), validateOtp('0482130'), validateOtp('abcdef'), validateIdentifier('AB1', r'AB\d{8}', 'Ref'), validateIdentifier('4111111111111111', r'\d{4}', 'Last 4')]) {
      expect(bad, isNot(''));
    }
    expect(newIdempotencyKey(), matches(r'^[0-9a-f-]{36}$'));
    expect(newIdempotencyKey(), isNot(newIdempotencyKey()));
  });
}
