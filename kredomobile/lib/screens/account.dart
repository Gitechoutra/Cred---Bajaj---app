/// Getting in: sign up, sign in, forgotten password, the setup steps and the lock screen.
library;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart' show TextInput;

import '../config.dart';
import '../core/api.dart';
import '../core/biometric.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';

typedef _Note = ({String tone, String text});

/// The frame around the screens shown before sign-in.
class PlainPage extends StatelessWidget {
  final List<Widget> children;
  final String? backLabel;
  final String backTo;
  const PlainPage({super.key, required this.children, this.backLabel, this.backTo = '/'});
  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 14, 20, 32),
                keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
                children: [
                  Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
                    GestureDetector(onTap: () => context.go('/'), child: const Logo()),
                    if (backLabel != null) Flexible(child: KButton(backLabel!, kind: 'ghost', small: true, icon: LucideIcons.arrowLeft, onTap: () => context.canPop() ? context.pop() : context.go(backTo))),
                  ]),
                  const Gap(28),
                  ...children,
                ],
              ),
            ),
          ),
        ),
      );
}

class Resend extends StatelessWidget {
  final int cooldown;
  final VoidCallback? onTap;
  const Resend(this.cooldown, this.onTap, {super.key});
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 10),
        child: Wrap(alignment: WrapAlignment.center, crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Muted("Didn't get it? Check your spam folder, or "),
          cooldown > 0 ? Muted('resend in ${cooldown}s') : KButton('send a new code', kind: 'link', onTap: onTap),
        ]),
      );
}

// ── Sign up and sign in ──
class AuthScreen extends StatefulWidget {
  final String mode, referral;
  const AuthScreen({super.key, required this.mode, required this.referral});
  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> with Cooldown {
  late String mode = widget.mode == 'signin' ? 'signin' : 'register';
  late Map<String, String> form = {'referral_code': widget.referral.toUpperCase()};
  Map<String, String> errors = {};
  _Note? banner, codeNote;
  bool busy = false;
  String otp = '';
  Json? challenge; // set once a code has been asked for

  @override
  void initState() {
    super.initState();
    if (auth.notice.isNotEmpty) banner = (tone: 'warn', text: auth.notice);
  }

  void set(String k, String v) => setState(() {
        form[k] = v;
        errors.remove(k);
      });
  String val(String k) => form[k] ?? '';

  void backToSignIn(_Note? note) {
    startCooldown(0);
    setState(() {
      mode = 'signin';
      challenge = null;
      otp = '';
      errors = {};
      codeNote = null;
      form = {'email': val('email')};
      if (note != null) banner = note;
    });
  }

  void toCode(Json data, [_Note? note]) {
    startCooldown(data['resend_after'] ?? 60);
    setState(() {
      challenge = data;
      otp = '';
      errors = {};
      codeNote = note;
    });
  }

  Future<ApiResult> send(String path, Json body) async {
    setState(() {
      busy = true;
      banner = null;
      codeNote = null;
    });
    auth.notice = '';
    final r = await auth.publicPost(path, body);
    if (mounted) setState(() => busy = false);
    return r;
  }

  Future<void> submit() async {
    if (busy) return;
    final signIn = mode == 'signin';
    final errs = onlyErrors(signIn
        ? {'email': validateEmail(val('email')), 'password': val('password').isEmpty ? 'Enter your password.' : ''}
        : {
            'full_name': validateName(val('full_name')),
            'mobile_number': validateMobile(val('mobile_number')),
            'email': validateEmail(val('email')),
            'password': validatePassword(val('password')),
            'confirm_password': val('confirm_password').isEmpty ? 'Confirm your password.' : val('confirm_password') != val('password') ? 'Passwords do not match.' : '',
          });
    setState(() => errors = errs);
    if (errs.isNotEmpty) return;
    FocusScope.of(context).unfocus();
    final email = val('email').trim();
    final r = signIn
        ? await send('/authentication/login', {'email': email, 'password': val('password')})
        : await send('/authentication/register', {
            'full_name': val('full_name').trim(), 'mobile_number': val('mobile_number'), 'email': email,
            'password': val('password'), 'confirm_password': val('confirm_password'),
            if (val('referral_code').trim().isNotEmpty) 'referral_code': val('referral_code').trim(),
          });
    if (!mounted) return;
    if (r.ok) {
      TextInput.finishAutofillContext();
      return signIn ? auth.setSession(r.data) : toCode(r.data); // a phone confirmed before: email and password are enough
    }
    if (r.data['challenge_id'] != null) {
      if (r.code == 'NEW_DEVICE') return toCode(r.data);
      if (r.code == 'EMAIL_NOT_VERIFIED') return toCode(r.data, (tone: 'warn', text: r.message));
      // The password was right but the email didn't go out: allow another try at once.
      if (r.code == 'EMAIL_SEND_FAILED') return toCode({'challenge_id': r.data['challenge_id'], 'resend_after': 0}, (tone: 'error', text: r.message));
    }
    setState(() => r.errors.isNotEmpty ? errors = r.errors : banner = (tone: 'error', text: r.message));
  }

  Future<void> verify([String? code]) async {
    if (busy || challenge == null) return;
    final v = code ?? otp, m = validateOtp(v);
    if (m.isNotEmpty) return setState(() => errors = {'otp': m});
    final r = await send('/authentication/register/verify', {'challenge_id': challenge!['challenge_id'], 'otp': v});
    if (!mounted) return;
    if (r.ok) return auth.setSession(r.data);
    if (r.code == 'VERIFICATION_RESTART') return backToSignIn((tone: 'warn', text: r.message));
    setState(() {
      otp = '';
      if (['OTP_EXPIRED', 'OTP_ATTEMPTS_EXCEEDED', 'OTP_NOT_SENT'].contains(r.code)) {
        errors = {};
        codeNote = (tone: 'warn', text: r.message);
      } else {
        errors = {'otp': r.message};
      }
    });
  }

  Future<void> resend() async {
    if (busy || cooldown > 0) return;
    final r = await send('/authentication/register/resend', {'challenge_id': challenge!['challenge_id']});
    if (!mounted) return;
    if (r.ok) return toCode(r.data, (tone: 'success', text: 'A new 6-digit code has been sent. Earlier codes no longer work.'));
    if (r.code == 'VERIFICATION_RESTART') return backToSignIn((tone: 'warn', text: r.message));
    if (r.code == 'OTP_COOLDOWN') startCooldown(r.data['retry_after'] ?? 60);
    if (r.code == 'EMAIL_SEND_FAILED') startCooldown(0);
    setState(() {
      otp = '';
      errors = {};
      codeNote = (tone: 'error', text: r.message);
    });
  }

  @override
  Widget build(BuildContext context) {
    if (challenge != null) return _code(context);
    final reg = mode == 'register';
    Widget field(String k, String label, {String? hint, String? placeholder, bool secret = false, bool optional = false, TextInputType? type, List<String>? fill, bool upper = false, int? max, Widget? prefix, RegExp? allow, bool last = false}) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: KField(key: ValueKey('$mode$k'), label: label, hint: hint, placeholder: placeholder, secret: secret, optional: optional, keyboard: type, autofill: fill, upper: upper, maxLength: max, prefix: prefix, allow: allow,
            error: errors[k], value: val(k), onChanged: (v) => set(k, v), onSubmit: last ? submit : null));
    return PlainPage(children: [
      Heading(reg ? 'Create your account' : 'Welcome back', size: 28),
      const Gap(8),
      Muted(reg ? "Start with a few details and choose a password. We'll email you a 6-digit code to verify your address." : 'Sign in with your email and password.', size: 15),
      const Gap(22),
      Segmented(full: true, value: mode, tabs: const [('register', 'Create account'), ('signin', 'Sign in')], onChanged: (m) => setState(() {
        mode = m;
        errors = {};
        banner = null;
        form = {'email': val('email'), 'referral_code': val('referral_code')};
      })),
      if (banner != null) Padding(padding: const EdgeInsets.only(top: 18), child: Note(tone: banner!.tone, text: banner!.text)),
      const Gap(22),
      AutofillGroup(
        child: Column(children: [
          if (reg) ...[
            field('full_name', 'Full name', placeholder: 'As on your bank records', type: TextInputType.name, fill: const [AutofillHints.name], max: 80),
            field('mobile_number', 'Mobile number', hint: 'Card-linking codes are sent to this number.', placeholder: '98765 43210', type: TextInputType.phone, fill: const [AutofillHints.telephoneNumberNational], max: 14, allow: RegExp(r'[\d\s+-]'),
                prefix: const Center(widthFactor: 1, child: Padding(padding: EdgeInsets.only(left: 16, right: 6), child: Muted('+91', size: 15, w: 500)))),
          ],
          field('email', 'Email address', placeholder: 'you@example.com', type: TextInputType.emailAddress, fill: [reg ? AutofillHints.email : AutofillHints.username]),
          field('password', 'Password', secret: true, max: 128, placeholder: reg ? 'Choose a password' : 'Your password', hint: reg ? 'At least 8 characters, with a letter and a number.' : null, fill: [reg ? AutofillHints.newPassword : AutofillHints.password], last: !reg),
          if (reg) ...[
            field('confirm_password', 'Confirm password', secret: true, max: 128, placeholder: 'Type it again', fill: const [AutofillHints.newPassword]),
            field('referral_code', 'Referral code', optional: true, upper: true, max: 12, last: true),
          ],
        ]),
      ),
      if (!reg) Align(alignment: Alignment.centerRight, child: KButton('Forgot password?', kind: 'link', onTap: () => context.push('/forgot-password'))),
      const Gap(6),
      KButton(reg ? 'Create account' : 'Continue', large: true, full: true, loading: busy, onTap: submit),
      const Gap(20),
      Muted(reg ? 'Already registered? Use the Sign in tab.' : 'Your email is verified once, when you create your account. After that you only need a code on a new device.', size: 12),
      Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
        Muted(reg ? 'By creating an account you agree to our ' : 'See our ', size: 12),
        KButton('Terms of Service', kind: 'link', onTap: () => context.push('/terms')),
        const Muted(' and ', size: 12),
        KButton('Privacy Policy', kind: 'link', onTap: () => context.push('/privacy')),
      ]),
    ]);
  }

  Widget _code(BuildContext context) {
    final c = challenge!, device = c['purpose'] == 'DEVICE', length = (toNum(c['code_length']) ?? 6).toInt();
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (done, _) => done ? null : backToSignIn(null),
      child: PlainPage(children: [
        Align(alignment: Alignment.centerLeft, child: KButton('Back to sign in', kind: 'link', icon: LucideIcons.arrowLeft, onTap: () => backToSignIn(null))),
        const Gap(10),
        Heading(device ? "Confirm it's you" : 'Verify your email', size: 28),
        const Gap(8),
        Mixed([
          device ? "You're signing in on a new device, so we've emailed a 6-digit code to" : 'A 6-digit verification code has been sent to your registered email address',
          if (c['email'] != null) ...[' ', B('${c['email']}')],
          ". It's valid for 5 minutes. You only need to do this once${device ? ' on this device' : ''}.",
        ], size: 15),
        if (codeNote != null) Padding(padding: const EdgeInsets.only(top: 18), child: Note(tone: codeNote!.tone, text: codeNote!.text)),
        DevCode(c),
        const Gap(24),
        FieldShell(error: errors['otp'], child: OtpInput(value: otp, length: length, enabled: !busy, error: errors['otp'] != null, label: '6-digit verification code', onComplete: verify, onChanged: (v) => setState(() {
          otp = v;
          errors = {};
        }))),
        const Gap(18),
        KButton('Verify and continue', large: true, full: true, loading: busy, onTap: otp.length != length ? null : verify),
        Resend(cooldown, busy ? null : resend),
      ]),
    );
  }
}

// ── Forgotten password: email → code and new password → done ──
class ForgotScreen extends StatefulWidget {
  const ForgotScreen({super.key});
  @override
  State<ForgotScreen> createState() => _ForgotScreenState();
}

class _ForgotScreenState extends State<ForgotScreen> with Cooldown {
  String step = 'email', email = '', otp = '', password = '', again = '';
  Json? req;
  Map<String, String> errors = {};
  _Note? note;
  bool busy = false;

  Future<ApiResult> send(String path, Json body) async {
    setState(() {
      busy = true;
      note = null;
    });
    final r = await auth.publicPost('/authentication/password/$path', body);
    if (mounted) setState(() => busy = false);
    return r;
  }

  Future<void> sendCode() async {
    if (busy) return;
    final m = validateEmail(email);
    setState(() => errors = onlyErrors({'email': m}));
    if (m.isNotEmpty) return;
    final r = await send('forgot', {'email': email.trim()});
    if (!mounted) return;
    if (!r.ok) return setState(() => r.errors.isNotEmpty ? errors = r.errors : note = (tone: 'error', text: r.message));
    startCooldown(r.data['resend_after'] ?? 60);
    setState(() {
      req = r.data;
      step = 'reset';
      otp = '';
    });
  }

  Future<void> resend() async {
    if (busy || cooldown > 0) return;
    final r = await send('resend', {'reset_id': req!['reset_id']});
    if (!mounted) return;
    if (r.ok) startCooldown(r.data['resend_after'] ?? 60);
    if (r.code == 'OTP_COOLDOWN') startCooldown(r.data['retry_after'] ?? 60);
    setState(() {
      if (r.ok) {
        req = r.data;
        otp = '';
        note = (tone: 'success', text: 'A new code has been sent. Earlier codes no longer work.');
      } else {
        if (r.code == 'RESET_INVALID') step = 'email';
        note = (tone: 'error', text: r.message);
      }
    });
  }

  Future<void> reset() async {
    if (busy) return;
    final p = validatePassword(password);
    final errs = onlyErrors({'otp': otp.length != 6 ? 'Enter the 6-digit code.' : '', 'password': p, 'confirm_password': p.isEmpty && again != password ? 'Passwords do not match.' : ''});
    setState(() => errors = errs);
    if (errs.isNotEmpty) return;
    final r = await send('reset', {'reset_id': req!['reset_id'], 'otp': otp, 'password': password, 'confirm_password': again});
    if (!mounted) return;
    setState(() {
      if (r.ok) {
        step = 'done';
      } else if (r.code == 'RESET_INVALID') {
        step = 'email';
        note = (tone: 'warn', text: r.message);
      } else if (r.errors.isNotEmpty) {
        errors = r.errors;
      } else {
        note = (tone: r.code == 'OTP_EXPIRED' || r.code == 'OTP_ATTEMPTS_EXCEEDED' ? 'warn' : 'error', text: r.message);
      }
      if (r.code.startsWith('OTP_')) otp = '';
    });
  }

  @override
  Widget build(BuildContext context) {
    void signIn() => context.go('/welcome?mode=signin');
    if (step == 'done') {
      return PlainPage(children: [
        const Center(child: StatusMark('success', size: 76)),
        const Gap(8),
        const Center(child: Heading('Password changed', size: 24)),
        const Gap(8),
        const Muted('For your security, every device has been signed out. Sign in with your new password.', align: TextAlign.center),
        const Gap(24),
        KButton('Sign in', large: true, full: true, onTap: signIn),
      ]);
    }
    final first = step == 'email';
    return PlainPage(backLabel: 'Back to sign in', backTo: '/welcome?mode=signin', children: [
      const Align(alignment: Alignment.centerLeft, child: IconTile(LucideIcons.keyRound, size: 46)),
      const Gap(14),
      Heading(first ? 'Forgot your password?' : 'Choose a new password', size: 24),
      const Gap(6),
      first ? const Muted("Enter the email address of your account and we'll send you a 6-digit code.") : Mixed(['${req?['message'] ?? ''} ', if (req?['email'] != null) B('${req!['email']}')]),
      if (note != null) Padding(padding: const EdgeInsets.only(top: 16), child: Note(tone: note!.tone, text: note!.text)),
      if (!first) DevCode(req),
      const Gap(20),
      if (first) ...[
        KField(label: 'Email address', placeholder: 'you@example.com', keyboard: TextInputType.emailAddress, autofill: const [AutofillHints.email], error: errors['email'], value: email, onSubmit: sendCode, onChanged: (v) => setState(() {
          email = v;
          errors = {};
        })),
        const Gap(18),
        KButton('Send code', large: true, full: true, loading: busy, onTap: sendCode),
      ] else ...[
        FieldShell(error: errors['otp'], child: OtpInput(value: otp, enabled: !busy, error: errors['otp'] != null, onChanged: (v) => setState(() {
          otp = v;
          errors.remove('otp');
        }))),
        const Gap(16),
        KField(label: 'New password', secret: true, maxLength: 128, hint: 'At least 8 characters, with a letter and a number.', autofill: const [AutofillHints.newPassword], error: errors['password'], value: password, onChanged: (v) => setState(() {
          password = v;
          errors.remove('password');
        })),
        const Gap(16),
        KField(label: 'Confirm new password', secret: true, maxLength: 128, autofill: const [AutofillHints.newPassword], error: errors['confirm_password'], value: again, onSubmit: reset, onChanged: (v) => setState(() {
          again = v;
          errors.remove('confirm_password');
        })),
        const Gap(20),
        KButton('Change password', large: true, full: true, loading: busy, onTap: reset),
        Resend(cooldown, busy ? null : resend),
      ],
    ]);
  }
}

// ── Setup: account → card → security → done ──
const setupSteps = ['account', 'card', 'security'];

class OnboardingScreen extends StatelessWidget {
  final String step;
  const OnboardingScreen({super.key, required this.step});
  @override
  Widget build(BuildContext context) {
    final ob = auth.onboarding;
    if (auth.user == null) return const Scaffold();
    void go(String s) => context.go(s == 'dashboard' ? '/dashboard' : '/onboarding/$s');
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 10, 10, 6),
            child: Row(children: [const Logo(), const Spacer(), KButton('Sign out', kind: 'ghost', small: true, icon: LucideIcons.logOut, onTap: auth.logout)]),
          ),
          Padding(padding: const EdgeInsets.fromLTRB(20, 4, 20, 14), child: _Progress((ob['steps'] as Map? ?? const {}).cast<String, dynamic>(), step == 'done' ? 'dashboard' : step, ob['complete'] == true)),
          Divider(height: 1, color: context.c.line),
          Expanded(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 560),
                child: ListView(
                  key: ValueKey(step),
                  padding: const EdgeInsets.fromLTRB(20, 24, 20, 32),
                  children: [Reveal(child: switch (step) { 'card' => _CardStep(go), 'security' => _SecurityStep(go), 'done' => _DoneStep(go), _ => _AccountStep(go) })],
                ),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}

class _Progress extends StatelessWidget {
  final Json steps;
  final String viewing;
  final bool complete;
  const _Progress(this.steps, this.viewing, this.complete);
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    const all = [('account', 'Account'), ('card', 'Card'), ('security', 'Security'), ('dashboard', 'Dashboard')];
    return Row(children: [
      for (final (i, s) in all.indexed) ...[
        Builder(builder: (_) {
          final state = s.$1 == 'dashboard' ? (complete ? 'CURRENT' : 'PENDING') : '${steps[s.$1] ?? 'PENDING'}';
          final done = state == 'DONE' || state == 'SKIPPED', now = state == 'CURRENT', seen = viewing == s.$1;
          return Semantics(
            label: '${s.$2}: ${done ? (state == 'SKIPPED' ? 'skipped' : 'completed') : now ? 'current step' : 'not started'}',
            excludeSemantics: true,
            child: Column(children: [
              AnimatedContainer(
                duration: const Duration(milliseconds: 300),
                width: 34,
                height: 34,
                alignment: Alignment.center,
                decoration: BoxDecoration(shape: BoxShape.circle, color: done ? c.primary : now ? c.accentSoft : c.surface, border: Border.all(width: 2, color: done || now ? c.primary : c.lineStrong)),
                child: done ? Icon(LucideIcons.check, size: 16, color: c.onPrimary) : T(two(i + 1), size: 12, w: 700, color: now ? c.accent : c.subtle),
              ),
              const Gap(4),
              T(s.$2, size: 11, w: 600, color: seen ? c.fg : c.muted),
            ]),
          );
        }),
        if (i < all.length - 1)
          Expanded(child: Container(height: 2, margin: const EdgeInsets.fromLTRB(4, 0, 4, 18), color: ['DONE', 'SKIPPED'].contains(steps[s.$1]) ? c.primary : c.line)),
      ],
    ]);
  }
}

Widget _stepHead(BuildContext context, String eyebrow, String title, [String? text]) => Padding(
      padding: const EdgeInsets.only(bottom: 22),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        T(eyebrow.toUpperCase(), size: 12, w: 700, ls: 1.6, color: context.c.accent),
        const Gap(6),
        Heading(title, size: 27),
        if (text != null) Padding(padding: const EdgeInsets.only(top: 8), child: Muted(text, size: 15)),
      ]),
    );

typedef _Go = void Function(String step);

class _AccountStep extends StatefulWidget {
  final _Go go;
  const _AccountStep(this.go);
  @override
  State<_AccountStep> createState() => _AccountStepState();
}

class _AccountStepState extends State<_AccountStep> with Cooldown {
  bool editing = false, busy = false;
  late String name = '${auth.user?['full_name'] ?? ''}';
  String email = '', otp = '', error = '';
  Map<String, String> errors = {};
  Json? sent;

  Future<void> save() async {
    final errs = onlyErrors({'full_name': validateName(name), 'email': validateEmail(email)});
    setState(() => errors = errs);
    if (errs.isNotEmpty || busy) return;
    setState(() {
      busy = true;
      error = '';
    });
    final r = await auth.api('/authentication/me', method: 'PATCH', body: {'full_name': name.trim(), 'email': email.trim()});
    if (r.ok) await auth.refreshUser();
    if (!mounted) return;
    setState(() {
      busy = false;
      if (r.ok) {
        editing = false;
        sent = null;
      } else {
        r.errors.isNotEmpty ? errors = r.errors : error = r.message;
      }
    });
  }

  Future<void> send() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = '';
    });
    final r = await auth.post('/authentication/email/send');
    if (r.code == 'ALREADY_VERIFIED') {
      await auth.refreshUser();
      return widget.go('card');
    }
    if (!mounted) return;
    if (r.ok) startCooldown(r.data['resend_after'] ?? 30);
    if (r.code == 'OTP_COOLDOWN') startCooldown(r.data['retry_after'] ?? 30);
    setState(() {
      busy = false;
      if (r.ok) {
        sent = r.data;
        otp = '';
      } else {
        error = r.message;
      }
    });
  }

  Future<void> verify([String? code]) async {
    if (busy) return;
    final v = code ?? otp, m = validateOtp(v);
    if (m.isNotEmpty) return setState(() => error = m);
    setState(() {
      busy = true;
      error = '';
    });
    final r = await auth.post('/authentication/email/verify', {'otp': v});
    if (r.ok) {
      await auth.refreshUser();
      return widget.go('card');
    }
    if (!mounted) return;
    final left = toNum(r.data['attempts_remaining']) ?? 0;
    setState(() {
      busy = false;
      otp = '';
      error = r.code == 'OTP_INVALID' && left > 0 ? 'Incorrect code. ${plural(left, 'attempt')} left.' : r.message;
    });
  }

  @override
  Widget build(BuildContext context) {
    final u = auth.user ?? const {}, ob = auth.onboarding;
    if (ob['steps']?['account'] == 'DONE' && !editing) {
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _stepHead(context, 'Step 01 · Account', 'Your account is verified'),
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [Icon(LucideIcons.badgeCheck, color: context.c.primary), const Gap(10), const T('Email address verified', w: 600)]),
            const Gap(8),
            KRow('Name', '${u['full_name']}'),
            KRow('Mobile', '${u['mobile_number']}'),
            KRow('Email', '${u['email']}'),
            const Gap(16),
            KButton('Continue', trailing: LucideIcons.arrowRight, full: true, onTap: () => widget.go('${ob['next_step']}')),
          ]),
        ),
      ]);
    }
    final profile = editing || '${u['full_name'] ?? ''}'.isEmpty || '${u['email'] ?? ''}'.isEmpty;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _stepHead(context, 'Step 01 · Account', profile ? 'Complete your profile' : 'Verify your email', profile ? 'Add your name and email, then verify the email.' : 'Confirm your email address with a 6-digit code.'),
      KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [Icon(LucideIcons.smartphone, size: 16, color: context.c.muted), const Gap(8), Mixed(['Mobile ', B('${u['mobile_number']}')])]),
          const Gap(18),
          if (error.isNotEmpty && (profile || sent == null)) Padding(padding: const EdgeInsets.only(bottom: 14), child: Note(tone: 'error', text: error)),
          if (profile) ...[
            KField(label: 'Full name', value: name, error: errors['full_name'], autofill: const [AutofillHints.name], onChanged: (v) => setState(() {
              name = v;
              errors.remove('full_name');
            })),
            const Gap(16),
            KField(label: 'Email address', value: email, error: errors['email'], keyboard: TextInputType.emailAddress, autofill: const [AutofillHints.email], onSubmit: save, onChanged: (v) => setState(() {
              email = v;
              errors.remove('email');
            })),
            const Gap(18),
            KButton('Save and verify email', trailing: LucideIcons.arrowRight, full: true, loading: busy, onTap: save),
          ] else ...[
            Note(icon: LucideIcons.mail, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Mixed([sent != null ? 'We sent a 6-digit code to ' : "We'll send a 6-digit code to ", B('${sent?['email'] ?? u['email']}'), '.']),
              KButton('Change email', kind: 'link', onTap: () => setState(() => editing = true)),
            ])),
            DevCode(sent),
            const Gap(16),
            if (sent == null)
              KButton(cooldown > 0 ? 'Send code in ${cooldown}s' : 'Send verification code', full: true, loading: busy, onTap: cooldown > 0 ? null : send)
            else ...[
              FieldShell(error: error, child: OtpInput(value: otp, enabled: !busy, error: error.isNotEmpty, label: 'Email verification code', onComplete: verify, onChanged: (v) => setState(() {
                otp = v;
                error = '';
              }))),
              const Gap(14),
              KButton('Verify email', full: true, loading: busy, onTap: otp.length != 6 ? null : verify),
              Resend(cooldown, busy ? null : send),
            ],
          ],
        ]),
      ),
    ]);
  }
}

class _CardStep extends StatefulWidget {
  final _Go go;
  const _CardStep(this.go);
  @override
  State<_CardStep> createState() => _CardStepState();
}

class _CardStepState extends State<_CardStep> {
  Json? linked;
  bool skipping = false;
  String error = '';

  Future<void> skip() async {
    setState(() {
      skipping = true;
      error = '';
    });
    final r = await auth.post('/onboarding/card/skip');
    if (!r.ok) {
      if (mounted) {
        setState(() {
          skipping = false;
          error = r.message;
        });
      }
      return;
    }
    await auth.refreshUser();
    widget.go('${r.data['next_step']}');
  }

  @override
  Widget build(BuildContext context) {
    final ob = auth.onboarding, smsOff = ob['sms_available'] == false, done = ob['steps']?['card'] == 'DONE';
    Widget body;
    if (linked != null) {
      body = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Note(tone: 'success', title: 'Card linked', text: 'Your ${linked!['provider']['short_name']} card ${linked!['masked_number']} is now linked.'),
        const Gap(18),
        CardFace.of(linked!, holder: '${auth.user?['full_name'] ?? ''}'),
        const Gap(14),
        Muted('${linked!['verification_label'] ?? ''}'),
        const Gap(18),
        KButton('Continue to security', trailing: LucideIcons.arrowRight, large: true, full: true, onTap: () => widget.go('security')),
      ]);
    } else if (done) {
      body = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Note(tone: 'success', title: 'Your card is linked'),
        const Gap(16),
        KButton('Continue', trailing: LucideIcons.arrowRight, full: true, onTap: () => widget.go('${ob['next_step']}')),
      ]);
    } else if (smsOff) {
      body = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Note(title: "Card linking isn't available yet", text: "Linking a card needs an SMS one-time password, which isn't switched on for Kredo yet. Continue without a card — you can link one later from Cards."),
        const Gap(16),
        KButton('Continue without a card', trailing: LucideIcons.arrowRight, large: true, full: true, loading: skipping, onTap: skip),
      ]);
    } else {
      body = CardLinker(onLinked: (card) {
        setState(() => linked = card);
        auth.refreshUser();
      });
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _stepHead(context, 'Step 02 · Card', 'Link your credit card', "Select the bank or card provider where you have a credit card. We'll verify it with an OTP to your mobile. You can also do this later."),
      KCard(child: body),
      if (error.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 14), child: Note(tone: 'error', text: error)),
      if (linked == null && !done && !smsOff) Padding(padding: const EdgeInsets.only(top: 14), child: Center(child: KButton("Skip for now — I'll link a card later", kind: 'ghost', small: true, loading: skipping, onTap: skip))),
    ]);
  }
}

/// Saving the MPIN completes setup on the server, so the profile is re-read only on "Finish setup". Otherwise the page would
/// move on before the customer could turn on fingerprint unlock.
class _SecurityStep extends StatefulWidget {
  final _Go go;
  const _SecurityStep(this.go);
  @override
  State<_SecurityStep> createState() => _SecurityStepState();
}

class _SecurityStepState extends State<_SecurityStep> {
  late bool mpin = auth.onboarding['steps']?['security'] == 'DONE', bio = auth.user?['biometric_enabled'] == true;
  bool finishing = false;

  Future<void> finish() async {
    setState(() => finishing = true);
    final r = await auth.refreshUser();
    if (!mounted) return;
    setState(() => finishing = false);
    r.ok ? widget.go('done') : toast('error', r.message);
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _stepHead(context, 'Step 03 · Security', 'Set up app security', 'Your MPIN locks the app on every device. Add biometrics for faster unlocking where your device supports it.'),
        KCard(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              const IconTile(LucideIcons.keyRound),
              const Gap(12),
              const Expanded(child: T('4-digit MPIN', w: 700, size: 16)),
              Pill(mpin ? 'Created' : 'Required', tone: mpin ? 'success' : 'neutral'),
            ]),
            const Gap(20),
            if (mpin)
              const Note(tone: 'success', title: 'Your MPIN is set', text: "You'll use it to unlock Kredo. You can change it later in Settings.")
            else
              MpinCreator(onSaved: () => setState(() => mpin = true)),
          ]),
        ),
        const Gap(16),
        KCard(child: BiometricSetup(enabled: bio, blocked: mpin ? null : 'Available once your MPIN is created — the MPIN stays as your fallback.', onEnabled: () => setState(() => bio = true))),
        const Gap(22),
        KButton('Finish setup', trailing: LucideIcons.arrowRight, large: true, full: true, loading: finishing, onTap: mpin ? finish : null),
        const Gap(8),
        if (!mpin) const Muted('Create your MPIN to continue.', align: TextAlign.center) else if (!bio) const Muted('You can enable biometrics later in Settings.', align: TextAlign.center),
      ]);
}

class _DoneStep extends StatelessWidget {
  final _Go go;
  const _DoneStep(this.go);
  @override
  Widget build(BuildContext context) {
    final s = (auth.onboarding['steps'] as Map? ?? const {});
    final items = [
      (LucideIcons.userRound, 'Account created and email verified', s['account'] == 'DONE'),
      (LucideIcons.creditCard, 'Credit card linked', s['card'] == 'DONE'),
      (LucideIcons.fingerprintPattern, auth.user?['biometric_enabled'] == true ? 'MPIN and biometrics set up' : 'MPIN set up', s['security'] == 'DONE'),
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Center(child: StatusMark('success')),
      const Gap(8),
      const Center(child: Heading("You're all set!", size: 30)),
      const Gap(6),
      Muted('Welcome to your finance dashboard, ${auth.firstName}.', size: 15, align: TextAlign.center),
      const Gap(24),
      KCard(child: Column(children: [
        for (final i in items)
          if (i.$3) Padding(padding: const EdgeInsets.symmetric(vertical: 7), child: Row(children: [IconTile(i.$1, size: 38), const Gap(12), Expanded(child: T(i.$2, w: 500))])),
      ])),
      const Gap(24),
      KButton('Go to dashboard', trailing: LucideIcons.arrowRight, large: true, full: true, onTap: () => go('dashboard')),
    ]);
  }
}

// ── Lock screen ──
/// Shown when the app opens and after it has been idle. The page behind stays where it was.
class LockScreen extends StatefulWidget {
  const LockScreen({super.key});
  @override
  State<LockScreen> createState() => _LockScreenState();
}

class _LockScreenState extends State<LockScreen> {
  String pin = '', error = '';
  bool busy = false, bio = false;
  int shake = 0;

  @override
  void initState() {
    super.initState();
    if (auth.lockInfo?['biometric_enabled'] == true) {
      Future.wait([Biometric.available(), Biometric.hasKey()]).then((v) {
        if (!mounted || !v[0] || !v[1]) return;
        setState(() => bio = true);
        withFinger(); // offered once by itself, like a bank's app
      });
    }
  }

  Future<void> run(Future<ApiResult> Function() check) async {
    setState(() {
      busy = true;
      error = '';
    });
    final r = await check();
    if (!mounted) return;
    final left = toNum(r.data['attempts_remaining']);
    setState(() {
      busy = false;
      pin = '';
      if (!r.ok) {
        if (r.status != 1) shake++;
        error = left != null ? 'Incorrect MPIN. ${plural(left, 'attempt')} left before you are signed out.' : r.message;
      }
    });
  }

  void withFinger() => run(auth.unlockWithBiometric);

  @override
  Widget build(BuildContext context) {
    final info = auth.lockInfo ?? const {}, first = '${info['full_name'] ?? ''}'.split(' ').first;
    return Material(
      color: context.c.page,
      child: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Column(children: [
              const Logo(),
              const Gap(26),
              const IconTile(LucideIcons.lock, size: 56),
              const Gap(14),
              T(first.isEmpty ? 'Welcome back' : 'Welcome back, $first', size: 24, w: 700, ls: -.5, align: TextAlign.center),
              const Gap(4),
              Muted('Enter your 4-digit MPIN to unlock${info['mobile_number'] != null ? ' (${info['mobile_number']})' : ''}', align: TextAlign.center),
              const Gap(26),
              PinPad(value: pin, enabled: !busy, shake: shake, onBiometric: bio ? withFinger : null, onComplete: (v) => run(() => auth.unlockWithMpin(v)), onChanged: (v) => setState(() {
                pin = v;
                if (v.isNotEmpty) error = '';
              })),
              const Gap(10),
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 44, maxWidth: 320),
                child: Center(child: busy ? const Loading(label: 'Checking') : Semantics(liveRegion: true, child: T(error, color: context.c.dangerFg, align: TextAlign.center))),
              ),
              KButton('Not you? Sign in again', kind: 'link', onTap: auth.logout),
            ]),
          ),
        ),
      ),
    );
  }
}

/// No answer from the server. In a test build the computer's address can be changed here.
class UnreachableScreen extends StatefulWidget {
  const UnreachableScreen({super.key});
  @override
  State<UnreachableScreen> createState() => _UnreachableScreenState();
}

class _UnreachableScreenState extends State<UnreachableScreen> {
  String address = auth.client.server, error = '';

  Future<void> retry() async {
    if (canChangeServer) {
      final origin = cleanServer(address);
      if (origin == null) return setState(() => error = 'Enter an https address, like $defaultServer');
      await auth.client.setServer(origin);
    }
    await auth.boot();
  }

  @override
  Widget build(BuildContext context) => PlainPage(children: [
        const Align(alignment: Alignment.centerLeft, child: IconTile(LucideIcons.wifiOff, size: 52)),
        const Gap(16),
        const Heading("Can't reach Kredo", size: 26),
        const Gap(8),
        const Muted('Check your internet connection, then try again.', size: 15),
        if (canChangeServer) ...[
          const Gap(20),
          const Note(icon: LucideIcons.flaskConical, title: 'Test version', text: 'This version uses the Kredo running on your computer. The computer must be on, Kredo must be started, and the phone must be on the same Wi-Fi.'),
          const Gap(18),
          KField(label: 'Computer address', value: address, error: error, keyboard: TextInputType.url, onSubmit: retry, onChanged: (v) => setState(() {
            address = v;
            error = '';
          })),
        ],
        const Gap(20),
        KButton('Try again', icon: LucideIcons.refreshCw, large: true, full: true, onTap: retry),
      ]);
}

/// "192.168.1.5" or "https://192.168.1.5:8443/" → an https origin, or null when it isn't one.
String? cleanServer(String raw) {
  var s = raw.trim();
  if (s.isEmpty) return null;
  if (!s.contains('://')) s = 'https://$s';
  final u = Uri.tryParse(s);
  if (u == null || u.scheme != 'https' || u.host.isEmpty || u.userInfo.isNotEmpty) return null;
  final ip = RegExp(r'^\d+(\.\d+){3}$').hasMatch(u.host);
  final port = u.hasPort ? u.port : ip ? 8443 : 443;
  return 'https://${u.host}${port == 443 ? '' : ':$port'}';
}
