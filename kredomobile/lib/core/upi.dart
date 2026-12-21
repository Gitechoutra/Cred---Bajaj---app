/// UPI QR reading (NPCI "upi://pay" links), and safe sorting of anything else a QR code might hold.
library;

final _vpa = RegExp(r'^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z][a-zA-Z0-9]{1,63}$');
final _amount = RegExp(r'^\d{1,7}(\.\d{1,2})?$');

String _clean(String? v, [int max = 100]) {
  final s = (v ?? '').replaceAll(RegExp(r'[\u0000-\u001f\u007f<>]'), '').replaceAll(RegExp(r'\s+'), ' ').trim();
  return s.length > max ? s.substring(0, max) : s;
}

class Payee {
  final String vpa;
  final String? name, amount, note, merchantCode, txnRef;
  const Payee({required this.vpa, this.name, this.amount, this.note, this.merchantCode, this.txnRef});
}

enum QrKind { upi, url, text, invalidUpi }

class QrResult {
  final QrKind kind;
  final String raw; // the code's own text, or the link to open
  final Payee? payee;
  final String host, reason;
  final bool manual;
  const QrResult(this.kind, {this.raw = '', this.payee, this.host = '', this.reason = '', this.manual = false});
}

String _decode(String s) {
  try {
    return Uri.decodeQueryComponent(s);
  } catch (_) {
    return s;
  }
}

/// Query values, without failing on stray % signs (Uri.queryParameters throws on them).
Map<String, String> _query(String text) {
  final i = text.indexOf('?');
  final out = <String, String>{};
  if (i < 0) return out;
  for (final part in text.substring(i + 1).split('#').first.split('&')) {
    final eq = part.indexOf('=');
    if (eq > 0) out.putIfAbsent(_decode(part.substring(0, eq)), () => _decode(part.substring(eq + 1)));
  }
  return out;
}

QrResult classifyQr(String? input) {
  final text = (input ?? '').trim();
  if (text.isEmpty) return const QrResult(QrKind.text);
  QrResult bad(String why) => QrResult(QrKind.invalidUpi, reason: why);
  if (text.toLowerCase().startsWith('upi://')) {
    final path = text.substring(6).split(RegExp(r'[?#]')).first.replaceAll('/', '').toLowerCase();
    if (path != 'pay') return bad('This UPI code is not a payment request.');
    final p = _query(text);
    final vpa = (p['pa'] ?? '').trim();
    if (!_vpa.hasMatch(vpa)) return bad('The UPI ID in this code is invalid.');
    final am = (p['am'] ?? '').trim();
    if (am.isNotEmpty && !isValidUpiAmount(am)) return bad('The amount in this code is invalid.');
    final cu = p['cu'] ?? '';
    if (cu.isNotEmpty && cu.toUpperCase() != 'INR') return bad('Only INR payments are supported.');
    String? opt(String k, int max) {
      final s = _clean(p[k], max);
      return s.isEmpty ? null : s;
    }

    return QrResult(QrKind.upi,
        raw: text,
        payee: Payee(vpa: vpa, name: opt('pn', 80), amount: am.isEmpty ? null : am, note: opt('tn', 80), merchantCode: opt('mc', 10), txnRef: opt('tr', 40)));
  }
  if (RegExp('^https?://', caseSensitive: false).hasMatch(text)) {
    final u = Uri.tryParse(text);
    if (u != null && u.host.isNotEmpty) return QrResult(QrKind.url, raw: text, host: u.hasPort ? '${u.host}:${u.port}' : u.host);
  }
  return QrResult(QrKind.text, raw: text.length > 500 ? text.substring(0, 500) : text);
}

/// The link handed to the UPI app. Signed merchant codes pass through unchanged; an amount is added only when there was none.
String? buildUpiLink(QrResult q, String? amount) {
  if (q.kind != QrKind.upi) return null;
  if (q.payee!.amount != null || amount == null || amount.isEmpty) return q.raw;
  if (!isValidUpiAmount(amount)) return null;
  final cu = RegExp('[?&]cu=', caseSensitive: false).hasMatch(q.raw) ? '' : '&cu=INR';
  return '${q.raw}${q.raw.contains('?') ? '&' : '?'}am=${double.parse(amount.trim()).toStringAsFixed(2)}$cu';
}

bool isValidVpa(String v) => _vpa.hasMatch(v.trim());
bool isValidUpiAmount(String v) => _amount.hasMatch(v.trim()) && double.parse(v.trim()) > 0;

/// A UPI ID typed by hand. Who owns it is shown by the UPI app before paying.
QrResult upiFromId(String vpa, {String? amount, String? note}) {
  if (!isValidVpa(vpa)) return const QrResult(QrKind.invalidUpi, reason: 'Enter a UPI ID like name@bank.');
  final n = _clean(note, 80);
  final q = [
    'pa=${vpa.trim()}',
    if (amount != null && amount.isNotEmpty) 'am=${double.parse(amount).toStringAsFixed(2)}',
    'cu=INR',
    if (n.isNotEmpty) 'tn=${Uri.encodeComponent(n)}',
  ];
  final r = classifyQr('upi://pay?${q.join('&')}');
  return QrResult(r.kind, raw: r.raw, payee: r.payee, reason: r.reason, manual: true);
}
