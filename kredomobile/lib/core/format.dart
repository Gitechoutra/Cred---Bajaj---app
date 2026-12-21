/// Display formatting (en-IN). Amounts arrive from the API as 2-decimal strings; numbers here are for display only.
library;

num? toNum(dynamic v) {
  if (v == null) return null;
  if (v is num) return v.isFinite ? v : null;
  final s = v.toString().replaceAll(',', '').trim();
  final n = s.isEmpty ? null : num.tryParse(s);
  return n == null || !n.isFinite ? null : n;
}

/// Indian digit grouping: 1234567.5 → 12,34,567.50
String groupIn(num n, [int decimals = 0]) {
  final s = n.abs().toStringAsFixed(decimals);
  final dot = s.indexOf('.');
  var whole = dot < 0 ? s : s.substring(0, dot);
  final frac = dot < 0 ? '' : s.substring(dot);
  if (whole.length > 3) {
    final last = whole.substring(whole.length - 3);
    final head = whole.substring(0, whole.length - 3).replaceAllMapped(RegExp(r'(\d)(?=(\d\d)+$)'), (m) => '${m[1]},');
    whole = '$head,$last';
  }
  final negative = n < 0 && RegExp(r'[1-9]').hasMatch(s);
  return '${negative ? '-' : ''}$whole$frac';
}

String fmtINR(dynamic v, {int decimals = 2}) {
  final n = toNum(v);
  if (n == null) return '—';
  final g = groupIn(n, decimals);
  return g.startsWith('-') ? '-₹${g.substring(1)}' : '₹$g';
}

/// Whole rupees: ₹12,34,567
String inr(dynamic v) => fmtINR((toNum(v) ?? 0).round(), decimals: 0);

const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec'];
const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
String two(int n) => n.toString().padLeft(2, '0');

DateTime? parseDate(dynamic s) => s == null || '$s'.isEmpty ? null : DateTime.tryParse('$s')?.toLocal();
String isoDay(DateTime d) => '${d.year}-${two(d.month)}-${two(d.day)}';

String fmtDate(dynamic s) {
  final d = s is DateTime ? s : parseDate(s);
  return d == null ? '—' : '${two(d.day)} ${months[d.month - 1]} ${d.year}';
}

String fmtDateTime(dynamic s) {
  final d = s is DateTime ? s : parseDate(s);
  if (d == null) return '—';
  final h = d.hour % 12 == 0 ? 12 : d.hour % 12;
  return '${fmtDate(d)}, ${two(h)}:${two(d.minute)} ${d.hour < 12 ? 'am' : 'pm'}';
}

int? daysUntil(dynamic iso, [DateTime? today]) {
  final a = parseDate(iso);
  if (a == null) return null;
  final t = today ?? DateTime.now();
  return DateTime.utc(a.year, a.month, a.day).difference(DateTime.utc(t.year, t.month, t.day)).inDays;
}

String plural(num n, String word, [String? many]) => '$n ${n == 1 ? word : many ?? '${word}s'}';

/// "Due in 3 days" / "2 days overdue"
String dueLabel(int? d) => d == null ? '' : d < 0 ? '${plural(-d, 'day')} overdue' : d == 0 ? 'Due today' : 'Due in ${plural(d, 'day')}';
String dueText(dynamic iso, [DateTime? today]) => dueLabel(daysUntil(iso, today));

String titleCase(dynamic s) =>
    '${s ?? ''}'.toLowerCase().replaceAll('_', ' ').replaceAllMapped(RegExp(r'\b\w'), (m) => m[0]!.toUpperCase());
String lowerFirst(String s) => s.isEmpty ? s : s[0].toLowerCase() + s.substring(1);

String timeAgo(dynamic s, [DateTime? now]) {
  final d = parseDate(s);
  if (d == null) return '—';
  final sec = (now ?? DateTime.now()).difference(d).inSeconds;
  if (sec < 60) return 'just now';
  if (sec < 3600) return '${sec ~/ 60} min ago';
  if (sec < 86400) return '${sec ~/ 3600} h ago';
  return '${sec ~/ 86400} d ago';
}
