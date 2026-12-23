/// Kredo's building blocks: text, cards, buttons, fields, notes, sheets and page layout.
library;

import 'dart:async';
import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../core/format.dart';
import '../core/theme.dart';

export 'package:go_router/go_router.dart' show GoRouterHelper;
export 'package:lucide_icons_flutter/lucide_icons.dart';

export '../core/theme.dart';

final rootKey = GlobalKey<NavigatorState>();

// ── Shared app state: sections reload when `version` changes (after a payment or an edit) ──
class AppState extends ChangeNotifier {
  int version = 0, unread = 0;
  void reload() {
    version++;
    notifyListeners();
  }

  void setUnread(int n) {
    if (n == unread) return;
    unread = n;
    notifyListeners();
  }
}

final app = AppState();

/// Loads data when the screen opens and again whenever something changes elsewhere. `put` ignores late answers.
mixin Loads<W extends StatefulWidget> on State<W> {
  int _seen = 0;
  Future<void> load();
  void put(VoidCallback f) {
    if (mounted) setState(f);
  }

  void _changed() {
    if (app.version != _seen) {
      _seen = app.version;
      load();
    }
  }

  @override
  void initState() {
    super.initState();
    _seen = app.version;
    app.addListener(_changed);
    load();
  }

  @override
  void dispose() {
    app.removeListener(_changed);
    super.dispose();
  }
}

/// A resend countdown.
mixin Cooldown<W extends StatefulWidget> on State<W> {
  Timer? _timer;
  int cooldown = 0;
  void startCooldown(dynamic seconds) {
    _timer?.cancel();
    setState(() => cooldown = (toNum(seconds) ?? 0).toInt());
    if (cooldown <= 0) return;
    _timer = Timer.periodic(const Duration(seconds: 1), (t) {
      setState(() => cooldown--);
      if (cooldown <= 0) t.cancel();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}

// ── Text and spacing ──
class T extends StatelessWidget {
  final String text;
  final double size;
  final int w;
  final Color? color;
  final TextAlign? align;
  final int? max;
  final double? h, ls;
  final bool mono;
  const T(this.text, {super.key, this.size = 14, this.w = 400, this.color, this.align, this.max, this.h, this.ls, this.mono = false});
  @override
  Widget build(BuildContext context) => Text(text,
      textAlign: align,
      maxLines: max,
      overflow: max == null ? null : TextOverflow.ellipsis,
      style: kText(size: size, w: w, color: color ?? context.c.fg, height: h, spacing: ls, mono: mono));
}

/// Quieter text, the default for explanations.
class Muted extends StatelessWidget {
  final String text;
  final double size;
  final int? max;
  final TextAlign? align;
  final int w;
  const Muted(this.text, {super.key, this.size = 14, this.max, this.align, this.w = 400});
  @override
  Widget build(BuildContext context) => T(text, size: size, max: max, align: align, w: w, color: context.c.muted, h: 1.4);
}

/// Text with parts that stand out: pass strings for plain parts and `B('…')` for bold ones.
class B {
  final String text;
  final bool mono;
  const B(this.text, {this.mono = false});
}

class Mixed extends StatelessWidget {
  final List<Object> parts;
  final double size;
  final Color? color;
  final TextAlign? align;
  const Mixed(this.parts, {super.key, this.size = 14, this.color, this.align});
  @override
  Widget build(BuildContext context) => Text.rich(
      TextSpan(children: [
        for (final p in parts)
          if (p is B) TextSpan(text: p.text, style: kText(size: size, w: 700, color: context.c.fg, mono: p.mono)) else TextSpan(text: '$p'),
      ]),
      textAlign: align,
      style: kText(size: size, color: color ?? context.c.muted, height: 1.45));
}

class Gap extends StatelessWidget {
  final double n;
  const Gap(this.n, {super.key});
  @override
  Widget build(BuildContext context) => SizedBox(width: n, height: n);
}

class Eyebrow extends StatelessWidget {
  final String text;
  const Eyebrow(this.text, {super.key});
  @override
  Widget build(BuildContext context) => T(text.toUpperCase(), size: 12, w: 700, ls: 1.4, color: context.c.muted);
}

class Heading extends StatelessWidget {
  final String text;
  final double size;
  const Heading(this.text, {super.key, this.size = 18});
  @override
  Widget build(BuildContext context) => Semantics(header: true, child: T(text, size: size, w: size > 20 ? 800 : 700, ls: size > 20 ? -0.5 : 0, h: 1.2));
}

// ── Tones ──
({Color bg, Color fg, Color line}) toneOf(KColors c, String tone) => switch (tone) {
      'success' => (bg: c.successSoft, fg: c.successFg, line: c.primary.withValues(alpha: 0.3)),
      'warning' || 'warn' => (bg: c.warningSoft, fg: c.warningFg, line: KColors.warning.withValues(alpha: 0.4)),
      'danger' || 'error' => (bg: c.dangerSoft, fg: c.dangerFg, line: KColors.danger.withValues(alpha: 0.4)),
      'gold' => (bg: c.goldSoft, fg: c.goldFg, line: KColors.gold300.withValues(alpha: 0.6)),
      _ => (bg: c.surface2, fg: c.muted, line: c.line),
    };

class Pill extends StatelessWidget {
  final String text, tone;
  final IconData? icon;
  const Pill(this.text, {super.key, this.tone = 'neutral', this.icon});
  @override
  Widget build(BuildContext context) {
    final t = toneOf(context.c, tone);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: t.bg, border: Border.all(color: t.line), borderRadius: BorderRadius.circular(99)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icon != null) ...[Icon(icon, size: 12, color: t.fg), const Gap(4)],
        Flexible(child: FittedBox(fit: BoxFit.scaleDown, child: T(text, size: 12, w: 600, color: t.fg, max: 1))),
      ]),
    );
  }
}

/// A message in the page: info, success, warn or error.
class Note extends StatelessWidget {
  final String tone;
  final String? title, text;
  final Widget? child, action;
  final IconData? icon;
  const Note({super.key, this.tone = 'info', this.title, this.text, this.child, this.action, this.icon});
  @override
  Widget build(BuildContext context) {
    final c = context.c, t = toneOf(c, tone);
    final (i, color) = switch (tone) {
      'success' => (LucideIcons.circleCheck, c.primaryDark),
      'warn' => (LucideIcons.triangleAlert, KColors.warning),
      'error' => (LucideIcons.circleAlert, KColors.danger),
      _ => (LucideIcons.info, c.accent),
    };
    return Semantics(
      liveRegion: tone == 'error',
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        decoration: BoxDecoration(color: t.bg, border: Border.all(color: t.line), borderRadius: BorderRadius.circular(16)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Padding(padding: const EdgeInsets.only(top: 1), child: Icon(icon ?? i, size: 18, color: color)),
          const Gap(12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (title != null) T(title!, w: 600),
              if (text != null && text!.isNotEmpty) T(text!, h: 1.45, color: title == null ? c.fg : c.muted),
              ?child,
            ]),
          ),
          if (action != null) ...[const Gap(10), action!],
        ]),
      ),
    );
  }
}

/// The usual "couldn't load" note with a Retry button.
class LoadError extends StatelessWidget {
  final String text;
  final VoidCallback onRetry;
  const LoadError(this.text, this.onRetry, {super.key});
  @override
  Widget build(BuildContext context) => Note(tone: 'error', text: text, action: KButton('Retry', kind: 'secondary', small: true, onTap: onRetry));
}

// ── Surfaces ──
class KCard extends StatelessWidget {
  final Widget child;
  final EdgeInsets pad;
  final VoidCallback? onTap;
  final Color? color, border;
  const KCard({super.key, required this.child, this.pad = const EdgeInsets.all(18), this.onTap, this.color, this.border});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(20),
        boxShadow: c.dark ? null : const [BoxShadow(color: Color(0x1F0A0F0D), blurRadius: 24, offset: Offset(0, 8), spreadRadius: -12)],
      ),
      child: Material(
        color: color ?? c.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20), side: BorderSide(color: border ?? c.line)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(onTap: onTap, child: Padding(padding: pad, child: SizedBox(width: double.infinity, child: child))),
      ),
    );
  }
}

/// The rounded square behind an icon or an emoji.
class IconTile extends StatelessWidget {
  final IconData? icon;
  final String? emoji;
  final double size;
  final Color? bg, fg;
  const IconTile(this.icon, {super.key, this.emoji, this.size = 40, this.bg, this.fg});
  @override
  Widget build(BuildContext context) => ExcludeSemantics(
        child: Container(
          width: size,
          height: size,
          alignment: Alignment.center,
          decoration: BoxDecoration(color: bg ?? context.c.accentSoft, borderRadius: BorderRadius.circular(size * 0.3)),
          child: emoji != null && emoji!.isNotEmpty ? Text(emoji!, textScaler: TextScaler.noScaling, style: kText(size: size * 0.48, height: 1.1)) : Icon(icon, size: size * 0.45, color: fg ?? context.c.accent),
        ),
      );
}

/// A tappable line: icon, title, subtitle and something on the right.
class LineItem extends StatelessWidget {
  final Widget? leading, trailing, below;
  final String title;
  final String? sub;
  final VoidCallback? onTap;
  final bool arrow, mono;
  const LineItem({super.key, this.leading, required this.title, this.sub, this.trailing, this.below, this.onTap, this.arrow = false, this.mono = false});
  @override
  Widget build(BuildContext context) => InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 4),
          child: Row(children: [
            if (leading != null) ...[leading!, const Gap(12)],
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                T(title, w: 600, max: 2),
                if (sub != null && sub!.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 2), child: T(sub!, size: 12, color: context.c.muted, max: 2, mono: mono)),
                if (below != null) Padding(padding: const EdgeInsets.only(top: 5), child: below),
              ]),
            ),
            if (trailing != null) ...[const Gap(10), trailing!],
            if (arrow) Padding(padding: const EdgeInsets.only(left: 6), child: Icon(LucideIcons.chevronRight, size: 16, color: context.c.subtle)),
          ]),
        ),
      );
}

/// An amount over a small line (a date, usually), right-aligned.
class AmountBlock extends StatelessWidget {
  final String amount, sub;
  const AmountBlock(this.amount, this.sub, {super.key});
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
        T(amount, w: 600),
        const Gap(2),
        ConstrainedBox(constraints: const BoxConstraints(maxWidth: 110), child: T(sub.replaceFirst(', ', '\n'), size: 11.5, color: context.c.subtle, align: TextAlign.right, h: 1.3)),
      ]);
}

/// Children with thin lines between them.
class Lined extends StatelessWidget {
  final List<Widget> children;
  const Lined(this.children, {super.key});
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final (i, w) in children.indexed) ...[if (i > 0) Divider(height: 1, thickness: 1, color: context.c.line), w],
      ]);
}

/// Label and value, for receipts and summaries.
class KRow extends StatelessWidget {
  final String k;
  final Object v; // a String or a Widget
  final bool strong, mono;
  const KRow(this.k, this.v, {super.key, this.strong = false, this.mono = false});
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          ConstrainedBox(constraints: const BoxConstraints(maxWidth: 170), child: Muted(k)),
          const Gap(16),
          Expanded(
            child: Align(
              alignment: Alignment.centerRight,
              child: v is Widget ? v as Widget : T('$v', w: strong ? 700 : 400, size: mono ? 12 : (strong ? 16 : 14), align: TextAlign.right, mono: mono, h: 1.4),
            ),
          ),
        ]),
      );
}

// ── Buttons ──
class KButton extends StatefulWidget {
  final String label;
  final VoidCallback? onTap;
  final String kind; // primary · secondary · ghost · danger · link
  final IconData? icon, trailing;
  final bool loading, small, large, full;
  const KButton(this.label, {super.key, this.onTap, this.kind = 'primary', this.icon, this.trailing, this.loading = false, this.small = false, this.large = false, this.full = false});
  @override
  State<KButton> createState() => _KButtonState();
}

class _KButtonState extends State<KButton> {
  bool down = false;
  @override
  Widget build(BuildContext context) {
    final c = context.c, b = widget, off = b.onTap == null || b.loading;
    final (bg, fg, side) = switch (b.kind) {
      'primary' => (c.primary, c.onPrimary, null),
      'secondary' => (c.surface, c.fg, c.lineStrong),
      'danger' => (KColors.danger, Colors.white, null),
      'link' => (Colors.transparent, c.accent, null),
      _ => (Colors.transparent, c.muted, null),
    };
    final link = b.kind == 'link';
    final size = b.large ? 16.0 : 14.0;
    final content = Row(mainAxisSize: MainAxisSize.min, mainAxisAlignment: MainAxisAlignment.center, children: [
      if (b.loading) ...[SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2.2, color: fg)), const Gap(8)]
      else if (b.icon != null) ...[Icon(b.icon, size: 16, color: fg), const Gap(8)],
      Flexible(child: link ? T(b.label, size: size, w: 600, color: fg, max: 2) : FittedBox(fit: BoxFit.scaleDown, child: T(b.label, size: size, w: b.kind == 'ghost' ? 500 : 600, color: fg, max: 1))),
      if (b.trailing != null) ...[const Gap(8), Icon(b.trailing, size: 16, color: fg)],
    ]);
    return Semantics(
      button: true,
      enabled: !off,
      child: Opacity(
        opacity: off && !b.loading ? 0.5 : 1,
        child: AnimatedScale(
          scale: down && !context.calm ? 0.975 : 1,
          duration: const Duration(milliseconds: 120),
          child: Material(
            color: bg,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(b.small ? 12 : 14), side: side == null ? BorderSide.none : BorderSide(color: side)),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: off ? null : b.onTap,
              onHighlightChanged: (v) => setState(() => down = v),
              child: Container(
                width: b.full ? double.infinity : null,
                constraints: BoxConstraints(minHeight: link ? 40 : b.small ? 42 : b.large ? 54 : 48),
                padding: EdgeInsets.symmetric(horizontal: link ? 4 : b.small ? 14 : b.large ? 24 : 18),
                decoration: b.kind == 'primary' ? const BoxDecoration(border: Border(bottom: BorderSide(color: Color(0x29000000), width: 3))) : null,
                child: Center(widthFactor: b.full ? null : 1, heightFactor: 1, child: content),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Two buttons side by side, the main one on the right.
class ButtonPair extends StatelessWidget {
  final Widget left, right;
  const ButtonPair(this.left, this.right, {super.key});
  @override
  Widget build(BuildContext context) => Row(children: [Expanded(child: left), const Gap(10), Expanded(child: right)]);
}

// ── Fields ──
InputDecoration kInput(BuildContext context, {String? hint, bool error = false, Widget? prefix, Widget? suffix}) {
  final c = context.c;
  OutlineInputBorder line(Color color, [double w = 1]) => OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: color, width: w));
  return InputDecoration(
    hintText: hint,
    hintStyle: kText(size: 15, color: c.subtle),
    filled: true,
    fillColor: c.surface,
    counterText: '',
    isDense: true,
    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 15),
    prefixIcon: prefix,
    prefixIconConstraints: const BoxConstraints(minWidth: 44, minHeight: 44),
    suffixIcon: suffix,
    border: line(c.lineStrong),
    enabledBorder: line(error ? KColors.danger : c.lineStrong),
    disabledBorder: line(c.line),
    focusedBorder: line(error ? KColors.danger : c.primary, 1.6),
  );
}

/// Label above, hint or error below.
class FieldShell extends StatelessWidget {
  final String? label, hint, error;
  final bool optional;
  final Widget child;
  const FieldShell({super.key, this.label, this.hint, this.error, this.optional = false, required this.child});
  @override
  Widget build(BuildContext context) {
    final c = context.c, bad = error != null && error!.isNotEmpty;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (label != null)
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Text.rich(TextSpan(text: label, children: [if (optional) TextSpan(text: ' (optional)', style: kText(color: c.subtle))]), style: kText(w: 500, color: c.fg)),
        ),
      child,
      AnimatedSize(
        duration: Duration(milliseconds: context.calm ? 0 : 160),
        alignment: Alignment.topLeft,
        child: bad
            ? Semantics(
                liveRegion: true,
                child: Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Padding(padding: const EdgeInsets.only(top: 2), child: Icon(LucideIcons.circleAlert, size: 14, color: c.dangerFg)),
                    const Gap(6),
                    Expanded(child: T(error!, size: 13, color: c.dangerFg, h: 1.35)),
                  ]),
                ))
            : hint != null && hint!.isNotEmpty
                ? Padding(padding: const EdgeInsets.only(top: 6), child: Muted(hint!, size: 13))
                : const SizedBox(width: double.infinity),
      ),
    ]);
  }
}

/// A text field that follows `value`, so a screen can also fill it in or clear it.
class KField extends StatefulWidget {
  final String? label, hint, error, placeholder, semantics;
  final String value;
  final ValueChanged<String> onChanged;
  final VoidCallback? onSubmit;
  final bool optional, secret, enabled, autofocus, upper, mono;
  final TextInputType? keyboard;
  final Iterable<String>? autofill;
  final int? maxLength;
  final int lines;
  final RegExp? allow;
  final Widget? prefix, suffix;
  final TextInputAction? action;
  const KField({super.key, this.label, this.hint, this.error, this.placeholder, this.semantics, required this.value, required this.onChanged, this.onSubmit, this.optional = false,
      this.secret = false, this.enabled = true, this.autofocus = false, this.upper = false, this.mono = false, this.keyboard, this.autofill, this.maxLength, this.lines = 1, this.allow,
      this.prefix, this.suffix, this.action});
  @override
  State<KField> createState() => _KFieldState();
}

class _KFieldState extends State<KField> {
  late final _text = TextEditingController(text: widget.value);
  bool show = false;

  @override
  void didUpdateWidget(KField old) {
    super.didUpdateWidget(old);
    if (widget.value != _text.text) _text.value = TextEditingValue(text: widget.value, selection: TextSelection.collapsed(offset: widget.value.length));
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final w = widget, bad = w.error != null && w.error!.isNotEmpty;
    return FieldShell(
      label: w.label,
      hint: w.hint,
      error: w.error,
      optional: w.optional,
      child: Semantics(
        label: w.semantics ?? w.label,
        child: TextField(
          controller: _text,
          enabled: w.enabled,
          autofocus: w.autofocus,
          obscureText: w.secret && !show,
          enableSuggestions: !w.secret,
          autocorrect: false,
          keyboardType: w.lines > 1 ? TextInputType.multiline : w.keyboard,
          textCapitalization: w.upper ? TextCapitalization.characters : TextCapitalization.none,
          textInputAction: w.lines > 1 ? null : w.action ?? (w.onSubmit != null ? TextInputAction.done : TextInputAction.next),
          autofillHints: w.enabled ? w.autofill : null,
          maxLength: w.maxLength,
          minLines: w.lines > 1 ? w.lines : null,
          maxLines: w.lines > 1 ? w.lines + 4 : 1,
          inputFormatters: [
            if (w.allow != null) FilteringTextInputFormatter.allow(w.allow!),
            if (w.upper) TextInputFormatter.withFunction((_, n) => n.copyWith(text: n.text.toUpperCase())),
          ],
          style: kText(size: 15, color: context.c.fg, mono: w.mono),
          decoration: kInput(context,
              hint: w.placeholder,
              error: bad,
              prefix: w.prefix,
              suffix: w.secret
                  ? IconButton(onPressed: () => setState(() => show = !show), tooltip: show ? 'Hide password' : 'Show password', icon: Icon(show ? LucideIcons.eyeOff : LucideIcons.eye, size: 18, color: context.c.muted))
                  : w.suffix),
          onChanged: w.onChanged,
          onSubmitted: w.onSubmit == null ? null : (_) => w.onSubmit!(),
        ),
      ),
    );
  }
}

/// ₹ amounts.
class MoneyField extends StatelessWidget {
  final String? label, hint, error, placeholder;
  final String value;
  final ValueChanged<String> onChanged;
  final bool optional, enabled, autofocus;
  const MoneyField({super.key, this.label, this.hint, this.error, this.placeholder, required this.value, required this.onChanged, this.optional = false, this.enabled = true, this.autofocus = false});
  @override
  Widget build(BuildContext context) => KField(
      label: label, hint: hint, error: error, placeholder: placeholder, value: value, optional: optional, enabled: enabled, autofocus: autofocus,
      keyboard: const TextInputType.numberWithOptions(decimal: true), allow: RegExp(r'[\d.,]'), maxLength: 14,
      prefix: Center(widthFactor: 1, child: Padding(padding: const EdgeInsets.only(left: 16, right: 6), child: T('₹', size: 16, w: 600, color: context.c.muted))),
      onChanged: onChanged);
}

class SearchField extends StatelessWidget {
  final String value, placeholder;
  final ValueChanged<String> onChanged;
  final bool autofocus;
  const SearchField({super.key, required this.value, required this.placeholder, required this.onChanged, this.autofocus = false});
  @override
  Widget build(BuildContext context) => KField(
        value: value, placeholder: placeholder, semantics: placeholder, onChanged: onChanged, autofocus: autofocus, action: TextInputAction.search, onSubmit: () => FocusScope.of(context).unfocus(),
        prefix: Icon(LucideIcons.search, size: 17, color: context.c.subtle),
        suffix: value.isEmpty ? null : IconButton(onPressed: () => onChanged(''), tooltip: 'Clear', icon: Icon(LucideIcons.x, size: 17, color: context.c.muted)),
      );
}

typedef Option = (String value, String label);

/// A list to choose from, opened as a sheet (with search when it is long).
class KSelect extends StatelessWidget {
  final String? label, hint, error;
  final String value, placeholder;
  final List<Option> options;
  final ValueChanged<String> onChanged;
  final bool optional, enabled;
  /// Optional picture beside each option (and the chosen one), e.g. an operator's badge.
  final Widget Function(Option o)? leading;
  const KSelect({super.key, this.label, this.hint, this.error, required this.value, this.placeholder = 'Choose', required this.options, required this.onChanged, this.optional = false, this.enabled = true, this.leading});

  @override
  Widget build(BuildContext context) {
    final c = context.c, bad = error != null && error!.isNotEmpty;
    final chosen = options.where((o) => o.$1 == value).firstOrNull;
    return FieldShell(
      label: label, hint: hint, error: error, optional: optional,
      child: Semantics(
        button: true,
        label: '${label ?? placeholder}: ${chosen?.$2 ?? 'not chosen'}',
        excludeSemantics: true,
        child: Opacity(
          opacity: enabled ? 1 : 0.6,
          child: Material(
            color: c.surface,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: bad ? KColors.danger : c.lineStrong)),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: !enabled
                  ? null
                  : () async {
                      FocusScope.of(context).unfocus();
                      final v = await showSheet<String>(context, title: label ?? placeholder, builder: (_) => _Options(options, value, leading));
                      if (v != null) onChanged(v);
                    },
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                child: Row(children: [
                  if (chosen != null && leading != null) ...[leading!(chosen), const Gap(10)],
                  Expanded(child: T(chosen?.$2 ?? placeholder, size: 15, color: chosen == null ? c.subtle : c.fg, max: 1)),
                  Icon(LucideIcons.chevronDown, size: 17, color: c.muted),
                ]),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Options extends StatefulWidget {
  final List<Option> options;
  final String value;
  final Widget Function(Option o)? leading;
  const _Options(this.options, this.value, this.leading);
  @override
  State<_Options> createState() => _OptionsState();
}

class _OptionsState extends State<_Options> {
  String q = '';
  @override
  Widget build(BuildContext context) {
    final c = context.c, needle = q.trim().toLowerCase();
    final shown = widget.options.where((o) => o.$2.toLowerCase().contains(needle)).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (widget.options.length > 9) ...[SearchField(value: q, placeholder: 'Search', onChanged: (v) => setState(() => q = v)), const Gap(10)],
      if (shown.isEmpty) Padding(padding: const EdgeInsets.all(20), child: Muted('Nothing matches “$q”.', align: TextAlign.center)),
      for (final o in shown)
        InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: () => Navigator.pop(context, o.$1),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 13),
            child: Row(children: [
              if (widget.leading != null) ...[widget.leading!(o), const Gap(12)],
              Expanded(child: T(o.$2, size: 15, w: o.$1 == widget.value ? 700 : 400)),
              if (o.$1 == widget.value) Icon(LucideIcons.check, size: 18, color: c.primary),
            ]),
          ),
        ),
    ]);
  }
}

/// A calendar date, held as YYYY-MM-DD.
class KDate extends StatelessWidget {
  final String? label, hint, error;
  final String value, placeholder;
  final DateTime? first, last;
  final ValueChanged<String> onChanged;
  final bool optional, enabled;
  const KDate({super.key, this.label, this.hint, this.error, required this.value, this.placeholder = 'Choose a date', this.first, this.last, required this.onChanged, this.optional = false, this.enabled = true});
  @override
  Widget build(BuildContext context) {
    final c = context.c, bad = error != null && error!.isNotEmpty;
    return FieldShell(
      label: label, hint: hint, error: error, optional: optional,
      child: Material(
        color: c.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: bad ? KColors.danger : c.lineStrong)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: !enabled
              ? null
              : () async {
                  FocusScope.of(context).unfocus();
                  final now = DateTime.now(), lo = first ?? DateTime(now.year - 40), hi = last ?? DateTime(now.year + 40);
                  var at = DateTime.tryParse(value) ?? now;
                  if (at.isBefore(lo)) at = lo;
                  if (at.isAfter(hi)) at = hi;
                  final d = await showDatePicker(context: context, initialDate: at, firstDate: lo, lastDate: hi);
                  if (d != null) onChanged(isoDay(d));
                },
          child: Padding(
            padding: const EdgeInsets.only(left: 16, right: 12, top: 14, bottom: 14),
            child: Row(children: [
              Expanded(child: T(value.isEmpty ? placeholder : fmtDate(value), size: 15, color: value.isEmpty ? c.subtle : c.fg, max: 1)),
              if (value.isNotEmpty && optional) GestureDetector(onTap: () => onChanged(''), child: Icon(LucideIcons.x, size: 17, color: c.muted, semanticLabel: 'Clear date'))
              else Icon(LucideIcons.calendarDays, size: 17, color: c.muted),
            ]),
          ),
        ),
      ),
    );
  }
}

class KCheck extends StatelessWidget {
  final bool value;
  final ValueChanged<bool>? onChanged;
  final Widget child;
  const KCheck({super.key, required this.value, required this.onChanged, required this.child});
  @override
  Widget build(BuildContext context) => InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: onChanged == null ? null : () => onChanged!(!value),
        child: MergeSemantics(
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(children: [
              SizedBox.square(dimension: 32, child: Checkbox(value: value, onChanged: onChanged == null ? null : (v) => onChanged!(v ?? false))),
              const Gap(8),
              Expanded(child: child),
            ]),
          ),
        ),
      );
}

/// Tabs in a row.
class Segmented extends StatelessWidget {
  final List<Option> tabs;
  final String value;
  final ValueChanged<String> onChanged;
  final bool full;
  const Segmented({super.key, required this.tabs, required this.value, required this.onChanged, this.full = false});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    Widget tab(Option t) {
      final on = t.$1 == value;
      return Semantics(
        selected: on,
        button: true,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: () => onChanged(t.$1),
          child: AnimatedContainer(
            duration: Duration(milliseconds: context.calm ? 0 : 200),
            curve: Curves.easeOut,
            height: 42,
            padding: EdgeInsets.symmetric(horizontal: full ? 5 : 14),
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: on ? c.surface : Colors.transparent,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: on ? c.line : Colors.transparent),
            ),
            child: FittedBox(fit: BoxFit.scaleDown, child: T(t.$2, w: 600, color: on ? c.fg : c.muted, max: 1)),
          ),
        ),
      );
    }

    final row = Row(mainAxisSize: full ? MainAxisSize.max : MainAxisSize.min, children: [for (final t in tabs) full ? Expanded(child: tab(t)) : tab(t)]);
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(color: c.surface2, border: Border.all(color: c.line), borderRadius: BorderRadius.circular(16)),
      child: full ? row : SingleChildScrollView(scrollDirection: Axis.horizontal, child: row),
    );
  }
}

// ── Loading and empty ──
class Bone extends StatefulWidget {
  final double h;
  final double? w;
  final double radius;
  const Bone(this.h, {super.key, this.w, this.radius = 14});
  @override
  State<Bone> createState() => _BoneState();
}

class _BoneState extends State<Bone> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this, duration: const Duration(milliseconds: 1500));
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    context.calm ? _a.stop() : _a.repeat();
  }

  @override
  void dispose() {
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return ExcludeSemantics(
      child: AnimatedBuilder(
        animation: _a,
        builder: (_, _) => Container(
          height: widget.h,
          width: widget.w ?? double.infinity,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(widget.radius),
            gradient: LinearGradient(begin: Alignment(-3 + 4 * _a.value, 0), end: Alignment(-1 + 4 * _a.value, 0), colors: [c.surface2, Color.lerp(c.surface2, c.fg, 0.06)!, c.surface2]),
          ),
        ),
      ),
    );
  }
}

class Bones extends StatelessWidget {
  final int n;
  final double h;
  const Bones(this.n, this.h, {super.key});
  @override
  Widget build(BuildContext context) => Column(children: [for (var i = 0; i < n; i++) Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 10), child: Bone(h))]);
}

class Empty extends StatelessWidget {
  final IconData? icon;
  final String title;
  final String? text;
  final Widget? action;
  const Empty({super.key, this.icon, required this.title, this.text, this.action});
  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 36),
        decoration: BoxDecoration(border: Border.all(color: context.c.lineStrong), borderRadius: BorderRadius.circular(16)),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          if (icon != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: IconTile(icon, size: 48)),
          T(title, w: 600, align: TextAlign.center),
          if (text != null) Padding(padding: const EdgeInsets.only(top: 4), child: Muted(text!, align: TextAlign.center)),
          if (action != null) Padding(padding: const EdgeInsets.only(top: 16), child: action),
        ]),
      );
}

class Loading extends StatelessWidget {
  final String label;
  const Loading({super.key, this.label = 'Loading'});
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2.2, color: context.c.primary)),
          const Gap(10),
          Flexible(child: Muted('$label…')),
        ]),
      );
}

// ── Motion ──
/// Fades and lifts into place once, a little later for each item in a list.
class Reveal extends StatefulWidget {
  final int index;
  final Widget child;
  const Reveal({super.key, this.index = 0, required this.child});
  @override
  State<Reveal> createState() => _RevealState();
}

class _RevealState extends State<Reveal> with SingleTickerProviderStateMixin {
  late final _a = AnimationController(vsync: this, duration: const Duration(milliseconds: 420));
  Timer? _t;
  @override
  void initState() {
    super.initState();
    _t = Timer(Duration(milliseconds: 45 * min(widget.index, 8)), _a.forward);
  }

  @override
  void dispose() {
    _t?.cancel();
    _a.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (context.calm) return widget.child;
    final curve = CurvedAnimation(parent: _a, curve: const Cubic(0.22, 1, 0.36, 1));
    return FadeTransition(
      opacity: curve,
      child: AnimatedBuilder(animation: curve, builder: (_, child) => Transform.translate(offset: Offset(0, 16 * (1 - curve.value)), child: child), child: widget.child),
    );
  }
}

/// A figure that counts up when first seen, and from the old value to the new when it changes. Never used for an amount
/// that is being paid.
class CountUp extends StatelessWidget {
  final num value;
  final String Function(num) format;
  final TextStyle style;
  const CountUp(this.value, {super.key, required this.format, required this.style});
  @override
  Widget build(BuildContext context) => TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: value.toDouble()),
        duration: Duration(milliseconds: context.calm ? 0 : 900),
        curve: const Cubic(0.22, 1, 0.36, 1),
        builder: (_, v, _) => FittedBox(fit: BoxFit.scaleDown, alignment: Alignment.centerLeft, child: Text(format((v - value).abs() < 0.005 ? value : v), maxLines: 1, overflow: TextOverflow.ellipsis, style: style, semanticsLabel: format(value))),
      );
}

// ── Pages, sheets and toasts ──
/// A scrolling page: optional way back, title, an action, then the content.
class KPage extends StatelessWidget {
  final String? title, text;
  final (String path, String label)? back;
  final Widget? action;
  final List<Widget> children;
  final Future<void> Function()? onRefresh;
  final double gap;
  final ScrollController? controller;
  const KPage({super.key, this.title, this.text, this.back, this.action, required this.children, this.onRefresh, this.gap = 18, this.controller});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    final head = <Widget>[
      if (back != null)
        Align(
          alignment: Alignment.centerLeft,
          child: InkWell(
            borderRadius: BorderRadius.circular(10),
            onTap: () => context.canPop() ? context.pop() : context.go(back!.$1),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 2),
              child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(LucideIcons.arrowLeft, size: 16, color: c.muted), const Gap(6), T(back!.$2, w: 600, color: c.muted)]),
            ),
          ),
        ),
      if (title != null)
        Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.end, spacing: 12, runSpacing: 12, children: [
          Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Heading(title!, size: 25),
            if (text != null) Padding(padding: const EdgeInsets.only(top: 4), child: Muted(text!)),
          ]),
          ?action,
        ]),
    ];
    final list = ListView(
      controller: controller,
      physics: const AlwaysScrollableScrollPhysics(),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      padding: EdgeInsets.fromLTRB(16, back != null ? 8 : 22, 16, 32),
      children: [
        if (head.isNotEmpty) Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: head),
        for (final (i, w) in children.indexed) Padding(padding: EdgeInsets.only(top: i == 0 && head.isEmpty ? 0 : gap), child: Reveal(index: i, child: w)),
      ],
    );
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 680),
        child: onRefresh == null ? list : RefreshIndicator(onRefresh: onRefresh!, color: c.primary, backgroundColor: c.surface, child: list),
      ),
    );
  }
}

/// A dialog that rises from the bottom. While `busy` is true it can't be closed.
Future<R?> showSheet<R>(BuildContext context, {required String title, String? subtitle, required WidgetBuilder builder, ValueNotifier<bool>? busy}) {
  final c = context.c;
  return showModalBottomSheet<R>(
    context: rootKey.currentContext ?? context,
    isScrollControlled: true,
    useSafeArea: true,
    isDismissible: busy == null,
    enableDrag: busy == null,
    backgroundColor: c.surface,
    barrierColor: const Color(0x99050A08),
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(28))),
    constraints: const BoxConstraints(maxWidth: 680),
    builder: (sheet) => ValueListenableBuilder(
      valueListenable: busy ?? ValueNotifier(false),
      builder: (sheet, locked, _) => PopScope(
        canPop: !locked,
        child: Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(sheet).bottom),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 20, 10, 14),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Heading(title),
                    if (subtitle != null) Padding(padding: const EdgeInsets.only(top: 3), child: Muted(subtitle)),
                  ]),
                ),
                IconButton(onPressed: locked ? null : () => Navigator.pop(sheet), tooltip: 'Close', icon: Icon(LucideIcons.x, size: 20, color: c.muted)),
              ]),
            ),
            Divider(height: 1, color: c.line),
            Flexible(
              child: SingleChildScrollView(
                padding: EdgeInsets.fromLTRB(20, 20, 20, 20 + MediaQuery.viewPaddingOf(sheet).bottom),
                keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
                child: Builder(builder: builder),
              ),
            ),
          ]),
        ),
      ),
    ),
  );
}

/// Asks before doing something. `onConfirm` returns an error message to stay open, or null / '' when done.
Future<bool> confirm(BuildContext context, {required String title, required String message, String label = 'Confirm', bool danger = false, Future<String?> Function()? onConfirm}) async {
  final busy = ValueNotifier(false);
  final done = await showSheet<bool>(context, title: title, busy: busy, builder: (_) => _Confirm(message, label, danger, onConfirm, busy));
  return done == true;
}

class _Confirm extends StatefulWidget {
  final String message, label;
  final bool danger;
  final Future<String?> Function()? onConfirm;
  final ValueNotifier<bool> busy;
  const _Confirm(this.message, this.label, this.danger, this.onConfirm, this.busy);
  @override
  State<_Confirm> createState() => _ConfirmState();
}

class _ConfirmState extends State<_Confirm> {
  String error = '';
  bool busy = false;
  Future<void> go() async {
    if (widget.onConfirm == null) return Navigator.pop(context, true);
    setState(() => busy = widget.busy.value = true);
    final e = await widget.onConfirm!();
    widget.busy.value = false;
    if (!mounted) return;
    if (e == null || e.isEmpty) return Navigator.pop(context, true);
    setState(() {
      busy = false;
      error = e;
    });
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Muted(widget.message),
        if (error.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 14), child: Note(tone: 'error', text: error)),
        const Gap(22),
        ButtonPair(
          KButton('Cancel', kind: 'secondary', full: true, onTap: busy ? null : () => Navigator.pop(context, false)),
          KButton(widget.label, kind: widget.danger ? 'danger' : 'primary', full: true, loading: busy, onTap: go),
        ),
      ]);
}

OverlayEntry? _toast;
Timer? _toastTimer;

/// A short message above the bottom bar. tone: success · error · info
void toast(String tone, String text) {
  final overlay = rootKey.currentState?.overlay;
  if (overlay == null || text.isEmpty) return;
  _toastTimer?.cancel();
  _toast?.remove();
  final entry = _toast = OverlayEntry(
    builder: (context) {
      final c = context.c;
      final (icon, color) = switch (tone) { 'success' => (LucideIcons.circleCheck, c.primary), 'error' => (LucideIcons.circleAlert, KColors.danger), _ => (LucideIcons.info, c.accent) };
      return Positioned(
        left: 16,
        right: 16,
        bottom: 96 + MediaQuery.viewPaddingOf(context).bottom + MediaQuery.viewInsetsOf(context).bottom,
        child: IgnorePointer(
          child: Reveal(
            child: Semantics(
              liveRegion: true,
              child: Material(
                color: c.surface,
                elevation: 12,
                shadowColor: Colors.black54,
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: BorderSide(color: color.withValues(alpha: 0.4))),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(icon, size: 17, color: color), const Gap(10), Expanded(child: T(text, h: 1.35))]),
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
  overlay.insert(entry);
  _toastTimer = Timer(const Duration(milliseconds: 4500), () {
    entry.remove();
    if (_toast == entry) _toast = null;
  });
}

Future<void> copyText(String text, [String message = 'Copied.']) async {
  await Clipboard.setData(ClipboardData(text: text));
  toast('success', message);
}
