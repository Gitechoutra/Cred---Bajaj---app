/// Pieces that talk to the server and are used on more than one screen.
library;

import 'dart:convert' show utf8;

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/biometric.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import 'kit.dart';
import 'parts.dart';

// ── Files ──
String _mime(String name) => name.endsWith('.pdf')
    ? 'application/pdf'
    : name.endsWith('.csv')
        ? 'text/csv'
        : name.endsWith('.xlsx')
            ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            : 'application/octet-stream';

/// Downloads a file from the server and lets the customer choose where to keep it.
Future<bool> saveFromServer(String path, String name, {String? saved}) async {
  final r = await auth.file(path);
  final bytes = r.bytes;
  if (!r.result.ok || bytes == null) {
    toast('error', r.result.message);
    return false;
  }
  try {
    final where = await FilePicker.saveFile(fileName: name, bytes: bytes, mimeType: _mime(name));
    if (where != null) toast('success', saved ?? '$name saved.');
    return where != null;
  } catch (_) {
    toast('error', "The file couldn't be saved on this phone.");
    return false;
  }
}

/// Saves text (a schedule made on the phone, say) as a file.
Future<void> saveText(String text, String name) async {
  try {
    final where = await FilePicker.saveFile(fileName: name, bytes: utf8.encode(text), mimeType: _mime(name));
    if (where != null) toast('success', '$name saved.');
  } catch (_) {
    toast('error', "The file couldn't be saved on this phone.");
  }
}

/// A button that downloads a file, showing progress on itself.
class DownloadButton extends StatefulWidget {
  final String path, name, label;
  final IconData icon;
  final bool small, full, enabled;
  final String kind;
  const DownloadButton({super.key, required this.path, required this.name, required this.label, this.icon = LucideIcons.fileDown, this.small = false, this.full = false, this.enabled = true, this.kind = 'secondary'});

  /// A transaction's PDF receipt. `id` is the transactions API id (bill-… / transfer-…).
  factory DownloadButton.receipt(String id, dynamic name, {bool full = false}) =>
      DownloadButton(path: '/transactions/$id/receipt', name: 'kredo-${name ?? id}.pdf', label: 'Download receipt', full: full);
  @override
  State<DownloadButton> createState() => _DownloadButtonState();
}

class _DownloadButtonState extends State<DownloadButton> {
  bool busy = false;
  @override
  Widget build(BuildContext context) => KButton(widget.label, kind: widget.kind, icon: widget.icon, small: widget.small, full: widget.full, loading: busy, onTap: !widget.enabled ? null : () async {
        setState(() => busy = true);
        await saveFromServer(widget.path, widget.name);
        if (mounted) setState(() => busy = false);
      });
}

/// One Download button for the transaction history: a sheet offers Excel or CSV of exactly what the list shows (same filters).
class ExportButton extends StatefulWidget {
  final String query;
  final int count;
  final bool filtered;
  const ExportButton({super.key, required this.query, required this.count, this.filtered = false});
  @override
  State<ExportButton> createState() => _ExportButtonState();
}

class _ExportButtonState extends State<ExportButton> {
  static const _formats = [
    ('xlsx', 'Excel (.xlsx)', 'Formatted report with dates and ₹\u00a0amounts', LucideIcons.fileSpreadsheet),
    ('csv', 'CSV (.csv)', 'Plain data for Excel, Google Sheets or any app', LucideIcons.fileText),
  ];
  bool busy = false;

  Future<void> _pick() async {
    final n = widget.count;
    final what = '$n transaction${n == 1 ? '' : 's'}';
    final fmt = await showSheet<String>(context,
        title: 'Download transactions',
        subtitle: '$what · ${widget.filtered ? "matching what's shown" : 'your full history'}',
        builder: (sheet) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (final (key, label, text, icon) in _formats)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: LineItem(key: ValueKey('export-$key'), leading: IconTile(icon, size: 42), title: label, sub: text, onTap: () => Navigator.pop(sheet, key)),
                ),
            ]));
    if (fmt == null || !mounted) return;
    setState(() => busy = true);
    final day = DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30)).toIso8601String().substring(0, 10);
    await saveFromServer('/transactions/export?format=$fmt${widget.query.isEmpty ? '' : '&${widget.query}'}', 'kredo-transactions-$day.$fmt',
        saved: '${fmt == 'xlsx' ? 'Excel' : 'CSV'} file saved with $what.');
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) => KButton('Download',
      kind: 'secondary', small: true, icon: LucideIcons.download, trailing: LucideIcons.chevronDown, loading: busy, onTap: widget.count > 0 ? _pick : null);
}

// ── Money lines ──
/// What a payment costs, line by line, exactly as the server priced it. Lines that don't apply are left out; the fee never is.
class FeeLines extends StatelessWidget {
  final Json q;
  final String amountLabel, feeLabel, totalLabel;
  const FeeLines(this.q, {super.key, this.amountLabel = 'Amount', this.feeLabel = 'Platform fee', this.totalLabel = 'Total'});
  @override
  Widget build(BuildContext context) {
    bool some(dynamic v) => (toNum(v) ?? 0) > 0;
    final pct = q['tax_percent'];
    return Column(children: [
      KRow(amountLabel, fmtINR(q['amount'])),
      KRow(feeLabel, fmtINR(q['fee'])),
      if (some(q['provider_charge'])) KRow('Payment provider charge', fmtINR(q['provider_charge'])),
      if (some(q['tax'])) KRow(some(pct) ? 'Tax on fee (${trimNum(pct)}%)' : 'Tax on fee', fmtINR(q['tax'])),
      if (some(q['discount'])) KRow('Discount', T('− ${fmtINR(q['discount'])}', w: 600, color: context.c.successFg)),
      Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Divider(height: 1, color: context.c.primary.withValues(alpha: 0.25))),
      KRow(totalLabel, T(fmtINR(q['total']), size: 18, w: 700), strong: true),
    ]);
  }
}

/// "18.00" → "18", "2.50" → "2.5"
String trimNum(dynamic v) {
  final n = toNum(v) ?? 0;
  return n == n.roundToDouble() ? n.toStringAsFixed(0) : '${n.toDouble()}';
}

/// The tinted box around a review or a receipt.
class DetailBox extends StatelessWidget {
  final List<Widget> children;
  final bool accent;
  const DetailBox(this.children, {super.key, this.accent = false});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(color: accent ? c.accentSoft : c.surface2, border: Border.all(color: accent ? c.primary.withValues(alpha: 0.3) : c.line), borderRadius: BorderRadius.circular(16)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
    );
  }
}

/// Coupon and reward points on the review step. `onChange` prices it again on the server and gives back an error, or ''.
class SavingsBox extends StatefulWidget {
  final Json? rewards;
  final bool busy;
  final Future<String> Function(String offerCode, bool usePoints) onChange;
  const SavingsBox({super.key, required this.rewards, required this.busy, required this.onChange});
  @override
  State<SavingsBox> createState() => _SavingsBoxState();
}

class _SavingsBoxState extends State<SavingsBox> {
  List<Json>? offers;
  String code = '', error = '';
  @override
  void initState() {
    super.initState();
    auth.api('/offers').then((r) => mounted ? setState(() => offers = r.ok ? jsonList(r.data['offers']).where((o) => o['code'] != null).toList() : []) : null);
  }

  int get used => (toNum(widget.rewards?['points_used']) ?? 0).toInt();
  Future<void> change({String? offer, bool? points}) async {
    setState(() => error = '');
    final e = await widget.onChange(offer ?? '${widget.rewards?['offer_code'] ?? ''}', points ?? used > 0);
    if (mounted) setState(() => error = e);
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.rewards, c = context.c;
    if (r == null || offers == null) return const SizedBox.shrink();
    final applied = r['offer_code'], points = used > 0 ? used : (toNum(r['points_available']) ?? 0);
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(border: Border.all(color: c.line), borderRadius: BorderRadius.circular(16)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [Icon(LucideIcons.badgePercent, size: 16, color: c.accent), const Gap(8), const T('Offers & Kredo Coins', w: 600)]),
        const Gap(12),
        if (applied != null && '$applied'.isNotEmpty)
          Container(
            padding: const EdgeInsets.fromLTRB(12, 6, 4, 6),
            decoration: BoxDecoration(color: c.successSoft, borderRadius: BorderRadius.circular(12), border: Border.all(color: c.primary.withValues(alpha: 0.3))),
            child: Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Mixed([B('$applied', mono: true), ' · ${r['offer_title'] ?? ''}'], color: c.fg),
                  if ((toNum(r['bonus_points']) ?? 0) > 0) Muted('+${r['bonus_points']} Kredo Coins once the bill is paid', size: 12),
                ]),
              ),
              KButton('Remove', kind: 'ghost', small: true, onTap: widget.busy ? null : () => change(offer: '')),
            ]),
          )
        else ...[
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: KField(value: code, placeholder: 'Coupon code', semantics: 'Coupon code', upper: true, mono: true, maxLength: 20, allow: RegExp(r'\S'), action: TextInputAction.done, onChanged: (v) => setState(() {
              code = v;
              error = '';
            }))),
            const Gap(8),
            KButton('Apply', kind: 'secondary', onTap: code.isEmpty || widget.busy ? null : () => change(offer: code)),
          ]),
          if (offers!.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Wrap(spacing: 8, runSpacing: 8, children: [
                for (final o in offers!.take(4))
                  Chipper('${o['code']}', dashed: true, onTap: widget.busy ? null : () {
                    setState(() => code = '${o['code']}');
                    change(offer: code);
                  }),
              ]),
            ),
        ],
        if (error.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: T(error, size: 13, color: c.dangerFg)),
        if (points > 0)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: KCheck(
              value: used > 0,
              onChanged: widget.busy ? null : (v) => change(points: v),
              child: T('Use ${groupIn(points)} Kredo Coins — ${fmtINR(used > 0 ? r['points_value'] : r['points_available_value'])} off the fee', h: 1.35),
            ),
          ),
      ]),
    );
  }
}

/// A small round choice.
class Chipper extends StatelessWidget {
  final String text;
  final VoidCallback? onTap;
  final bool on, dashed;
  final IconData? icon;
  const Chipper(this.text, {super.key, this.onTap, this.on = false, this.dashed = false, this.icon});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return Semantics(
      button: true,
      selected: on,
      child: Material(
        color: on ? c.accentSoft : c.surface,
        shape: StadiumBorder(side: BorderSide(color: on || dashed ? c.primary : c.lineStrong)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Container(
            constraints: const BoxConstraints(minHeight: 40),
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              if (icon != null) ...[Icon(icon, size: 16, color: c.accent), const Gap(8)],
              Flexible(child: T(text, w: 600, size: 13, mono: dashed, color: on || dashed ? c.accent : c.fg, max: 1)),
            ]),
          ),
        ),
      ),
    );
  }
}

/// One of a set of choices, with a tick on the chosen one.
class ChoiceTile extends StatelessWidget {
  final bool on;
  final VoidCallback? onTap;
  final Widget leading;
  final String title;
  final String? sub;
  const ChoiceTile({super.key, required this.on, required this.onTap, required this.leading, required this.title, this.sub});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Semantics(
        inMutuallyExclusiveGroup: true,
        checked: on,
        child: Material(
          color: on ? c.accentSoft : c.surface,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: BorderSide(color: on ? c.primary : c.line, width: on ? 1.4 : 1)),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(children: [
                leading,
                const Gap(12),
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(title, w: 600, max: 1), if (sub != null) Muted(sub!, size: 12, max: 2)])),
                if (on) Icon(LucideIcons.circleCheck, size: 20, color: c.primary),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// A line of the activity feed or the transaction list.
class MoneyRow extends StatelessWidget {
  final Json t;
  const MoneyRow(this.t, {super.key});
  @override
  Widget build(BuildContext context) {
    final icon = {'BILL': LucideIcons.receiptText, 'TRANSFER': LucideIcons.arrowLeftRight, 'UPI': LucideIcons.scanLine, 'LOAN': LucideIcons.landmark}[t['kind']] ?? LucideIcons.receiptText;
    final amount = t['total'] ?? t['amount'], href = t['href'] as String?;
    return LineItem(
      leading: IconTile(icon, emoji: t['emoji'] as String?),
      title: '${t['title']}',
      sub: '${t['subtitle'] ?? ''}',
      below: Align(alignment: Alignment.centerLeft, child: Pill('${t['status_label']}', tone: '${t['tone']}')),
      trailing: AmountBlock(amount == null ? '—' : fmtINR(amount), fmtDateTime(t['created_at'] ?? t['at'])),
      arrow: href != null,
      onTap: href == null ? null : () => context.push(href),
    );
  }
}

// ── Fingerprint setup ──
/// Success is shown only after the server has verified this phone's key, never on the tap.
class BiometricSetup extends StatefulWidget {
  final bool enabled;
  final String? blocked; // why it can't be turned on yet
  final VoidCallback onEnabled;
  const BiometricSetup({super.key, required this.enabled, this.blocked, required this.onEnabled});
  @override
  State<BiometricSetup> createState() => _BiometricSetupState();
}

class _BiometricSetupState extends State<BiometricSetup> {
  bool? supported;
  bool busy = false, here = true;
  (String, String)? msg;

  @override
  void initState() {
    super.initState();
    Future.wait([Biometric.available(), Biometric.hasKey()]).then((v) => mounted
        ? setState(() {
            supported = v[0];
            here = v[1];
          })
        : null);
  }

  Future<void> enable() async {
    setState(() {
      busy = true;
      msg = null;
    });
    void end((String, String) m) {
      if (mounted) {
        setState(() {
          busy = false;
          msg = m;
        });
      }
    }

    final opt = await auth.post('/security/webauthn/register/options');
    if (!opt.ok) return end(('error', opt.message));
    Json credential;
    try {
      credential = await Biometric.create((opt.data['options'] as Map).cast<String, dynamic>());
    } on BiometricException catch (e) {
      return end(('warn', e.cancelled ? 'Biometric setup was cancelled. You can try again, or keep using your MPIN.' : "This phone couldn't complete biometric setup. Your MPIN still protects your account."));
    }
    final r = await auth.post('/security/webauthn/register/verify', {'credential': credential, 'label': 'Kredo app (Android)'});
    if (!r.ok) return end(('error', r.message));
    here = true;
    end(('success', 'Biometric unlock is on for this phone.'));
    widget.onEnabled();
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Row(children: [IconTile(LucideIcons.fingerprintPattern, size: 48), Gap(12), IconTile(LucideIcons.scanFace, size: 48)]),
        const Gap(14),
        const Heading('Enable biometrics'),
        const Gap(4),
        const Muted('Unlock with your fingerprint or face instead of typing the MPIN. The check happens on your phone — we never receive or store fingerprint or face data.'),
        const Gap(16),
        if (widget.enabled && here)
          const Note(tone: 'success', text: 'Biometric unlock is on for this phone.')
        else if (widget.blocked != null)
          T(widget.blocked!, color: context.c.subtle)
        else if (supported == false)
          const Note(text: "This phone has no fingerprint or face unlock set up. Add one in your phone's settings, or keep using your MPIN.")
        else
          KButton(widget.enabled ? 'Enable on this phone' : 'Enable biometrics', icon: LucideIcons.fingerprintPattern, kind: 'secondary', loading: busy, onTap: supported == null ? null : enable),
        if (msg != null && msg!.$1 != 'success') Padding(padding: const EdgeInsets.only(top: 12), child: Note(tone: msg!.$1, text: msg!.$2)),
      ]);
}

// ── Linking a card ──
/// Choose the bank → the last 4 digits → a code to the registered mobile → linked.
class CardLinker extends StatefulWidget {
  final ValueChanged<Json> onLinked;
  const CardLinker({super.key, required this.onLinked});
  @override
  State<CardLinker> createState() => _CardLinkerState();
}

class _CardLinkerState extends State<CardLinker> with Cooldown {
  Json? data, provider, attempt;
  String loadErr = '', query = '', error = '', otp = '';
  Map<String, String> values = {}, errors = {};
  bool busy = false;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() => loadErr = '');
    final r = await auth.api('/cards/providers');
    if (mounted) setState(() => r.ok ? data = r.data : loadErr = r.message);
  }

  Future<void> start() async {
    if (busy) return;
    final errs = <String, String>{};
    for (final s in jsonList(provider!['required_identifiers'])) {
      final m = validateIdentifier(values[s['key']] ?? '', '${s['pattern'] ?? '.+'}', '${s['label']}');
      if (m.isNotEmpty) errs['${s['key']}'] = m;
    }
    setState(() => errors = errs);
    if (errs.isNotEmpty) return;
    setState(() {
      busy = true;
      error = '';
    });
    final r = await auth.post('/cards/link/start', {'provider_code': provider!['code'], 'identifiers': values});
    if (!mounted) return;
    setState(() {
      busy = false;
      if (r.ok) {
        attempt = r.data;
        otp = '';
      } else if (r.code == 'VALIDATION_ERROR' && r.errors.isNotEmpty) {
        errors = r.errors;
      } else {
        error = r.message;
      }
    });
    if (r.ok) startCooldown(r.data['resend_after'] ?? 30);
    if (r.code == 'OTP_COOLDOWN') startCooldown(r.data['retry_after'] ?? 30);
  }

  Future<void> verify([String? code]) async {
    if (busy) return;
    final v = code ?? otp, m = validateOtp(v);
    if (m.isNotEmpty) return setState(() => errors = {'otp': m});
    setState(() {
      busy = true;
      error = '';
      errors = {};
    });
    final r = await auth.post('/cards/link/verify', {'attempt_id': attempt!['attempt_id'], 'otp': v});
    if (!mounted) return;
    if (r.ok) return widget.onLinked((r.data['card'] as Map).cast<String, dynamic>());
    setState(() {
      busy = false;
      otp = '';
      if (r.code == 'OTP_INVALID') {
        errors = {'otp': 'Incorrect OTP. ${plural(toNum(r.data['attempts_remaining']) ?? 0, 'attempt')} left.'};
      } else {
        error = r.message;
        if (['LINK_ATTEMPTS_EXCEEDED', 'OTP_EXPIRED', 'LINK_NOT_ACTIVE'].contains(r.code)) attempt = null;
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    if (loadErr.isNotEmpty) return LoadError(loadErr, load);
    if (data == null) return const Bones(4, 64);
    Widget col(List<Widget> xs) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final (i, w) in xs.indexed) Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 16), child: w)]);

    if (attempt != null) {
      final a = attempt!, p = (a['provider'] as Map).cast<String, dynamic>(), masked = '${a['masked_number']}';
      return col([
        _Selected(p, extra: 'Card $masked'),
        Note(
          icon: LucideIcons.shieldCheck,
          child: Mixed([
            'We sent a 6-digit OTP to your registered mobile ', B('${a['destination']}'), ' to link your ${p['short_name']} card ending ', B(masked.substring(masked.length - 4)),
            '. This confirms your mobile number. Your bank isn\'t contacted, so the card shows as "not confirmed" until you pay with it.',
          ]),
        ),
        if (a['dev_console_otp'] == true) DevCode(a, what: 'OTP', sent: 'no SMS was sent'),
        if (error.isNotEmpty) Note(tone: 'error', text: error),
        FieldShell(
          label: 'Enter OTP',
          error: errors['otp'],
          child: OtpInput(value: otp, enabled: !busy, error: errors['otp'] != null, label: 'OTP to link your card', onComplete: verify, onChanged: (v) => setState(() {
            otp = v;
            errors = {};
          })),
        ),
        ButtonPair(
          KButton('Change card', kind: 'secondary', full: true, onTap: busy ? null : () => setState(() {
            attempt = null;
            error = '';
          })),
          KButton('Verify and link', full: true, loading: busy, onTap: otp.length != 6 ? null : verify),
        ),
        Row(children: [const Muted("Didn't get it? "), cooldown > 0 ? Muted('Resend in ${cooldown}s') : KButton('Resend OTP', kind: 'link', onTap: busy ? null : start)]),
      ]);
    }

    if (provider != null) {
      final otpOk = data!['otp_available'] == true;
      return col([
        Align(alignment: Alignment.centerLeft, child: KButton('Choose a different bank', kind: 'link', icon: LucideIcons.arrowLeft, onTap: () => setState(() => provider = null))),
        _Selected(provider!),
        for (final s in jsonList(provider!['required_identifiers']))
          KField(
            key: ValueKey(s['key']),
            label: '${s['label']}',
            hint: s['hint'] as String?,
            error: errors[s['key']],
            value: values[s['key']] ?? '',
            placeholder: s['key'] == 'last4' ? '••••' : null,
            keyboard: TextInputType.number,
            autofocus: true,
            allow: s['key'] == 'last4' ? RegExp(r'\d') : null,
            maxLength: s['key'] == 'last4' ? 4 : 40,
            onSubmit: start,
            onChanged: (v) => setState(() {
              values['${s['key']}'] = v;
              errors = {};
              error = '';
            }),
          ),
        if (!otpOk) const Note(tone: 'error', text: "OTP verification isn't available right now: no SMS provider is configured."),
        if (error.isNotEmpty) Note(tone: 'error', text: error),
        KButton(cooldown > 0 ? 'Send OTP in ${cooldown}s' : 'Send OTP', full: true, loading: busy, onTap: !otpOk || cooldown > 0 ? null : start),
      ]);
    }

    final all = jsonList(data!['providers']);
    if (all.isEmpty) return const Empty(title: 'No card providers available', text: 'The card provider list is empty. Please try again later.');
    final q = query.trim().toLowerCase();
    final shown = all.where((p) => '${p['name']} ${p['short_name']} ${p['card_product_name'] ?? ''}'.toLowerCase().contains(q)).toList();
    Widget group(String title, List<Json> ps) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Eyebrow(title),
          const Gap(10),
          for (final p in ps)
            Opacity(
              opacity: p['status'] == 'ACTIVE' ? 1 : 0.6,
              child: ChoiceTile(
                on: false,
                leading: BankLogo(p, size: 38),
                title: '${p['short_name']}',
                sub: p['card_product_name'] as String? ?? (p['status'] == 'ACTIVE' ? null : 'Coming soon'),
                onTap: p['status'] != 'ACTIVE' ? null : () => setState(() {
                  provider = p;
                  values = {};
                  errors = {};
                  error = '';
                }),
              ),
            ),
        ]);
    final popular = shown.where((p) => p['is_popular'] == true).toList(), others = shown.where((p) => p['is_popular'] != true).toList();
    return col([
      SearchField(value: query, placeholder: 'Search banks and card providers', onChanged: (v) => setState(() => query = v)),
      if (popular.isNotEmpty) group('Popular', popular),
      if (others.isNotEmpty) group('All banks', others),
      if (shown.isEmpty) Muted('No bank matches “$query”.'),
    ]);
  }
}

class _Selected extends StatelessWidget {
  final Json p;
  final String? extra;
  const _Selected(this.p, {this.extra});
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: context.c.accentSoft, border: Border.all(color: context.c.primary.withValues(alpha: 0.4)), borderRadius: BorderRadius.circular(16)),
        child: Row(children: [
          BankLogo(p),
          const Gap(12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${p['name']}', w: 700, max: 1), Muted('${p['card_product_name'] ?? 'Credit card'}${extra == null ? '' : ' · $extra'}', max: 1)])),
          Icon(LucideIcons.circleCheck, size: 20, color: context.c.primary),
        ]),
      );
}
