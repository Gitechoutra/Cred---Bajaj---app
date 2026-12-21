/// The first screen, and the policy pages. The text is the website's (LandingPage.jsx, legal/LegalPages.jsx): change both together.
library;

import 'package:material_ui/material_ui.dart';

import '../ui/kit.dart';
import '../ui/parts.dart';
import 'account.dart' show PlainPage;

/// Set to true once the payment gateway and the bill provider are connected. Until then in-app payments are described as
/// coming soon, as on the website.
const paymentsLive = false;

const _features = [
  (LucideIcons.creditCard, 'Link your credit cards', 'Pick your bank, enter the last 4 digits and confirm your mobile with an OTP. We never ask for your full card number or CVV.'),
  paymentsLive
      ? (LucideIcons.wallet, 'Pay your bills', 'Electricity, mobile, broadband, DTH, FASTag, rent and more, through Cashfree. Every payment is confirmed server-to-server before it shows as paid.')
      : (LucideIcons.wallet, 'Bill payments, coming soon', 'Save your billers now and get reminders. Paying them inside Kredo opens once our payment partners are connected.'),
  (LucideIcons.calendarClock, 'Never miss a due date', 'Save your billers and card bills and get an email reminder before each one is due.'),
  (LucideIcons.history, 'Everything in one history', 'Your payments, scans and loan instalments in one list. Filter by type in a tap.'),
  (LucideIcons.scanLine, 'Scan & pay any UPI QR', 'Scan a UPI code and hand it straight to your UPI app. Your recent scans stay in one list.'),
  (LucideIcons.bellRing, 'Alerts that matter', 'Optional emails before a bill is due and when your account is signed in on a new device.'),
];
const _steps = [
  (LucideIcons.mailCheck, 'Create your account', 'Your name, mobile, email and a password. Verify your email once with a 6-digit code.'),
  (LucideIcons.creditCard, 'Link a credit card', 'Choose your bank, enter the last 4 digits and confirm your mobile with an OTP.'),
  (LucideIcons.fingerprintPattern, 'Secure the app', 'Set a 4-digit MPIN and, if your phone supports it, fingerprint or face unlock.'),
  (LucideIcons.calendarClock, 'Add your bills', "Save your billers and card bills, and we'll remind you before each one is due."),
];
const _security = [
  'Passwords and MPINs are stored only as salted, slow hashes — never in readable form.',
  'Only the last 4 digits of a card are ever stored. No full card number, no CVV.',
  'Payments are confirmed with the payment gateway server-to-server; the app can never mark one as paid.',
  'The app locks itself when idle. Unlock with your MPIN or biometrics.',
  'Signed-in devices are listed in Settings, and you can sign any of them out.',
  'Rotating session tokens: a stolen sign-in token stops working the moment it is reused.',
];
const _faqs = [
  ('Is Kredo a bank or a lender?', 'No. Kredo helps you keep track of your credit cards, bills and due dates. Your card stays with your bank.'),
  ('Do I have to share my card number?', "No. To link a card you only enter its last 4 digits and confirm an OTP sent to your registered mobile. For payments, the card details are entered in Cashfree's secure checkout, never in Kredo."),
  ('Which banks are supported?', 'Credit cards from 32 Indian banks and card issuers can be linked today, including SBI Card, HDFC Bank, ICICI Bank, Axis Bank, Kotak and American Express.'),
  ('Do I need a code every time I sign in?', "Only on a device you haven't used before. Everywhere else you sign in with your email and password, and the app itself is protected by your MPIN."),
];
const legalLinks = [('Privacy Policy', '/privacy'), ('Terms of Service', '/terms'), ('Refunds & Cancellations', '/refunds'), ('Contact us', '/contact'), ('Delete your account', '/delete-account')];

class WelcomeScreen extends StatelessWidget {
  const WelcomeScreen({super.key});
  @override
  Widget build(BuildContext context) {
    final c = context.c;
    Widget section(String eyebrow, String title, List<Widget> children) => Padding(
          padding: const EdgeInsets.only(top: 44),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            T(eyebrow.toUpperCase(), size: 12, w: 700, ls: 1.6, color: c.accent),
            const Gap(6),
            Heading(title, size: 23),
            const Gap(18),
            ...children,
          ]),
        );
    Widget point((IconData, String, String) f, {String? n}) => Padding(
          padding: const EdgeInsets.only(bottom: 18),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            IconTile(f.$1, size: 44),
            const Gap(14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [T('${n == null ? '' : '$n. '}${f.$2}', size: 16, w: 700), const Gap(3), Muted(f.$3)])),
          ]),
        );
    return Scaffold(
      bottomNavigationBar: Container(
        decoration: BoxDecoration(color: c.surface, border: Border(top: BorderSide(color: c.line))),
        padding: EdgeInsets.fromLTRB(16, 12, 16, 12 + MediaQuery.viewPaddingOf(context).bottom),
        child: ButtonPair(
          KButton('Sign in', kind: 'secondary', large: true, full: true, onTap: () => context.push('/welcome?mode=signin')),
          KButton('Get started', large: true, full: true, onTap: () => context.push('/welcome?mode=register')),
        ),
      ),
      body: SafeArea(
        bottom: false,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: ListView(padding: const EdgeInsets.fromLTRB(20, 14, 20, 40), children: [
              Row(children: [
                const Logo(),
                const Spacer(),
                IconButton(
                  onPressed: () => themeChoice.choose(c.dark ? ThemeMode.light : ThemeMode.dark),
                  tooltip: c.dark ? 'Switch to light theme' : 'Switch to dark theme',
                  icon: Icon(c.dark ? LucideIcons.sun : LucideIcons.moon, size: 19, color: c.muted),
                ),
              ]),
              const Gap(34),
              Reveal(child: Text.rich(TextSpan(text: 'Your ', children: [TextSpan(text: 'credit cards', style: TextStyle(color: c.accent)), const TextSpan(text: ' and bills, in one place.')]), style: kText(size: 38, w: 800, color: c.fg, height: 1.08, spacing: -1))),
              const Gap(14),
              const Reveal(index: 2, child: Muted('Kredo brings your credit cards and bills together. Link a card, save your billers and get reminded before anything is due — all behind your MPIN or fingerprint.', size: 16)),
              const Gap(30),
              Reveal(
                index: 4,
                child: ExcludeSemantics(
                  child: Stack(clipBehavior: Clip.none, children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(24, 0, 0, 74),
                      child: Transform.rotate(angle: 0.05, child: const CardFace(last4: '4321', holder: 'Asha Rao', issuer: 'HDFC Bank', network: 'VISA', brand: Color(0xFF0F3D7A))),
                    ),
                    Positioned(
                      left: 0,
                      bottom: 0,
                      width: 244,
                      child: KCard(
                        pad: const EdgeInsets.all(14),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          const Row(children: [Expanded(child: Muted('Electricity bill', size: 12, w: 600)), Pill('Due in 4 days', tone: 'warning')]),
                          const Gap(6),
                          const T('₹1,450', size: 23, w: 800),
                          const Gap(6),
                          Row(children: [Icon(LucideIcons.bellRing, size: 13, color: c.accent), const Gap(6), const Muted('Reminder set', size: 12)]),
                        ]),
                      ),
                    ),
                  ]),
                ),
              ),
              const Gap(10),
              const Muted('Example only', size: 11, align: TextAlign.right),
              section('Features', 'Everything for your cards and bills, in one secure app', [for (final f in _features) point(f)]),
              section('How it works', 'Up and running in four steps', [for (final (i, s) in _steps.indexed) point(s, n: '${i + 1}')]),
              section('Security', 'Built so your money details stay yours', [
                for (final s in _security)
                  Padding(padding: const EdgeInsets.only(bottom: 12), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(LucideIcons.check, size: 17, color: c.accent), const Gap(10), Expanded(child: Muted(s))])),
              ]),
              section('FAQ', 'Questions people ask', [KCard(pad: const EdgeInsets.symmetric(horizontal: 6), child: Lined([for (final q in _faqs) _Faq(q.$1, q.$2)]))]),
              const Gap(34),
              const LegalLinks(),
              Muted('© ${DateTime.now().year} Kredo', size: 12, align: TextAlign.center),
            ]),
          ),
        ),
      ),
    );
  }
}

class _Faq extends StatelessWidget {
  final String q, a;
  const _Faq(this.q, this.a);
  @override
  Widget build(BuildContext context) => Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 10),
          childrenPadding: const EdgeInsets.fromLTRB(10, 0, 10, 16),
          iconColor: context.c.muted,
          collapsedIconColor: context.c.muted,
          expandedAlignment: Alignment.topLeft,
          title: T(q, size: 15, w: 600),
          children: [Muted(a)],
        ),
      );
}

class LegalLinks extends StatelessWidget {
  const LegalLinks({super.key});
  @override
  Widget build(BuildContext context) => Wrap(alignment: WrapAlignment.center, spacing: 14, children: [for (final l in legalLinks) KButton(l.$1, kind: 'link', onTap: () => context.push(l.$2))]);
}

// ── Policy pages ──
/// Business details. FILL THESE IN before going live (and in frontend/src/app/legal/company.js); while any are empty the
/// pages show a "draft" notice.
const _company = {'legalName': '', 'address': '', 'supportEmail': '', 'supportPhone': '', 'grievanceName': '', 'grievanceEmail': '', 'jurisdiction': ''};
const _hours = 'Monday to Saturday, 10:00–18:00 IST', _updated = '2 December 2026';
String _d(String key, String label) => _company[key]!.isNotEmpty ? _company[key]! : '[$label — to be added]';
String get _legal => _d('legalName', 'Registered business name');
String get _email => _d('supportEmail', 'Support email');
String get _griev => '${_d('grievanceName', 'Grievance Officer name')}, ${_d('grievanceEmail', 'Grievance Officer email')}';

/// Text: a line starting with "• " is a list item; "**bold**" is bold; "[label](/path)" is a link.
typedef _Section = (String title, List<String> lines);

(String, String, List<_Section>) _page(String slug) => switch (slug) {
      'privacy' => (
          'Privacy Policy',
          'This policy explains what personal data $_legal ("Kredo", "we") collects when you use the Kredo website and app, why, who we share it with, and the rights you have under India\'s Digital Personal Data Protection Act, 2023 and the Information Technology Act, 2000.',
          [
            ('1. Data we collect', [
              '• **Account details:** your name, mobile number and email address.',
              '• **Security data:** your password and 4-digit MPIN, stored only as salted one-way hashes (we cannot read them); if you enable fingerprint or face unlock, a public key from your device — your biometric data never leaves your device.',
              '• **Linked cards:** the bank and the last 4 digits of each credit card you link. We never ask for or store your full card number, CVV or expiry date.',
              '• **Bills:** the billers you pay or save and the account details each biller needs (for example a consumer or mobile number), stored encrypted.',
              '• **Payments:** amount, fee, status, receipt number, the card used (last 4 digits) and the payment reference from our payment gateway.',
              '• **Scan & pay history:** UPI IDs and amounts from QR codes you scan in the app.',
              '• **Device and security logs:** IP address, browser/device type, sign-in times and a record of security-relevant actions (for example sign-ins and payments).',
            ]),
            ('2. Why we use it', [
              '• To create and secure your account, verify your email and mobile number, and keep you signed in.',
              '• To link your cards and to process the payments you ask us to make.',
              '• To send you codes, payment receipts and the alerts you choose in Settings.',
              '• To prevent fraud and misuse, and to meet our legal, tax and regulatory obligations.',
              'We do not sell your personal data and we do not use it for advertising.',
            ]),
            ('3. Who we share it with', [
              "• **Cashfree Payments**, our payment gateway, to process your card payments. Card details are entered on Cashfree's secure page, not in Kredo.",
              '• **Our bill-payment partner**, to fetch your bill and pay the biller you choose.',
              '• **Service providers** that send our emails and SMS and host our servers, only for those purposes and under confidentiality obligations.',
              '• **Authorities**, when the law requires it.',
            ]),
            ('4. How we protect it', ['All traffic is encrypted with HTTPS. Passwords and MPINs are hashed, bill account details are encrypted, sessions expire and the app locks itself when idle. Access to customer data by our staff is limited by role and recorded.']),
            ('5. How long we keep it', ['We keep your account data while your account is open. When you delete your account we erase your name, email, mobile number, password, MPIN, biometric keys, linked cards and scan history. Records of payments are kept, without your contact details, for as long as the law requires (for example under tax and anti-money-laundering rules), and security logs for a limited period.']),
            ('6. Your rights', [
              '• Access and correct your data (Settings → Profile, or contact us).',
              '• Erase your data by deleting your account — see [Delete your account](/delete-account).',
              '• Withdraw consent, nominate a person to exercise your rights, and raise a grievance with us or, after that, with the Data Protection Board of India.',
            ]),
            ('7. Cookies and local storage', ["We use essential, secure cookies to keep you signed in, held in your phone's encrypted storage, and remember your light/dark theme on the phone. We do not use advertising or tracking cookies."]),
            ('8. Children', ['Kredo is for adults aged 18 and over. We do not knowingly collect data from children.']),
            ('9. Contact and Grievance Officer', ['Questions or complaints: $_email. Grievance Officer: $_griev. We acknowledge grievances within 48 hours and aim to resolve them within 30 days. We will update this page when the policy changes.']),
          ]
        ),
      'terms' => (
          'Terms of Service',
          'These terms govern your use of Kredo, provided by $_legal. By creating an account you agree to them.',
          [
            ('1. The service', ['Kredo lets you link your credit cards, see what you owe on them, and pay your bills with a credit card. Kredo is not a bank: your card remains with your bank. Card payments are processed by Cashfree Payments.']),
            ('2. Eligibility and your account', [
              '• You must be at least 18 and resident in India, and give accurate details.',
              '• Keep your password and MPIN secret. You are responsible for activity on your account; tell us at once if you suspect misuse.',
              '• Linking a card is verified with an OTP to your registered mobile number; this confirms you control that number, not that your bank has approved the link.',
            ]),
            ('3. Payments', [
              '• The amount, any convenience fee and the total are shown before you pay. A payment is complete only once our payment gateway confirms it.',
              "• The biller is paid after the payment is confirmed; the time it takes to show in the biller's records depends on the biller.",
              "• Your card issuer's terms, interest and charges apply to card payments.",
              '• Refunds and cancellations are covered by our [Refunds & Cancellations policy](/refunds).',
            ]),
            ('4. Acceptable use', ['Do not misuse the service: no fraud, no payments for accounts that are not yours to pay, no attempts to break, overload or reverse-engineer the service, and no use that breaks the law. We may suspend accounts that do.']),
            ('5. Availability and liability', ['We work to keep Kredo available and accurate but cannot guarantee uninterrupted service or the accuracy of figures supplied by billers. To the extent the law allows, we are not liable for indirect losses, and our total liability for a payment is limited to the amount of that payment.']),
            ('6. Closing your account', ['You can delete your account at any time (Settings → Account → Delete my account). We may suspend or close accounts that breach these terms, with notice where the law requires.']),
            ('7. Changes and governing law', ['We will notify you of material changes to these terms. These terms are governed by the laws of India; courts at ${_d('jurisdiction', 'City')} have jurisdiction.']),
            ('8. Contact', ['$_email · ${_d('supportPhone', 'Support phone')} · ${_d('address', 'Registered address')}']),
          ]
        ),
      'refunds' => (
          'Refunds & Cancellations',
          'How cancellations and refunds work for bill payments made through Kredo.',
          [
            ('1. Cancelling a payment', ['You can cancel a payment any time before you complete it — simply close the payment window. No money is taken for a payment that was not completed.']),
            ('2. Failed payments', ['If money left your account but the payment failed, the amount is reversed automatically to the same card by your bank and our payment gateway, usually within 5–7 working days. The payment shows as "Failed" in your History.']),
            ('3. Successful payments', ['A successful bill payment is passed on to the biller and generally cannot be reversed by Kredo. If the biller could not be paid, the amount is refunded to your card automatically. If you paid the wrong account, contact us with the receipt number; where the biller agrees, we will arrange a refund or adjustment.']),
            ('4. Duplicate payments and fees', ['If the same amount was charged twice for one payment, the duplicate is refunded in full. A convenience fee, where charged, is refunded only when the payment itself failed or is refunded.']),
            ('5. How to request a refund', ['Email $_email within 30 days of the payment with the receipt number shown in the app (History → payment). We reply within 2 working days; approved refunds go back to the original card within 5–7 working days.']),
          ]
        ),
      'contact' => (
          'Contact us',
          "We're here to help with your account, cards, bills and payments.",
          [
            ('Customer support', ['• Email: $_email', '• Phone: ${_d('supportPhone', 'Support phone')}', '• Hours: $_hours', 'For a payment, include the receipt number from the app. We will never ask for your password, MPIN, OTP, full card number or CVV.']),
            ('Grievance Officer', ['$_griev. We acknowledge grievances within 48 hours and aim to resolve them within 30 days.']),
            ('Registered office', [_legal, _d('address', 'Registered address')]),
          ]
        ),
      _ => (
          'Delete your account',
          'How to delete your Kredo account and what happens to your data.',
          [
            ('Delete it in the app', [
              '• Sign in to Kredo.',
              '• Open **Settings → Account** and choose **Delete my account**.',
              '• Enter your password and type **DELETE** to confirm. Your account is closed immediately.',
              "Can't sign in? [Reset your password](/forgot-password) first, or email $_email from your registered email address and we will delete the account for you within 7 days.",
            ]),
            ('What is deleted', ['Your name, email address, mobile number, password, MPIN, biometric keys, linked cards, saved billers and scan history.']),
            ('What is kept', ['Records of payments you made (amount, date, receipt number and the last 4 digits of the card), without your contact details, for as long as the law requires (for example under tax and anti-money-laundering rules), and security logs for a limited period. A payment that is still being processed must finish before the account can be deleted.']),
          ]
        ),
    };

class LegalScreen extends StatelessWidget {
  final String slug;
  const LegalScreen(this.slug, {super.key});

  Widget _line(BuildContext context, String raw) {
    final item = raw.startsWith('• '), c = context.c;
    final parts = <InlineSpan>[];
    var at = 0;
    final text = item ? raw.substring(2) : raw;
    for (final m in RegExp(r'\*\*(.+?)\*\*|\[(.+?)\]\((.+?)\)').allMatches(text)) {
      parts.add(TextSpan(text: text.substring(at, m.start)));
      parts.add(m[1] != null
          ? TextSpan(text: m[1], style: kText(size: 15, w: 700, color: c.fg))
          : WidgetSpan(alignment: PlaceholderAlignment.baseline, baseline: TextBaseline.alphabetic, child: GestureDetector(onTap: () => context.push(m[3]!), child: T(m[2]!, size: 15, w: 600, color: c.accent))));
      at = m.end;
    }
    parts.add(TextSpan(text: text.substring(at)));
    final body = Text.rich(TextSpan(children: parts), style: kText(size: 15, color: c.muted, height: 1.5));
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: item ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Padding(padding: const EdgeInsets.only(right: 10), child: T('•', size: 15, color: c.accent, h: 1.5)), Expanded(child: body)]) : body,
    );
  }

  @override
  Widget build(BuildContext context) {
    final p = _page(slug);
    return PlainPage(backLabel: 'Back', children: [
      if (_company.values.any((v) => v.isEmpty))
        const Padding(padding: EdgeInsets.only(bottom: 20), child: Note(tone: 'warn', title: 'Draft', text: 'Business details are still to be added. Review this page with a legal advisor before going live.')),
      Heading(p.$1, size: 28),
      const Gap(6),
      const Muted('Last updated: $_updated', size: 13),
      const Gap(16),
      Muted(p.$2, size: 15),
      for (final s in p.$3) ...[const Gap(24), Heading(s.$1), const Gap(8), for (final l in s.$2) _line(context, l)],
      const Gap(20),
      const LegalLinks(),
    ]);
  }
}
