/// Checks shown while typing. The server checks everything again. Each returns an error, or '' when valid.
library;

import 'dart:math';

String validateMobile(String v) {
  final d = v.replaceAll(RegExp(r'[\s-]'), '').replaceFirst(RegExp(r'^\+?91(?=\d{10}$)'), '');
  return RegExp(r'^[6-9]\d{9}$').hasMatch(d) ? '' : 'Enter a valid 10-digit Indian mobile number.';
}

String validateOtp(String v) => RegExp(r'^\d{6}$').hasMatch(v) ? '' : 'Enter the 6-digit code.';

String validatePassword(String s) {
  if (s.isEmpty) return 'Password is required.';
  if (s.length < 8) return 'Use at least 8 characters.';
  if (s.length > 128) return 'Use at most 128 characters.';
  return RegExp('[A-Za-z]').hasMatch(s) && RegExp(r'\d').hasMatch(s) ? '' : 'Use at least one letter and one number.';
}

String validateName(String v) {
  final s = v.trim();
  if (s.isEmpty) return 'Full name is required.';
  return RegExp(r"^[A-Za-z][A-Za-z .'-]{1,99}$").hasMatch(s) ? '' : 'Use letters, spaces, dots, apostrophes or hyphens only.';
}

String validateEmail(String v) {
  final s = v.trim();
  if (s.isEmpty) return 'Email address is required.';
  return RegExp(r'^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$').hasMatch(s) && s.length <= 254
      ? ''
      : 'Enter a valid email address.';
}

String validateMpin(String s) {
  if (!RegExp(r'^\d{4}$').hasMatch(s)) return 'MPIN must be exactly 4 digits.';
  if (s.split('').toSet().length == 1 || '0123456789'.contains(s) || '9876543210'.contains(s)) {
    return 'Choose a less predictable MPIN (no repeated or sequential digits).';
  }
  return '';
}

String validateIdentifier(String v, String pattern, String label) {
  final s = v.replaceAll(RegExp(r'[\s-]'), '').toUpperCase();
  if (s.isEmpty) return '$label is required.';
  try {
    return RegExp('^(?:$pattern)\$').hasMatch(s) && s.length <= 40 ? '' : 'Enter a valid ${label.toLowerCase()}.';
  } on FormatException {
    return '';
  }
}

final _random = Random.secure();

/// One key per payment attempt, so a repeated tap can never pay twice.
String newIdempotencyKey() {
  final h = List.generate(32, (_) => _random.nextInt(16).toRadixString(16)).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}

/// Errors worth showing: the empty ones are dropped.
Map<String, String> onlyErrors(Map<String, String> e) => {
      for (final x in e.entries)
        if (x.value.isNotEmpty) x.key: x.value
    };
