/// Scanner: reads a UPI QR (camera or picture), shows who is being paid, and hands the payment to a UPI app on the phone. Kredo
/// doesn't move UPI money itself (that needs NPCI approval as a UPI app), so it records the hand-off, never a result.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/upi.dart';
import '../ui/kit.dart';
import 'cards.dart' show twoUp;
import 'home.dart' show Avatar;

class ScannerScreen extends StatefulWidget {
  const ScannerScreen({super.key});
  @override
  State<ScannerScreen> createState() => _ScannerScreenState();
}

class _ScannerScreenState extends State<ScannerScreen> with WidgetsBindingObserver {
  final _cam = MobileScannerController(autoStart: false, formats: const [BarcodeFormat.qrCode]);
  StreamSubscription<BarcodeCapture>? _codes;
  String state = 'idle'; // idle | starting | scanning | denied | unavailable
  QrResult? result;
  List<Json>? recent;
  final f = {'vpa': '', 'amount': '', 'note': ''};
  Map<String, String> errors = {};
  String amount = '', amountError = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _codes = _cam.barcodes.listen((c) {
      final text = c.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
      if (text != null && state == 'scanning') found(text);
    });
    loadRecent();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.hidden && state == 'scanning') stop();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _codes?.cancel();
    _cam.dispose();
    super.dispose();
  }

  Future<void> loadRecent() async {
    final r = await auth.api('/scan/payments?limit=6');
    if (mounted) setState(() => recent = jsonList(r.data['payments']));
  }

  Future<void> start() async {
    setState(() {
      result = null;
      state = 'starting';
    });
    try {
      await _cam.start();
      final e = _cam.value.error;
      if (e != null) throw e;
      if (mounted) setState(() => state = 'scanning');
    } on MobileScannerException catch (e) {
      if (mounted) setState(() => state = e.errorCode == MobileScannerErrorCode.permissionDenied ? 'denied' : 'unavailable');
    } catch (_) {
      if (mounted) setState(() => state = 'unavailable');
    }
  }

  Future<void> stop() async {
    if (mounted) setState(() => state = 'idle');
    await _cam.stop();
  }

  void found(String text) {
    stop();
    HapticFeedback.mediumImpact();
    show(classifyQr(text));
  }

  void show(QrResult r) => setState(() {
        result = r;
        amount = amountError = '';
      });

  Future<void> fromPicture() async {
    try {
      final file = await ImagePicker().pickImage(source: ImageSource.gallery);
      if (file == null) return;
      final got = await _cam.analyzeImage(file.path);
      final text = got?.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
      if (!mounted) return;
      text == null ? toast('error', 'No QR code found in that picture.') : found(text);
    } catch (_) {
      toast('error', "That picture couldn't be read. Try another one.");
    }
  }

  void typed() {
    final e = {if (!isValidVpa(f['vpa']!)) 'vpa': 'Enter a UPI ID like name@bank.', if (!isValidUpiAmount(f['amount']!)) 'amount': 'Enter an amount (up to 2 decimals).'};
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    FocusScope.of(context).unfocus();
    if (state == 'scanning') stop();
    show(upiFromId(f['vpa']!, amount: f['amount'], note: f['note']));
  }

  Future<void> pay(QrResult q) async {
    final p = q.payee!;
    if (p.amount == null && !isValidUpiAmount(amount)) return setState(() => amountError = 'Enter a valid amount (up to 2 decimals).');
    final link = buildUpiLink(q, p.amount == null ? amount : null);
    if (link == null) return setState(() => amountError = "Couldn't prepare this payment.");
    try {
      // The phone offers the UPI apps that are installed.
      if (!await launchUrl(Uri.parse(link), mode: LaunchMode.externalApplication)) throw Exception();
    } catch (_) {
      return toast('error', 'No UPI app was found on this phone. Install one (Google Pay, PhonePe, BHIM…) or copy the UPI ID.');
    }
    // Recorded for history only once the UPI app has opened; this never says the payment worked.
    await auth.post('/scan/payments', {'payee_vpa': p.vpa, 'payee_name': p.name, 'merchant_code': p.merchantCode, 'amount': p.amount ?? amount, 'note': p.note});
    loadRecent();
  }

  @override
  Widget build(BuildContext context) => KPage(title: 'Scan & pay', text: 'Scan a UPI QR code and pay with your UPI app.', children: [
        KCard(pad: const EdgeInsets.all(16), child: result == null ? _camera() : _result(result!)),
        _recentCard(),
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(LucideIcons.info, size: 15, color: context.c.subtle),
          const Gap(8),
          const Expanded(child: Muted("Kredo reads the QR and opens your UPI app (Google Pay, PhonePe, BHIM…) to complete the payment. UPI payments inside Kredo would need NPCI approval as a UPI app and aren't enabled.", size: 12)),
        ]),
      ]);

  Widget _camera() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        AspectRatio(
          aspectRatio: 1,
          child: ClipRRect(
            borderRadius: BorderRadius.circular(24),
            child: ColoredBox(
              color: KColors.ink,
              child: Stack(fit: StackFit.expand, children: [
                if (state == 'scanning' || state == 'starting') MobileScanner(controller: _cam, fit: BoxFit.cover, errorBuilder: (_, _) => const SizedBox.shrink()),
                if (state == 'scanning') ...[
                  const _Frame(),
                  Positioned(left: 14, bottom: 14, child: _round('Stop', onTap: stop, child: const Padding(padding: EdgeInsets.symmetric(horizontal: 18), child: T('Stop', w: 600, color: Colors.white)))),
                  Positioned(
                    right: 14,
                    bottom: 14,
                    child: ValueListenableBuilder(
                      valueListenable: _cam,
                      builder: (_, v, _) => v.torchState == TorchState.unavailable
                          ? const SizedBox.shrink()
                          : _round(v.torchState == TorchState.on ? 'Turn torch off' : 'Turn torch on', onTap: _cam.toggleTorch, child: SizedBox(width: 48, child: Icon(v.torchState == TorchState.on ? LucideIcons.zapOff : LucideIcons.zap, size: 20, color: Colors.white))),
                    ),
                  ),
                ] else
                  _message(),
              ]),
            ),
          ),
        ),
        const Gap(12),
        const Muted('Point the camera at a UPI QR code — it scans automatically.', size: 12, align: TextAlign.center),
        const Gap(12),
        KButton('Upload QR image', kind: 'secondary', icon: LucideIcons.imageUp, full: true, onTap: fromPicture),
        const Gap(18),
        Divider(height: 1, color: context.c.line),
        const Gap(16),
        const T('Or pay to a UPI ID', w: 600),
        const Gap(12),
        KField(label: 'UPI ID', placeholder: 'name@bank', keyboard: TextInputType.emailAddress, maxLength: 120, value: f['vpa']!, error: errors['vpa'], onChanged: (v) => _set('vpa', v.trim())),
        const Gap(12),
        twoUp(MoneyField(label: 'Amount', placeholder: '0', value: f['amount']!, error: errors['amount'], onChanged: (v) => _set('amount', v.replaceAll(',', ''))), KField(label: 'Note', optional: true, maxLength: 60, value: f['note']!, onChanged: (v) => _set('note', v))),
        const Gap(14),
        KButton('Review payment', kind: 'secondary', full: true, onTap: typed),
      ]);

  void _set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });

  Widget _round(String label, {required VoidCallback onTap, required Widget child}) => Semantics(
        button: true,
        label: label,
        excludeSemantics: true,
        child: Material(
          color: const Color(0x99000000),
          shape: const StadiumBorder(side: BorderSide(color: Color(0x33FFFFFF))),
          clipBehavior: Clip.antiAlias,
          child: InkWell(onTap: onTap, child: SizedBox(height: 48, child: Center(widthFactor: 1, child: child))),
        ),
      );

  Widget _message() {
    final m = {
      'idle': ('Ready to scan', 'Start the camera, or upload a photo of the QR code.'),
      'starting': ('Starting camera…', 'Allow camera access when your phone asks.'),
      'denied': ('Camera permission denied', "Allow the camera for Kredo in your phone's settings, or upload a QR image."),
      'unavailable': ('No camera available', "This phone couldn't open its camera. Upload a QR image instead."),
    }[state]!;
    final bad = state == 'denied' || state == 'unavailable';
    return ColoredBox(
      color: KColors.ink,
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          Icon(bad ? LucideIcons.cameraOff : LucideIcons.scanLine, size: 38, color: bad ? Colors.white54 : KColors.mint400),
          const Gap(12),
          T(m.$1, w: 600, color: Colors.white, align: TextAlign.center),
          const Gap(4),
          T(m.$2, size: 12, color: Colors.white60, align: TextAlign.center, h: 1.4),
          if (state != 'starting') ...[const Gap(16), KButton('Start camera', small: true, onTap: start)],
        ]),
      ),
    );
  }

  Widget _result(QrResult q) {
    final c = context.c;
    void again() {
      final typed = q.manual;
      setState(() => result = null);
      if (!typed) start();
    }

    if (q.kind == QrKind.upi) {
      final p = q.payee!;
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(color: c.surface2, border: Border.all(color: c.line), borderRadius: BorderRadius.circular(24)),
          child: Column(children: [
            Avatar(p.name ?? p.vpa, size: 64),
            const Gap(14),
            const Muted('Paying', size: 12),
            T(p.name ?? (q.manual ? 'UPI ID' : 'Unnamed payee'), size: 18, w: 700, align: TextAlign.center),
            T(p.vpa, size: 13, mono: true, color: c.muted, align: TextAlign.center),
            const Gap(8),
            Wrap(spacing: 8, runSpacing: 6, alignment: WrapAlignment.center, children: [if (p.merchantCode != null) const Pill('Merchant', tone: 'success'), if (p.name == null) Pill(q.manual ? 'Check the name in your UPI app' : 'No name in QR', tone: 'warning')]),
            const Gap(16),
            if (p.amount != null) T(fmtINR(p.amount), size: 30, w: 800)
            else MoneyField(label: 'Amount', placeholder: '0', autofocus: true, value: amount, error: amountError, onChanged: (v) => setState(() {
              amount = v.replaceAll(',', '');
              amountError = '';
            })),
            if (p.amount != null && amountError.isNotEmpty) T(amountError, size: 12, color: c.dangerFg),
            if (p.note != null) Padding(padding: const EdgeInsets.only(top: 10), child: Muted('Note: ${p.note}', size: 12)),
          ]),
        ),
        const Gap(14),
        const Note(tone: 'warn', icon: LucideIcons.shieldCheck, text: 'Check the payee name and UPI ID before paying. Your UPI app asks for your UPI PIN — never share it, and never scan a QR to receive money.'),
        const Gap(14),
        KButton('Pay with UPI app', icon: LucideIcons.smartphone, large: true, full: true, onTap: () => pay(q)),
        const Gap(8),
        KButton('Copy UPI ID', kind: 'secondary', icon: LucideIcons.copy, full: true, onTap: () => copyText(p.vpa, 'UPI ID copied.')),
        KButton(q.manual ? 'Pay someone else' : 'Scan another code', kind: 'ghost', icon: LucideIcons.scanLine, full: true, onTap: again),
      ]);
    }
    Widget text(String s) => Container(
        padding: const EdgeInsets.all(12), decoration: BoxDecoration(color: c.surface, border: Border.all(color: c.line), borderRadius: BorderRadius.circular(12)), child: SelectableText(s, style: kText(size: 13, mono: true, color: c.fg)));
    Widget title(IconData i, String s) => Row(children: [Icon(i, size: 17, color: c.accent), const Gap(8), Expanded(child: T(s, w: 700))]);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ...switch (q.kind) {
        QrKind.invalidUpi => [
            const Icon(LucideIcons.triangleAlert, size: 40, color: KColors.warning),
            const Gap(10),
            const T('Not a valid UPI payment code', w: 700, align: TextAlign.center),
            Muted("${q.reason} Don't pay using this code.", align: TextAlign.center),
          ],
        QrKind.url => [
            title(LucideIcons.link2, 'This QR contains a link'),
            const Gap(10),
            text(q.raw),
            const Gap(12),
            const Note(tone: 'warn', text: 'Only open links you trust. Kredo never asks for your MPIN, OTP or card details on other sites.'),
            const Gap(12),
            KButton('Open ${q.host}', kind: 'secondary', trailing: LucideIcons.externalLink, full: true, onTap: () => launchUrl(Uri.parse(q.raw), mode: LaunchMode.externalApplication)),
          ],
        _ => [
            title(LucideIcons.circleCheck, 'QR scanned'),
            const Gap(10),
            text(q.raw.isEmpty ? '(empty)' : q.raw),
            const Gap(8),
            const Muted("This isn't a UPI payment code.", size: 12),
            const Gap(10),
            KButton('Copy text', kind: 'secondary', small: true, icon: LucideIcons.copy, onTap: () => copyText(q.raw)),
          ],
      },
      const Gap(18),
      KButton('Scan again', icon: LucideIcons.scanLine, full: true, onTap: again),
    ]);
  }

  Widget _recentCard() => KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Heading('Recent payees', size: 16),
          const Gap(4),
          if (recent == null) const Bone(56)
          else if (recent!.isEmpty) const Muted('Payees you scan will appear here.')
          else Lined([for (final r in recent!) LineItem(title: '${r['payee_name'] ?? r['payee_vpa']}', sub: '${r['payee_vpa']}', mono: true, trailing: AmountBlock(r['amount'] == null ? '—' : fmtINR(r['amount']), fmtDateTime(r['created_at'])))]),
        ]),
      );
}

/// The aiming square, with a line that sweeps while scanning.
class _Frame extends StatefulWidget {
  const _Frame();
  @override
  State<_Frame> createState() => _FrameState();
}

class _FrameState extends State<_Frame> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this, duration: const Duration(milliseconds: 1200))..repeat(reverse: true);
  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => IgnorePointer(child: RepaintBoundary(child: CustomPaint(painter: _FramePainter(CurvedAnimation(parent: _a, curve: Curves.easeInOut), context.calm))));
}

class _FramePainter extends CustomPainter {
  final Animation<double> t;
  final bool still;
  _FramePainter(this.t, this.still) : super(repaint: t);
  @override
  void paint(Canvas canvas, Size size) {
    final r = Rect.fromCenter(center: size.center(Offset.zero), width: size.width * 0.72, height: size.height * 0.72), box = RRect.fromRectAndRadius(r, const Radius.circular(18));
    canvas.drawPath(Path.combine(PathOperation.difference, Path()..addRect(Offset.zero & size), Path()..addRRect(box)), Paint()..color = const Color(0x800A0F0D));
    final edge = Paint()
      ..color = KColors.mint500
      ..style = PaintingStyle.stroke
      ..strokeWidth = 4;
    // Corners only: the outline seen through four corner windows.
    canvas.save();
    final corners = Path();
    for (final o in [r.topLeft, r.topRight, r.bottomLeft, r.bottomRight]) {
      corners.addRect(Rect.fromCenter(center: o, width: 80, height: 80));
    }
    canvas.clipPath(corners);
    canvas.drawRRect(box, edge);
    canvas.restore();
    final y = r.top + r.height * (still ? 0.5 : 0.06 + t.value * 0.88);
    canvas.drawLine(Offset(r.left + 12, y), Offset(r.right - 12, y), Paint()
      ..strokeWidth = 2
      ..shader = const LinearGradient(colors: [Color(0x0000F5B8), KColors.mint400, Color(0x0000F5B8)]).createShader(Rect.fromLTWH(r.left, y - 1, r.width, 2)));
  }

  @override
  bool shouldRepaint(_FramePainter old) => old.still != still;
}
