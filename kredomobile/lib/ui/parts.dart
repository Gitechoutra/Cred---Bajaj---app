/// Larger pieces with their own drawing or gestures: the logo, PIN pad, code boxes, pay slider, bank cards, status marks.
library;

import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/physics.dart';
import 'package:flutter/services.dart';

import '../core/api.dart';
import '../core/bills.dart' show Json;
import '../core/format.dart';
import '../core/validation.dart';
import 'kit.dart';

// ── Logo ──
class LogoMark extends StatelessWidget {
  final double size;
  const LogoMark({super.key, this.size = 34});
  @override
  Widget build(BuildContext context) => CustomPaint(size: Size.square(size), painter: const _LogoPainter(1));
}

class _LogoPainter extends CustomPainter {
  final double t; // how much is drawn, 0–1
  const _LogoPainter(this.t);
  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 64);
    canvas.drawRRect(RRect.fromLTRBR(0, 0, 64, 64, const Radius.circular(16)), Paint()..color = KColors.ink);
    final pen = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 7
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    final a = min(1.0, t * 2), b = max(0.0, t * 2 - 1);
    if (a > 0) {
      canvas.drawLine(
        const Offset(22, 14),
        Offset(22, 14 + 36 * a),
        pen..shader = const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [KColors.mint400, Color(0xFF009170)]).createShader(const Rect.fromLTWH(0, 0, 64, 64)),
      );
    }
    if (b > 0) {
      final m =
          (Path()
                ..moveTo(44, 14)
                ..lineTo(29, 31)
                ..lineTo(44, 50))
              .computeMetrics()
              .first;
      canvas.drawPath(
        m.extractPath(0, m.length * b),
        pen
          ..shader = null
          ..color = KColors.mint500,
      );
    }
  }

  @override
  bool shouldRepaint(_LogoPainter old) => old.t != t;
}

/// The mark drawing itself while the app gets ready.
class LogoLoader extends StatefulWidget {
  const LogoLoader({super.key});
  @override
  State<LogoLoader> createState() => _LogoLoaderState();
}

class _LogoLoaderState extends State<LogoLoader> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this, duration: const Duration(milliseconds: 1100))..repeat(reverse: true);
  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Kredo is loading',
    child: context.calm
        ? const LogoMark(size: 72)
        : AnimatedBuilder(
            animation: _a,
            builder: (_, _) => CustomPaint(size: const Size.square(72), painter: _LogoPainter(Curves.easeInOut.transform(_a.value))),
          ),
  );
}

class Logo extends StatelessWidget {
  final double size;
  const Logo({super.key, this.size = 34});
  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Kredo',
    excludeSemantics: true,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        LogoMark(size: size),
        const Gap(10),
        Text.rich(
          TextSpan(
            text: 'Kred',
            children: [
              TextSpan(
                text: 'o',
                style: TextStyle(color: context.c.primary),
              ),
            ],
          ),
          style: kText(size: size * 0.58, w: 800, color: context.c.fg, spacing: -0.4),
        ),
      ],
    ),
  );
}

// ── PIN pad ──
/// Masked 4-digit MPIN entry. The digits live only in memory while they are typed.
class PinPad extends StatelessWidget {
  final String value, label;
  final ValueChanged<String> onChanged;
  final ValueChanged<String> onComplete;
  final bool enabled;
  final int shake; // goes up by one for each wrong entry
  final VoidCallback? onBiometric;
  static const length = 4;
  const PinPad({super.key, required this.value, required this.onChanged, required this.onComplete, this.enabled = true, this.shake = 0, this.onBiometric, this.label = 'MPIN'});

  void _press(String d) {
    if (!enabled || value.length >= length) return;
    HapticFeedback.selectionClick();
    final next = value + d;
    onChanged(next);
    if (next.length == length) onComplete(next);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c;
    Widget key(Widget child, VoidCallback? tap, {String? label, bool plain = false}) => Semantics(
      button: true,
      label: label,
      child: Material(
        color: plain ? Colors.transparent : c.surface2,
        shape: CircleBorder(side: plain ? BorderSide.none : BorderSide(color: c.line)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: enabled ? tap : null,
          child: SizedBox.square(dimension: 68, child: Center(child: child)),
        ),
      ),
    );
    Widget digit(String d) => key(T(d, size: 24, w: 600), () => _press(d));
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Semantics(
          label: '$label: ${value.length} of $length digits entered',
          liveRegion: true,
          child: Shake(
            count: shake,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                for (var i = 0; i < length; i++)
                  AnimatedContainer(
                    duration: const Duration(milliseconds: 140),
                    margin: const EdgeInsets.symmetric(horizontal: 9),
                    width: 15,
                    height: 15,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: i < value.length ? c.primary : Colors.transparent,
                      border: Border.all(width: 2, color: i < value.length ? c.primary : c.lineStrong),
                    ),
                  ),
              ],
            ),
          ),
        ),
        const Gap(26),
        for (final row in const [
          ['1', '2', '3'],
          ['4', '5', '6'],
          ['7', '8', '9'],
        ])
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [for (final d in row) Padding(padding: const EdgeInsets.symmetric(horizontal: 11), child: digit(d))],
            ),
          ),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 11),
              child: onBiometric == null ? const SizedBox.square(dimension: 68) : key(Icon(LucideIcons.fingerprintPattern, size: 30, color: c.primary), onBiometric, label: 'Unlock with fingerprint', plain: true),
            ),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 11), child: digit('0')),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 11),
              child: key(Icon(LucideIcons.delete, size: 25, color: c.muted), value.isEmpty ? null : () => onChanged(value.substring(0, value.length - 1)), label: 'Delete digit', plain: true),
            ),
          ],
        ),
      ],
    );
  }
}

/// Shakes its child sideways each time `count` goes up.
class Shake extends StatelessWidget {
  final int count;
  final Widget child;
  const Shake({super.key, required this.count, required this.child});
  @override
  Widget build(BuildContext context) => count == 0 || context.calm
      ? child
      : TweenAnimationBuilder<double>(
          key: ValueKey(count),
          tween: Tween(begin: 0, end: 1),
          duration: const Duration(milliseconds: 380),
          builder: (_, t, child) => Transform.translate(offset: Offset(sin(t * pi * 5) * 9 * (1 - t), 0), child: child),
          child: child,
        );
}

/// Asks for the MPIN before money moves. `onSubmit` returns an error to ask again, or null when it worked.
Future<bool> askMpin(BuildContext context, {String title = 'Enter your MPIN', String? subtitle, String note = 'This approves the payment.', required Future<String?> Function(String mpin) onSubmit}) async {
  final busy = ValueNotifier(false);
  return await showSheet<bool>(context, title: title, subtitle: subtitle, busy: busy, builder: (_) => _MpinAsk(note, onSubmit, busy)) == true;
}

class _MpinAsk extends StatefulWidget {
  final String note;
  final Future<String?> Function(String) onSubmit;
  final ValueNotifier<bool> busy;
  const _MpinAsk(this.note, this.onSubmit, this.busy);
  @override
  State<_MpinAsk> createState() => _MpinAskState();
}

class _MpinAskState extends State<_MpinAsk> {
  String pin = '', error = '';
  bool busy = false;
  int shake = 0;
  Future<void> submit(String v) async {
    setState(() {
      busy = widget.busy.value = true;
      error = '';
    });
    final e = await widget.onSubmit(v);
    widget.busy.value = false;
    if (!mounted) return;
    if (e == null || e.isEmpty) return Navigator.pop(context, true);
    setState(() {
      busy = false;
      pin = '';
      error = e;
      shake++;
    });
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      PinPad(
        value: pin,
        enabled: !busy,
        shake: shake,
        onChanged: (v) => setState(() {
          pin = v;
          if (v.isNotEmpty) error = '';
        }),
        onComplete: submit,
      ),
      const Gap(14),
      ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 44),
        child: Center(
          child: busy
              ? const Loading(label: 'Checking')
              : error.isNotEmpty
              ? Semantics(
                  liveRegion: true,
                  child: T(error, w: 500, color: context.c.dangerFg, align: TextAlign.center),
                )
              : Muted(widget.note),
        ),
      ),
    ],
  );
}

/// Create or change the MPIN: (current →) new → confirm → save.
class MpinCreator extends StatefulWidget {
  final bool change;
  final VoidCallback onSaved;
  const MpinCreator({super.key, this.change = false, required this.onSaved});
  @override
  State<MpinCreator> createState() => _MpinCreatorState();
}

class _MpinCreatorState extends State<MpinCreator> {
  late String phase = widget.change ? 'current' : 'new';
  String current = '', first = '', value = '', error = '';
  int shake = 0;
  bool busy = false;

  void fail(String m, [String? back]) => setState(() {
    error = m;
    shake++;
    value = '';
    if (back != null) phase = back;
  });

  Future<void> complete(String v) async {
    if (phase == 'current') {
      return setState(() {
        current = v;
        value = '';
        phase = 'new';
      });
    }
    if (phase == 'new') {
      final m = validateMpin(v);
      if (m.isNotEmpty) return fail(m);
      return setState(() {
        first = v;
        value = error = '';
        phase = 'confirm';
      });
    }
    if (v != first) {
      first = '';
      return fail("The MPINs didn't match. Please create it again.", 'new');
    }
    setState(() => busy = true);
    final r = await auth.post('/security/mpin', {'new_mpin': first, 'confirm_mpin': v, if (widget.change) 'current_mpin': current});
    if (!mounted) return;
    first = current = '';
    setState(() => busy = false);
    if (!r.ok) return fail(r.errors['current_mpin'] ?? r.errors['new_mpin'] ?? r.message, widget.change ? 'current' : 'new');
    setState(() => value = '');
    widget.onSaved();
  }

  @override
  Widget build(BuildContext context) {
    final title = {'current': 'Enter your current MPIN', 'new': widget.change ? 'Choose a new MPIN' : 'Create your MPIN', 'confirm': 'Confirm your MPIN'}[phase]!;
    return Column(
      children: [
        Semantics(liveRegion: true, child: T(title, size: 16, w: 600, align: TextAlign.center)),
        const Gap(4),
        Muted(
          phase == 'confirm'
              ? 'Enter the same 4 digits again.'
              : phase == 'current'
              ? 'Then choose a new one.'
              : '4 digits. Avoid repeated or sequential numbers like 1111 or 1234.',
          align: TextAlign.center,
        ),
        const Gap(22),
        PinPad(
          value: value,
          label: title,
          enabled: !busy,
          shake: shake,
          onChanged: (v) => setState(() {
            value = v;
            if (v.isNotEmpty) error = '';
          }),
          onComplete: complete,
        ),
        if (busy) const Loading(label: 'Saving'),
        if (error.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 14),
            child: Note(tone: 'error', text: error),
          ),
        if (phase == 'confirm' && !busy)
          KButton(
            'Start over',
            kind: 'link',
            onTap: () => setState(() {
              phase = 'new';
              first = value = '';
            }),
          ),
      ],
    );
  }
}

// ── One-time codes ──
/// Boxes for a one-time code over one hidden field, so typing, paste and SMS autofill all work.
class OtpInput extends StatefulWidget {
  final String value, label;
  final ValueChanged<String> onChanged;
  final ValueChanged<String>? onComplete;
  final int length;
  final bool enabled, error;
  const OtpInput({super.key, required this.value, required this.onChanged, this.onComplete, this.length = 6, this.enabled = true, this.error = false, this.label = 'One-time code'});
  @override
  State<OtpInput> createState() => _OtpInputState();
}

class _OtpInputState extends State<OtpInput> {
  late final _text = TextEditingController(text: widget.value);
  final _focus = FocusNode();
  int shakes = 0;

  @override
  void initState() {
    super.initState();
    _focus.addListener(() => setState(() {}));
  }

  @override
  void didUpdateWidget(OtpInput old) {
    super.didUpdateWidget(old);
    if (widget.value != _text.text) _text.text = widget.value;
    if (widget.error && !old.error) shakes++;
    if (widget.enabled && !old.enabled) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _focus.requestFocus() : null);
  }

  @override
  void dispose() {
    _text.dispose();
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, v = widget.value;
    return Shake(
      count: shakes,
      child: SizedBox(
        height: 58,
        child: Stack(
          children: [
            ExcludeSemantics(
              child: Row(
                children: [
                  for (var i = 0; i < widget.length; i++) ...[
                    if (i > 0) const Gap(8),
                    Expanded(
                      child: AnimatedContainer(
                        duration: const Duration(milliseconds: 140),
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: c.surface,
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(
                            width: _focus.hasFocus && i == v.length ? 1.8 : 1,
                            color: widget.error
                                ? KColors.danger
                                : i < v.length || (_focus.hasFocus && i == v.length)
                                ? c.primary
                                : c.lineStrong,
                          ),
                        ),
                        child: T(i < v.length ? v[i] : '', size: 21, w: 700),
                      ),
                    ),
                  ],
                ],
              ),
            ),
            Positioned.fill(
              child: Semantics(
                label: widget.label,
                child: TextField(
                  controller: _text,
                  focusNode: _focus,
                  autofocus: true,
                  enabled: widget.enabled,
                  showCursor: false,
                  enableInteractiveSelection: true,
                  keyboardType: TextInputType.number,
                  autofillHints: const [AutofillHints.oneTimeCode],
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(widget.length)],
                  style: const TextStyle(color: Colors.transparent, fontSize: 1),
                  decoration: const InputDecoration(border: InputBorder.none, contentPadding: EdgeInsets.symmetric(vertical: 28)),
                  onChanged: (t) {
                    widget.onChanged(t);
                    if (t.length == widget.length) widget.onComplete?.call(t);
                  },
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The note shown while the server runs without a real SMS or email provider.
class DevCode extends StatelessWidget {
  final Json? data;
  final String what, sent;
  const DevCode(this.data, {super.key, this.what = 'code', this.sent = 'no email was sent'});
  @override
  Widget build(BuildContext context) => data?['dev_console_otp'] != true
      ? const SizedBox.shrink()
      : Padding(
          padding: const EdgeInsets.only(top: 14),
          child: Note(
            tone: 'warn',
            icon: LucideIcons.flaskConical,
            title: 'Development mode — $sent',
            child: Mixed(data?['dev_otp'] != null ? ['Your $what is ', B('${data!['dev_otp']}', mono: true), '.'] : ["Check the server's log for the $what."]),
          ),
        );
}

// ── Pay slider ──
/// Slide or tap to go on to the MPIN. Nothing is charged by the gesture itself.
class SlideToPay extends StatefulWidget {
  final String label;
  final VoidCallback? onConfirm;
  final bool loading;
  const SlideToPay({super.key, required this.label, required this.onConfirm, this.loading = false});
  @override
  State<SlideToPay> createState() => _SlideToPayState();
}

class _SlideToPayState extends State<SlideToPay> with SingleTickerProviderStateMixin {
  static const thumb = 54.0, pad = 5.0;
  late final _x = AnimationController.unbounded(vsync: this);
  @override
  void dispose() {
    _x.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, off = widget.onConfirm == null || widget.loading;
    return LayoutBuilder(
      builder: (context, box) {
        final room = box.maxWidth - thumb - pad * 2;
        void release() {
          final done = _x.value > room * 0.8;
          _x.animateWith(SpringSimulation(const SpringDescription(mass: 1, stiffness: 420, damping: 36), _x.value, 0, 0));
          if (done) {
            HapticFeedback.mediumImpact();
            widget.onConfirm!();
          }
        }

        return Semantics(
          button: true,
          enabled: !off,
          label: widget.label,
          excludeSemantics: true,
          onTap: off ? null : widget.onConfirm,
          child: Opacity(
            opacity: off && !widget.loading ? 0.6 : 1,
            child: GestureDetector(
              onTap: off ? null : widget.onConfirm,
              onHorizontalDragStart: off ? null : (_) => _x.stop(),
              onHorizontalDragUpdate: off ? null : (d) => _x.value = (_x.value + d.delta.dx).clamp(0, room),
              onHorizontalDragEnd: off ? null : (_) => release(),
              onHorizontalDragCancel: off ? null : release,
              child: AnimatedBuilder(
                animation: _x,
                builder: (_, _) {
                  final x = _x.value.clamp(0.0, room);
                  return Container(
                    height: 64,
                    clipBehavior: Clip.antiAlias,
                    decoration: BoxDecoration(
                      color: c.surface2,
                      border: Border.all(color: c.line),
                      borderRadius: BorderRadius.circular(20),
                    ),
                    child: Stack(
                      children: [
                        Positioned(
                          left: 0,
                          top: 0,
                          bottom: 0,
                          width: x + thumb + pad * 2,
                          child: ColoredBox(color: c.primary.withValues(alpha: 0.16)),
                        ),
                        Center(
                          child: Opacity(
                            opacity: (1 - x / max(room * 0.6, 1)).clamp(0, 1),
                            child: Padding(padding: const EdgeInsets.only(left: 64, right: 14), child: T(widget.label, size: 15, w: 700, max: 1)),
                          ),
                        ),
                        Positioned(
                          left: x + pad - 1,
                          top: pad - 1,
                          child: Container(
                            width: thumb,
                            height: thumb,
                            alignment: Alignment.center,
                            decoration: BoxDecoration(color: c.primary, borderRadius: BorderRadius.circular(16)),
                            child: widget.loading ? SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2.4, color: c.onPrimary)) : Icon(LucideIcons.arrowRight, size: 21, color: c.onPrimary),
                          ),
                        ),
                      ],
                    ),
                  );
                },
              ),
            ),
          ),
        );
      },
    );
  }
}

// ── Banks and cards ──
Color hexColor(dynamic hex, [Color fallback = const Color(0xFF00614B)]) {
  final n = int.tryParse('${hex ?? ''}'.replaceFirst('#', ''), radix: 16);
  return n == null ? fallback : Color(0xFF000000 | n);
}

/// The bank's logo, or its initials in its own colour.
/// A badge for a telecom / DTH operator, in its brand colour. If a logo file the business may use is placed at
/// frontend/public/operators/<code>.png (e.g. jio.png), that picture is shown instead.
class OperatorLogo extends StatelessWidget {
  final String code, name;
  final double size;
  const OperatorLogo(this.code, this.name, {super.key, this.size = 32});

  static const _brands = <String, (int, String)>{
    'JIO': (0xFF0A2885, 'Jio'), 'JIOFIBER': (0xFF0A2885, 'Jio'),
    'AIRTEL': (0xFFE40000, 'A'), 'AIRTELDTH': (0xFFE40000, 'A'), 'AIRTELFIBER': (0xFFE40000, 'A'),
    'VI': (0xFFEE2737, 'Vi'), 'BSNL': (0xFF1B75BC, 'B'), 'BSNLFTTH': (0xFF1B75BC, 'B'), 'MTNL': (0xFF005BAA, 'M'),
    'TATAPLAY': (0xFFB5007A, 'TP'), 'DISHTV': (0xFFE5202E, 'D'), 'D2H': (0xFF6A2C91, 'd2h'), 'SUNDIRECT': (0xFFF26522, 'S'),
    'ACT': (0xFFE2231A, 'ACT'),
  };

  @override
  Widget build(BuildContext context) {
    final key = code.split(':').last.toUpperCase();
    final b = _brands[key];
    final words = name.replaceAll(RegExp('[^A-Za-z ]'), '').split(' ').where((w) => w.isNotEmpty);
    final text = b?.$2 ?? words.map((w) => w[0]).take(2).join().toUpperCase();
    final badge = Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: b == null ? context.c.accentSoft : Color(b.$1), shape: BoxShape.circle),
      child: Padding(
        padding: EdgeInsets.all(size * 0.12),
        child: FittedBox(child: T(text, size: size * 0.38, w: 800, color: b == null ? context.c.accent : Colors.white)),
      ),
    );
    return ExcludeSemantics(
      child: SizedBox(
        width: size,
        height: size,
        child: ClipOval(
          child: Image.network('${auth.client.server}/operators/${key.toLowerCase()}.png', fit: BoxFit.contain, cacheWidth: 128,
              errorBuilder: (_, _, _) => badge, frameBuilder: (_, child, frame, sync) => frame == null && !sync ? badge : ColoredBox(color: Colors.white, child: child)),
        ),
      ),
    );
  }
}

class BankLogo extends StatelessWidget {
  final Json provider;
  final double size;
  const BankLogo(this.provider, {super.key, this.size = 44});
  @override
  Widget build(BuildContext context) {
    final p = provider, words = '${p['short_name'] ?? p['name'] ?? '?'}'.replaceAll(RegExp('[^A-Za-z ]'), '').split(' ').where((w) => w.isNotEmpty);
    final initials = Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: hexColor(p['brand_color']), borderRadius: BorderRadius.circular(size * 0.27)),
      child: T(words.map((w) => w[0]).take(2).join().toUpperCase(), size: size * 0.31, w: 800, color: Colors.white),
    );
    final url = '${p['logo_url'] ?? ''}';
    return ExcludeSemantics(
      child: url.isEmpty
          ? initials
          : Container(
              width: size,
              height: size,
              clipBehavior: Clip.antiAlias,
              padding: EdgeInsets.all(size * 0.11),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(size * 0.27),
                border: Border.all(color: context.c.line),
              ),
              child: Image.network(url.startsWith('http') ? url : '${auth.client.server}$url', cacheWidth: 160, errorBuilder: (_, _, _) => FittedBox(child: initials)),
            ),
    );
  }
}

/// A linked card in its bank's colour. Only ever shows the last 4 digits.
/// A card's background in its bank's own colour: a lighter top corner, the brand colour, then a deep shade of it.
/// Light brand colours (e.g. sky blue, orange) are deepened first so white text stays readable.
List<Color> cardShades(Color brand) {
  final base = brand.computeLuminance() > 0.22 ? Color.lerp(brand, Colors.black, 0.28)! : brand;
  return [Color.lerp(base, Colors.white, 0.14)!, base, Color.lerp(base, Colors.black, 0.62)!];
}

class CardFace extends StatelessWidget {
  final String last4, holder, issuer;
  final String? network, expiry;
  final Color brand;
  final bool peek;
  const CardFace({super.key, required this.last4, required this.holder, required this.issuer, this.network, this.expiry, required this.brand, this.peek = false});

  factory CardFace.of(Json card, {required String holder, bool peek = false}) {
    final p = (card['provider'] as Map).cast<String, dynamic>();
    String pick(List<dynamic> xs) => '${xs.firstWhere((x) => x != null && '$x'.isNotEmpty, orElse: () => '')}';
    return CardFace(
      last4: '${card['last4']}',
      holder: pick([card['holder_name'], holder]),
      issuer: pick([card['nickname'], p['card_product_name'], p['name']]),
      network: card['network'] as String?,
      brand: hexColor(p['brand_color']),
      peek: peek,
      expiry: card['expiry_month'] == null ? null : '${two((toNum(card['expiry_month']) ?? 0).toInt())}/${'${card['expiry_year']}'.substring(max(0, '${card['expiry_year']}'.length - 2))}',
    );
  }

  Widget _network() {
    if (network == 'MASTERCARD') {
      Widget dot(Color c) => Container(
        width: 26,
        height: 26,
        decoration: BoxDecoration(color: c, shape: BoxShape.circle),
      );
      return SizedBox(
        width: 41,
        height: 26,
        child: Stack(
          children: [
            dot(const Color(0xFFEB001B)),
            Positioned(left: 15, child: dot(const Color(0xE6F79E1B))),
          ],
        ),
      );
    }
    final t = {'VISA': 'VISA', 'RUPAY': 'RuPay', 'AMEX': 'AMEX'}[network];
    return t == null
        ? const SizedBox.shrink()
        : Text(
            t,
            style: kText(size: 18, w: 800, color: Colors.white).copyWith(fontStyle: FontStyle.italic),
          );
  }

  @override
  Widget build(BuildContext context) {
    Widget small(String s) => T(s.toUpperCase(), size: 10.5, color: Colors.white70, ls: 1.2);
    return Semantics(
      label: '$issuer card ending $last4',
      excludeSemantics: true,
      // A picture of a card: its text keeps its size (the label above is read out instead).
      child: MediaQuery.withNoTextScaling(
        child: AspectRatio(
          aspectRatio: 1.586,
          child: Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(22),
              border: Border.all(color: Colors.white24, width: 0.6),
              gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, stops: const [0, 0.45, 1], colors: cardShades(brand)),
              boxShadow: [BoxShadow(color: brand.withValues(alpha: 0.45), blurRadius: 36, offset: const Offset(0, 18), spreadRadius: -16)],
            ),
            child: CustomPaint(
              painter: const _Rings(),
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Row(
                      children: [
                        Expanded(child: T(issuer, size: 15, w: 700, color: Colors.white, max: 1)),
                        peek ? T('•••• $last4', mono: true, color: Colors.white) : const Icon(LucideIcons.nfc, size: 23, color: Colors.white70),
                      ],
                    ),
                    Container(
                      width: 44,
                      height: 32,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(6),
                        gradient: const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xFFF2DFA8), Color(0xFFC9B37A), Color(0xFF9C8650)]),
                      ),
                    ),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: T('••••  ••••  ••••  $last4', size: 19, w: 500, mono: true, color: Colors.white, ls: 1.5),
                    ),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              small('Card holder'),
                              T(holder.isEmpty ? 'YOUR NAME' : holder.toUpperCase(), w: 600, color: Colors.white, max: 1),
                            ],
                          ),
                        ),
                        if (expiry != null)
                          Padding(
                            padding: const EdgeInsets.only(right: 14, left: 10),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                small('Expires'),
                                T(expiry!, w: 600, color: Colors.white),
                              ],
                            ),
                          ),
                        _network(),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Rings extends CustomPainter {
  const _Rings();
  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..style = PaintingStyle.stroke
      ..color = const Color(0x12FFFFFF);
    for (var r = 11.0; r < s.width * 1.6; r += 11) {
      canvas.drawCircle(Offset(s.width * 1.1, s.height * 1.2), r, p);
    }
  }

  @override
  bool shouldRepaint(_) => false;
}

/// The cards as a wallet stack: tap one behind to bring it forward, tap the front one for the next.
class CardStack extends StatelessWidget {
  final List<Json> cards;
  final String frontId, holder;
  final ValueChanged<String> onFront;
  const CardStack({super.key, required this.cards, required this.frontId, required this.onFront, required this.holder});
  static const strip = 50.0, behind = 3;
  @override
  Widget build(BuildContext context) {
    final n = cards.length, front = max(0, cards.indexWhere((c) => '${c['card_id']}' == frontId)), peeks = min(behind, n - 1);
    final order = [for (var i = 0; i < n; i++) i]..sort((a, b) => ((b - front + n) % n).compareTo((a - front + n) % n));
    return LayoutBuilder(
      builder: (context, box) {
        final height = box.maxWidth / 1.586;
        return SizedBox(
          height: peeks * strip + height,
          child: Stack(
            children: [
              for (final i in order)
                if ((i - front + n) % n <= behind)
                  AnimatedPositioned(
                    key: ValueKey(cards[i]['card_id']),
                    duration: Duration(milliseconds: context.calm ? 0 : 420),
                    curve: Curves.easeOutBack,
                    top: (peeks - min((i - front + n) % n, peeks)) * strip,
                    left: 0,
                    right: 0,
                    child: AnimatedScale(
                      scale: 1 - (i - front + n) % n * 0.045,
                      alignment: Alignment.topCenter,
                      duration: Duration(milliseconds: context.calm ? 0 : 420),
                      child: GestureDetector(
                        onTap: n == 1 ? null : () => onFront('${cards[i == front ? (front + 1) % n : i]['card_id']}'),
                        child: CardFace.of(cards[i], holder: holder, peek: i != front),
                      ),
                    ),
                  ),
            ],
          ),
        );
      },
    );
  }
}

// ── Outcomes ──
/// The outcome of a payment, drawn. `state` is always the server's confirmed state: success · failed · cancelled · pending.
/// The celebration belongs to success only.
class StatusMark extends StatefulWidget {
  final String state;
  final double size;
  const StatusMark(this.state, {super.key, this.size = 92});
  @override
  State<StatusMark> createState() => _StatusMarkState();
}

class _StatusMarkState extends State<StatusMark> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this);
  void _start() {
    if (context.calm) {
      _a.stop();
      _a.value = 1;
    } else if (widget.state == 'pending') {
      _a.duration = const Duration(milliseconds: 1600);
      _a.repeat();
    } else {
      _a.duration = Duration(milliseconds: widget.state == 'success' ? 1500 : 850);
      _a.forward(from: 0);
      if (widget.state == 'success') HapticFeedback.mediumImpact();
    }
  }

  bool _begun = false;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_begun) {
      _begun = true;
      _start();
    }
  }

  @override
  void didUpdateWidget(StatusMark old) {
    super.didUpdateWidget(old);
    if (old.state != widget.state) _start();
  }

  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Semantics(
    label: {'success': 'Successful', 'failed': 'Failed', 'cancelled': 'Cancelled'}[widget.state] ?? 'In progress',
    child: Padding(
      padding: EdgeInsets.all(widget.state == 'success' ? 18 : 4),
      child: AnimatedBuilder(
        animation: _a,
        builder: (_, _) => CustomPaint(size: Size.square(widget.size), painter: _MarkPainter(widget.state, _a.value, context.c)),
      ),
    ),
  );
}

class _MarkPainter extends CustomPainter {
  final String state;
  final double t;
  final KColors c;
  const _MarkPainter(this.state, this.t, this.c);

  double _part(double from, double to, [Curve curve = Curves.easeOut]) => curve.transform(((t - from) / (to - from)).clamp(0.0, 1.0));

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 96);
    const o = Offset(48, 48);
    Paint pen(Color color, double w) => Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = w
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    void draw(Path p, double part, Paint paint) {
      if (part <= 0) return;
      for (final m in p.computeMetrics()) {
        canvas.drawPath(m.extractPath(0, m.length * part), paint);
      }
    }

    if (state == 'success') {
      final burst = _part(0.28, 0.9);
      if (burst > 0 && burst < 1) {
        for (var i = 0; i < 16; i++) {
          final a = i * pi / 8, len = i.isOdd ? 9.0 : 15.0, d = Offset(sin(a), -cos(a));
          final from = 50 + len * max(0, burst * 2 - 1), to = 50 + len * min(1, burst * 2);
          canvas.drawLine(o + d * from, o + d * to, pen((i.isOdd ? KColors.gold300 : c.primary).withValues(alpha: 1 - burst), 2.5));
        }
        canvas.drawCircle(o, 46 * (0.8 + burst * 0.8), pen(c.primary.withValues(alpha: 0.5 * (1 - burst)), 1.5));
      }
      canvas.drawCircle(o, 46 * _part(0, 0.3, Curves.easeOutBack), Paint()..color = c.primary);
      draw(
        Path()
          ..moveTo(29, 50)
          ..lineTo(42, 63)
          ..lineTo(68, 35),
        _part(0.18, 0.46),
        pen(c.onPrimary, 8),
      );
    } else if (state == 'failed' || state == 'cancelled') {
      final color = state == 'failed' ? KColors.danger : c.muted;
      canvas.drawArc(Rect.fromCircle(center: o, radius: 43), -pi / 2, 2 * pi * _part(0, 0.6), false, pen(color, 6));
      draw(
        Path()
          ..moveTo(34, 34)
          ..lineTo(62, 62),
        _part(0.5, 0.75),
        pen(color, 6),
      );
      draw(
        Path()
          ..moveTo(62, 34)
          ..lineTo(34, 62),
        _part(0.7, 1),
        pen(color, 6),
      );
    } else {
      canvas.drawCircle(o, 43, pen(c.line, 6));
      canvas.drawArc(Rect.fromCircle(center: o, radius: 43), 2 * pi * t - pi / 2, pi / 2, false, pen(KColors.warning, 6));
      draw(
        Path()
          ..moveTo(48, 28)
          ..lineTo(48, 49)
          ..lineTo(61, 57),
        1,
        pen(KColors.warning, 6),
      );
    }
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.t != t || old.state != state || old.c != c;
}
