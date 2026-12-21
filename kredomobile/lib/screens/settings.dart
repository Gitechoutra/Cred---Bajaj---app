/// Settings: profile, security, notifications and account.
library;

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../core/validation.dart';
import '../config.dart';
import '../ui/kit.dart';
import '../ui/parts.dart';
import '../ui/shared.dart';
import 'cards.dart' show FormKit, SheetForm;
import 'home.dart' show ThemePicker;
import 'welcome.dart' show LegalLinks;

const _sections = [('profile', 'Profile'), ('security', 'Security'), ('notifications', 'Alerts'), ('account', 'Account')];

class SettingsScreen extends StatefulWidget {
  final String section;
  const SettingsScreen({super.key, this.section = ''});
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late String tab = _sections.any((s) => s.$1 == widget.section) ? widget.section : 'profile';

  @override
  void didUpdateWidget(SettingsScreen old) {
    super.didUpdateWidget(old);
    if (widget.section != old.section && _sections.any((s) => s.$1 == widget.section)) tab = widget.section;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: auth,
        builder: (context, _) => KPage(
          back: ('/dashboard', 'Home'),
          title: 'Settings',
          text: 'Manage your profile, security, notifications and account.',
          onRefresh: () async {
            await auth.refreshUser();
            app.reload();
          },
          children: [
            Segmented(value: tab, tabs: _sections, full: true, onChanged: (v) => setState(() => tab = v)),
            if (auth.user != null)
              KeyedSubtree(
                key: ValueKey(tab),
                child: switch (tab) { 'security' => const _Security(), 'notifications' => const _Alerts(), 'account' => const _Account(), _ => const _Profile() },
              ),
          ],
        ),
      );
}

Widget _section(String title, String text, List<Widget> children) => KCard(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Heading(title), Muted(text), const Gap(16), ...children]));

// ── Profile ──
class _Profile extends StatelessWidget {
  const _Profile();

  @override
  Widget build(BuildContext context) {
    final u = auth.user!, mobile = '${u['mobile_number'] ?? ''}', verified = u['mobile_verified'] == true;
    void number(bool change) {
      final busy = ValueNotifier(false);
      showSheet<void>(context, title: change ? (mobile.isEmpty ? 'Add mobile number' : 'Change mobile number') : 'Verify mobile number', busy: busy, builder: (_) => _MobileForm(change, busy));
    }

    return _section('Profile', 'Your name, mobile number and email.', [
      KRow('Name', '${u['full_name'] ?? '—'}'),
      KRow('Mobile', Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [T(mobile.isEmpty ? 'Not added' : mobile), if (mobile.isNotEmpty) Pill(verified ? 'Verified' : 'Not verified', tone: verified ? 'success' : 'warning')])),
      Row(mainAxisAlignment: MainAxisAlignment.end, children: [if (mobile.isNotEmpty && !verified) ...[KButton('Verify', kind: 'link', onTap: () => number(false)), const Gap(16)], KButton(mobile.isEmpty ? 'Add' : 'Change', kind: 'link', onTap: () => number(true))]),
      KRow('Email', Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [T('${u['email'] ?? '—'}', align: TextAlign.right), if (u['email_verified'] == true) const Pill('Verified', tone: 'success')])),
      KRow('Member since', fmtDate(u['created_on'])),
      const Gap(12),
      Align(alignment: Alignment.centerLeft, child: KButton('Edit profile', kind: 'secondary', small: true, icon: LucideIcons.pencil, onTap: () {
        final busy = ValueNotifier(false);
        showSheet<void>(context, title: 'Edit profile', busy: busy, builder: (_) => _ProfileForm(busy));
      })),
    ]);
  }
}

class _ProfileForm extends SheetForm {
  const _ProfileForm(super.busy);
  @override
  State<_ProfileForm> createState() => _ProfileFormState();
}

class _ProfileFormState extends State<_ProfileForm> with FormKit {
  String name = '${auth.user!['full_name'] ?? ''}', email = '';

  Future<void> save() async {
    final e = onlyErrors({'full_name': validateName(name), 'email': email.trim().isEmpty ? '' : validateEmail(email)});
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    final mail = email.trim();
    if (mail.isNotEmpty && !await confirm(context, title: 'Change your email?', label: 'Change email', message: "You'll need to verify the new address with a code before you can use the dashboard again.")) return;
    // Leaving the email out keeps the current (verified) address.
    final r = await run(() => auth.api('/authentication/me', method: 'PATCH', body: {'full_name': name.trim(), if (mail.isNotEmpty) 'email': mail}));
    if (!r.ok || !mounted) return;
    Navigator.pop(context);
    toast('success', mail.isNotEmpty ? 'Saved. Verify your new email to continue.' : 'Profile updated.');
    await auth.refreshUser();
  }

  @override
  Widget build(BuildContext context) => form([
        KField(label: 'Full name', maxLength: 100, autofill: const [AutofillHints.name], value: name, error: errors['full_name'], onChanged: (v) => setState(() {
          name = v;
          errors.remove('full_name');
        })),
        KField(label: 'New email address', optional: true, hint: 'Current: ${auth.user?['email'] ?? '—'}. Leave empty to keep it.', keyboard: TextInputType.emailAddress, value: email, error: errors['email'], onChanged: (v) => setState(() {
          email = v;
          errors.remove('email');
        })),
        const Muted('To change your mobile number, use Change next to it — the new number is verified with an SMS code.', size: 12),
        ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton('Save', full: true, loading: working.isNotEmpty, onTap: save)),
      ]);
}

/// Verify the mobile number on file, or add / change it, always with an SMS code to that number.
class _MobileForm extends SheetForm {
  final bool change;
  const _MobileForm(this.change, super.busy);
  @override
  State<_MobileForm> createState() => _MobileFormState();
}

class _MobileFormState extends State<_MobileForm> with FormKit {
  String number = '', otp = '';
  Json? sent;
  int get length => (toNum(sent?['code_length']) ?? 6).toInt();

  Future<void> send() async {
    final bad = widget.change ? validateMobile(number) : '';
    if (bad.isNotEmpty) return setState(() => errors = {'mobile_number': bad});
    final r = await run(() => auth.post('/authentication/mobile/send', {if (widget.change) 'mobile_number': number}));
    if (!r.ok || !mounted) return;
    if (r.data['already_verified'] == true) {
      toast('success', r.message);
      Navigator.pop(context);
      return;
    }
    setState(() {
      sent = r.data;
      otp = '';
    });
  }

  Future<void> verify(String code) async {
    if (working.isNotEmpty || code.length != length) return;
    final r = await run(() => auth.post('/authentication/mobile/verify', {'otp': code}));
    if (!mounted) return;
    if (!r.ok) return setState(() => otp = '');
    toast('success', r.message);
    Navigator.pop(context);
    await auth.refreshUser();
  }

  @override
  Widget build(BuildContext context) => form(sent == null
      ? [
          Muted(widget.change ? "We'll send a 6-digit code to the new number." : "We'll send a 6-digit code to ${auth.user?['mobile_number']}."),
          if (widget.change)
            KField(label: 'New mobile number', autofocus: true, keyboard: TextInputType.phone, maxLength: 14, placeholder: '98765 43210', value: number, error: errors['mobile_number'], onSubmit: send, onChanged: (v) => setState(() {
              number = v;
              errors = {};
            })),
          KButton('Send code', full: true, loading: working.isNotEmpty, onTap: send),
        ]
      : [
          Muted('${sent!['message'] ?? ''}'),
          OtpInput(value: otp, length: length, error: errors['otp'] != null, onComplete: verify, onChanged: (v) => setState(() {
            otp = v;
            errors = {};
            banner = '';
          })),
          if (errors['otp'] != null) T(errors['otp']!, size: 13, color: context.c.dangerFg),
          DevCode(sent!, sent: 'no SMS was sent'),
          KButton('Verify', full: true, loading: working.isNotEmpty, onTap: otp.length == length ? () => verify(otp) : null),
          KButton('Send a new code', kind: 'link', onTap: working.isEmpty ? send : null),
        ]);
}

// ── Security ──
class _Security extends StatefulWidget {
  const _Security();
  @override
  State<_Security> createState() => _SecurityState();
}

/// "Kredo app on Android", "Chrome on Windows"
String deviceName(dynamic agent) {
  final ua = '${agent ?? ''}';
  String first(Map<String, String> m, String or) => m.entries.where((e) => ua.contains(RegExp(e.key, caseSensitive: false))).map((e) => e.value).firstOrNull ?? or;
  final os = first({'Windows': 'Windows', 'Android': 'Android', 'iPhone|iPad': 'iOS', 'Mac': 'macOS', 'Linux': 'Linux'}, 'Device');
  return '${first({'KredoApp/': 'Kredo app', 'Edg/': 'Edge', 'Chrome/': 'Chrome', 'Firefox/': 'Firefox', 'Safari/': 'Safari'}, 'Browser')} on $os';
}

class _SecurityState extends State<_Security> with Loads {
  Json? s, activity;
  List<Json> rows = [];
  bool revoking = false;
  int added = 0;

  @override
  Future<void> load() async {
    final r = await auth.api('/security/settings');
    if (r.ok) put(() => s = r.data);
  }

  Future<void> act(Future<ApiResult> call, String said) async {
    final r = await call;
    r.ok ? toast('success', said.isEmpty ? r.message : said) : toast('error', r.message);
    if (r.ok) load();
  }

  Future<void> page(int n) async {
    final r = await auth.api('/security/activity?page=$n');
    if (!r.ok) return toast('error', r.message);
    put(() {
      activity = r.data;
      rows = [if (n > 1) ...rows, ...jsonList(r.data['items'])];
    });
  }

  Future<void> mpin() async {
    if (await showSheet<bool>(context, title: 'Change MPIN', builder: (sheet) => MpinCreator(change: true, onSaved: () => Navigator.pop(sheet, true))) != true) return;
    toast('success', 'MPIN changed.');
    load();
  }

  Future<void> password() async {
    final busy = ValueNotifier(false);
    final said = await showSheet<String>(context, title: 'Change password', busy: busy, builder: (_) => _PasswordForm(busy));
    if (said == null) return;
    toast('success', said);
    load();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, x = s, sessions = jsonList(x?['sessions']), keys = jsonList(x?['biometrics']);
    Widget head(IconData icon, String title, [Widget? side, String? sub]) => Row(children: [
          Icon(icon, size: 18, color: c.accent),
          const Gap(10),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(title, w: 600, size: 15), if (sub != null) Muted(sub, size: 13)])),
          ?side,
        ]);
    Widget boxed(Widget child) => Container(margin: const EdgeInsets.only(top: 10), padding: const EdgeInsets.fromLTRB(12, 10, 6, 10), decoration: BoxDecoration(border: Border.all(color: c.line), borderRadius: BorderRadius.circular(16)), child: child);
    Widget line() => Divider(height: 36, color: c.line);
    Widget named(String t, String sub, [Widget? tag]) => Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Wrap(spacing: 8, runSpacing: 2, children: [T(t, w: 600), ?tag]), Muted(sub, size: 12)]));

    return _section('Security', 'The app locks after ${x?['idle_lock_minutes'] ?? 15} minutes of inactivity and asks for your MPIN or biometrics.', [
      head(LucideIcons.keyRound, 'MPIN', KButton('Change', kind: 'secondary', small: true, onTap: mpin), 'Set ${x == null ? '—' : fmtDate(x['mpin_set_at'])}'),
      line(),
      head(LucideIcons.keyRound, 'Password', KButton('Change', kind: 'secondary', small: true, onTap: password), 'Used to sign in with your email.'),
      line(),
      head(LucideIcons.fingerprintPattern, 'Biometric unlock'),
      if (x == null) const Bone(80)
      else ...[
        for (final b in keys)
          boxed(Row(children: [
            named('${b['label']}', 'Added ${fmtDate(b['created_on'])}${b['last_used_on'] == null ? '' : ' · last used ${fmtDate(b['last_used_on'])}'}'),
            IconButton(
                onPressed: () => act(auth.api('/security/webauthn/${b['id']}', method: 'DELETE'), 'Biometric device removed.').then((_) {
                      put(() => added++);
                      auth.refreshUser();
                    }),
                tooltip: 'Remove ${b['label']}',
                icon: Icon(LucideIcons.trash2, size: 17, color: c.muted)),
          ])),
        const Gap(16),
        BiometricSetup(key: ValueKey(added), enabled: keys.isNotEmpty, onEnabled: () {
          load();
          auth.refreshUser();
        }),
      ],
      line(),
      head(LucideIcons.smartphone, 'Signed-in devices'),
      if (x == null) const Bone(64),
      for (final d in sessions)
        boxed(Row(children: [
          Icon(LucideIcons.monitorSmartphone, size: 19, color: c.muted),
          const Gap(12),
          named(deviceName(d['user_agent']), 'Signed in ${fmtDateTime(d['created_on'])} · active ${timeAgo(d['last_active_at'])}', d['current'] == true ? const Pill('This device', tone: 'success') : null),
          if (d['current'] != true) KButton('Sign out', kind: 'ghost', small: true, onTap: () => act(auth.api('/security/sessions/${d['session_id']}', method: 'DELETE'), 'Device signed out.')),
        ])),
      if (sessions.length > 1)
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: KButton('Sign out all other devices', kind: 'secondary', small: true, loading: revoking, onTap: () async {
            setState(() => revoking = true);
            await act(auth.post('/security/sessions/revoke-others'), '');
            put(() => revoking = false);
          }),
        ),
      line(),
      head(LucideIcons.clock, 'Account activity', activity == null ? KButton('View', kind: 'secondary', small: true, onTap: () => page(1)) : null, 'Sign-ins and changes to your account.'),
      if (activity != null) ...[
        const Gap(8),
        Lined([
          for (final a in rows)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${a['label']}', w: 600, color: a['ok'] == true ? c.fg : c.dangerFg), Muted('${deviceName(a['user_agent'])}${a['ip_address'] == null ? '' : ' · ${a['ip_address']}'}', size: 12)])),
                const Gap(8),
                Muted(fmtDateTime(a['at']), size: 12),
              ]),
            ),
        ]),
        if ((toNum(activity!['page']) ?? 1) < (toNum(activity!['pages']) ?? 1)) KButton('Show more', kind: 'link', onTap: () => page((toNum(activity!['page']) ?? 1).toInt() + 1)),
      ],
    ]);
  }
}

/// Asks for the current password; signs out every other device.
class _PasswordForm extends SheetForm {
  const _PasswordForm(super.busy);
  @override
  State<_PasswordForm> createState() => _PasswordFormState();
}

class _PasswordFormState extends State<_PasswordForm> with FormKit {
  final f = {'current_password': '', 'new_password': '', 'confirm_password': ''};
  Future<void> save() async {
    final e = onlyErrors({
      'current_password': f['current_password']!.isEmpty ? 'Enter your current password.' : '',
      'new_password': validatePassword(f['new_password']!),
      'confirm_password': f['confirm_password'] == f['new_password'] ? '' : 'Passwords do not match.',
    });
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    final r = await run(() => auth.post('/authentication/password/change', f));
    if (r.ok && mounted) Navigator.pop(context, r.message);
  }

  @override
  Widget build(BuildContext context) {
    Widget field(String k, String label, String fill, [String? hint]) => KField(label: label, hint: hint, secret: true, maxLength: 128, autofill: [fill], value: f[k]!, error: errors[k], onChanged: (v) => setState(() {
          f[k] = v;
          errors.remove(k);
        }));
    return form([
      field('current_password', 'Current password', AutofillHints.password),
      field('new_password', 'New password', AutofillHints.newPassword, 'At least 8 characters, with a letter and a number.'),
      field('confirm_password', 'Confirm new password', AutofillHints.newPassword),
      KButton('Change password', full: true, loading: working.isNotEmpty, onTap: save),
    ]);
  }
}

// ── Notifications ──
class _Alerts extends StatefulWidget {
  const _Alerts();
  @override
  State<_Alerts> createState() => _AlertsState();
}

class _AlertsState extends State<_Alerts> {
  String busy = '';
  @override
  Widget build(BuildContext context) {
    final u = auth.user!, p = (u['notifications'] as Map? ?? const {}).cast<String, dynamic>(), c = context.c;
    Future<void> toggle(String k) async {
      setState(() => busy = k);
      final r = await auth.api('/authentication/preferences', method: 'PATCH', body: {k: p[k] != true});
      if (r.ok) await auth.refreshUser();
      if (mounted) setState(() => busy = '');
      toast(r.ok ? 'success' : 'error', r.ok ? 'Notification preferences saved.' : r.message);
    }

    Widget row(String k, String label, String text) => MergeSemantics(
          child: InkWell(
            onTap: busy.isEmpty ? () => toggle(k) : null,
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Row(children: [
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T(label, w: 600), Muted(text, size: 12)])),
                const Gap(12),
                Switch(value: p[k] == true, onChanged: busy.isEmpty ? (_) => toggle(k) : null, activeThumbColor: Colors.white, activeTrackColor: c.primary, inactiveTrackColor: c.surface2),
              ]),
            ),
          ),
        );
    return _section('Notifications', 'Email alerts are sent to ${u['email'] ?? 'your verified email'}.', [
      if (p['email_available'] != true) const Padding(padding: EdgeInsets.only(bottom: 10), child: Note(tone: 'warn', text: "Email delivery isn't configured on the server yet, so alerts can't be sent. Your choices are still saved.")),
      row('login_alerts', 'Sign-in alerts', 'When someone signs in to your account.'),
      row('reminders_enabled', 'Due-date reminders', "An email 5 days and 1 day before a due date, on the day, and if it's missed."),
      if (p['reminders_enabled'] == true)
        Container(
          margin: const EdgeInsets.only(left: 8),
          padding: const EdgeInsets.only(left: 14),
          decoration: BoxDecoration(border: Border(left: BorderSide(color: c.line, width: 2))),
          child: Column(children: [
            row('remind_cards', 'Credit card bills', "Bills you've added on the Cards page."),
            row('remind_bills', 'Saved bills', 'Electricity, mobile, rent, subscriptions and other saved billers.'),
            row('remind_loans', 'Loan EMIs', 'Loans and EMIs you track.'),
          ]),
        ),
    ]);
  }
}

// ── Account ──
class _Account extends StatelessWidget {
  const _Account();
  @override
  Widget build(BuildContext context) => _section('Account', 'Appearance, sign-out and closing your account.', [
        const T('Theme', w: 600),
        const Gap(8),
        const ThemePicker(),
        const Gap(22),
        KButton('Sign out of this phone', kind: 'secondary', icon: LucideIcons.logOut, onTap: () async {
          if (await confirm(context, title: 'Sign out?', label: 'Sign out', message: "You'll need your email and password to sign in again.")) auth.logout();
        }),
        Divider(height: 44, color: context.c.line),
        const T('Delete account', w: 600),
        const Gap(4),
        const Muted('Permanently closes your account and erases your name, email, mobile number, password, MPIN, biometrics, linked cards and scan history. Records of past payments are kept only for as long as the law requires.'),
        const Gap(12),
        KButton('Delete my account', kind: 'danger', icon: LucideIcons.trash2, onTap: () {
          final busy = ValueNotifier(false);
          showSheet<void>(context, title: 'Delete your account?', subtitle: 'This cannot be undone.', busy: busy, builder: (_) => _DeleteForm(busy));
        }),
        Divider(height: 44, color: context.c.line),
        const LegalLinks(),
        const Gap(8),
        const Muted('Kredo $appVersion', size: 12, align: TextAlign.center),
      ]);
}

class _DeleteForm extends SheetForm {
  const _DeleteForm(super.busy);
  @override
  State<_DeleteForm> createState() => _DeleteFormState();
}

class _DeleteFormState extends State<_DeleteForm> with FormKit {
  String password = '', word = '';
  Future<void> submit() async {
    final e = {if (password.isEmpty) 'password': 'Enter your password.', if (word.trim() != 'DELETE') 'confirm': 'Type DELETE to confirm.'};
    setState(() => errors = e);
    if (e.isNotEmpty) return;
    final r = await run(() => auth.post('/authentication/account/delete', {'password': password, 'confirm': word.trim()}));
    if (!r.ok || !mounted) return;
    Navigator.pop(context);
    toast('success', 'Your account has been deleted.');
    auth.logout();
  }

  @override
  Widget build(BuildContext context) => form([
        KField(label: 'Password', secret: true, autofill: const [AutofillHints.password], value: password, error: errors['password'], onChanged: (v) => setState(() {
          password = v;
          errors.remove('password');
        })),
        KField(label: 'Type DELETE to confirm', value: word, error: errors['confirm'], onChanged: (v) => setState(() {
          word = v;
          errors.remove('confirm');
        })),
        ButtonPair(KButton('Cancel', kind: 'secondary', full: true, onTap: working.isEmpty ? () => Navigator.pop(context) : null), KButton('Delete account', kind: 'danger', full: true, loading: working.isNotEmpty, onTap: submit)),
      ]);
}
