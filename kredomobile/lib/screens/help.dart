/// Help & support: the customer's requests, a new request, and the conversation with support.
library;

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart';
import '../core/format.dart';
import '../ui/kit.dart';
import '../ui/shared.dart';

const _status = {
  'OPEN': ('Waiting for support', 'warning'),
  'ASSIGNED': ('With an agent', 'warning'),
  'ESCALATED': ('With a senior specialist', 'warning'),
  'IN_PROGRESS': ('In progress', 'warning'),
  'WAITING_ON_CUSTOMER': ('Support replied', 'success'),
  'RESOLVED': ('Resolved', 'neutral'),
  'CLOSED': ('Closed', 'neutral'),
};
const _categories = {
  'PAYMENT': 'Failed or pending payment', 'REFUND': 'Refund', 'BILL': 'Bills & recharges', 'CARD': 'Credit cards', 'ACCOUNT': 'My account',
  'LOGIN': 'Signing in or OTP', 'REWARDS': 'Rewards & offers', 'COMPLAINT': 'A complaint', 'OTHER': 'Something else',
};
Pill _pill(Json t) => Pill((_status[t['status']] ?? _status['OPEN']!).$1, tone: (_status[t['status']] ?? _status['OPEN']!).$2);

class HelpScreen extends StatefulWidget {
  final bool create;
  final String reference; // the transaction a new request is about
  const HelpScreen({super.key, this.create = false, this.reference = ''});
  @override
  State<HelpScreen> createState() => _HelpScreenState();
}

class _HelpScreenState extends State<HelpScreen> with Loads {
  List<Json>? tickets;
  String error = '', banner = '';
  late bool creating = widget.create;
  late final f = {'category': widget.reference.isEmpty ? '' : 'PAYMENT', 'subject': '', 'message': '', 'payment_ref': widget.reference};
  Map<String, String> errors = {};
  bool busy = false;

  @override
  Future<void> load() async {
    final r = await auth.api('/help/tickets');
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) tickets = jsonList(r.data['tickets']);
    });
  }

  void set(String k, String v) => setState(() {
        f[k] = v;
        errors.remove(k);
      });

  Future<void> send() async {
    final e = {
      if (f['category']!.isEmpty) 'category': 'Choose what this is about.',
      if (f['subject']!.trim().length < 5) 'subject': 'Add a short subject (at least 5 characters).',
      if (f['message']!.trim().length < 2) 'message': 'Tell us what happened.',
    };
    setState(() => errors = e);
    if (e.isNotEmpty || busy) return;
    setState(() {
      busy = true;
      banner = '';
    });
    final ref = f['payment_ref']!.trim();
    final r = await auth.post('/help/tickets', {'category': f['category'], 'subject': f['subject'], 'message': f['message'], if (ref.isNotEmpty) 'payment_ref': ref});
    if (!mounted) return;
    setState(() {
      busy = false;
      if (r.ok) {
        creating = false;
        f.updateAll((_, _) => '');
      } else {
        r.errors.isNotEmpty ? errors = r.errors : banner = r.message;
      }
    });
    if (!r.ok) return;
    toast('success', r.message);
    load();
    context.push('/dashboard/help/${r.data['ticket']['id']}');
  }

  @override
  Widget build(BuildContext context) => KPage(
        back: ('/dashboard', 'Home'),
        title: 'Help & support',
        text: 'Raise a request about a payment, bill, card or your account. Our team replies here and by email.',
        action: creating ? null : KButton('New request', small: true, onTap: () => setState(() => creating = true)),
        onRefresh: load,
        children: [
          if (creating)
            KCard(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Heading('New request'),
                const Gap(16),
                if (banner.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 14), child: Note(tone: 'error', text: banner)),
                KSelect(label: 'What is this about?', value: f['category']!, error: errors['category'], options: [for (final e in _categories.entries) (e.key, e.value)], onChanged: (v) => set('category', v)),
                const Gap(16),
                KField(label: 'Subject', maxLength: 120, placeholder: 'e.g. Electricity bill paid but still showing due', value: f['subject']!, error: errors['subject'], onChanged: (v) => set('subject', v)),
                const Gap(16),
                KField(label: 'Transaction ID', optional: true, mono: true, upper: true, maxLength: 40, placeholder: 'BP26…', hint: 'From the payment receipt, if this is about a payment.', value: f['payment_ref']!, error: errors['payment_ref'], onChanged: (v) => set('payment_ref', v)),
                const Gap(16),
                KField(label: 'Message', lines: 5, maxLength: 2000, placeholder: 'What happened, and what did you expect?', value: f['message']!, error: errors['message'], onChanged: (v) => set('message', v)),
                const Gap(16),
                KButton('Send request', icon: LucideIcons.send, full: true, loading: busy, onTap: send),
                const Gap(10),
                const Muted('Never share your card number, CVV, OTP, MPIN or password — Kredo support will never ask for them.', size: 12),
              ]),
            ),
          KCard(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Heading('Your requests'),
              const Gap(6),
              if (error.isNotEmpty) LoadError(error, load)
              else if (tickets == null) const Bones(2, 64)
              else if (tickets!.isEmpty) const Empty(icon: LucideIcons.lifeBuoy, title: 'No requests yet', text: "If something isn't right, raise a request — we'll get back to you.")
              else
                Lined([
                  for (final t in tickets!)
                    LineItem(title: '${t['subject']}', sub: '${t['reference']} · ${_categories[t['category']] ?? 'Other'} · ${fmtDateTime(t['last_message_at'])}', below: Align(alignment: Alignment.centerLeft, child: _pill(t)), arrow: true, onTap: () => context.push('/dashboard/help/${t['id']}')),
                ]),
            ]),
          ),
        ],
      );
}

class TicketScreen extends StatefulWidget {
  final String id;
  const TicketScreen({super.key, required this.id});
  @override
  State<TicketScreen> createState() => _TicketScreenState();
}

class _TicketScreenState extends State<TicketScreen> with Loads {
  Json? t;
  String reply = '', error = '', loadError = '', busy = '';
  final _scroll = ScrollController();
  String get path => '/help/tickets/${widget.id}';

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _down() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) _scroll.animateTo(_scroll.position.maxScrollExtent, duration: const Duration(milliseconds: 300), curve: Curves.easeOut);
      });

  @override
  Future<void> load() async {
    final r = await auth.api(path);
    if (!mounted) return;
    if (r.status == 404) return context.go('/dashboard/help');
    setState(() {
      loadError = r.ok ? '' : r.message;
      if (r.ok) t = (r.data['ticket'] as Map).cast<String, dynamic>();
    });
    if (r.ok) _down();
  }

  Future<void> send() async {
    if (reply.trim().length < 2) return setState(() => error = 'Write a message.');
    setState(() {
      busy = 'send';
      error = '';
    });
    final r = await auth.post('$path/messages', {'message': reply});
    put(() {
      busy = '';
      if (r.ok) {
        t = (r.data['ticket'] as Map).cast<String, dynamic>();
        reply = '';
      } else {
        error = r.errors['message'] ?? r.message;
      }
    });
    if (r.ok) _down();
  }

  Future<void> close() async {
    setState(() => busy = 'close');
    final r = await auth.post('$path/close');
    put(() {
      busy = '';
      if (r.ok) t = (r.data['ticket'] as Map).cast<String, dynamic>();
    });
    toast(r.ok ? 'success' : 'error', r.message);
  }

  @override
  Widget build(BuildContext context) {
    final x = t, c = context.c, closed = x?['status'] == 'CLOSED';
    return KPage(
      back: ('/dashboard/help', 'Help & support'),
      title: x == null ? 'Request' : '${x['subject']}',
      text: x == null ? null : '${x['reference']} · ${_categories[x['category']] ?? 'Other'}${'${x['payment_ref'] ?? ''}'.isEmpty ? '' : ' · ${x['payment_ref']}'}',
      controller: _scroll,
      onRefresh: load,
      children: [
        if (x == null) loadError.isNotEmpty ? LoadError(loadError, load) : const Bone(270)
        else
          KCard(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center, spacing: 10, children: [_pill(x), if (!closed) KButton('Close request', kind: 'ghost', small: true, loading: busy == 'close', onTap: close)]),
              const Gap(14),
              for (final m in jsonList(x['messages']))
                Align(
                  alignment: m['author_role'] == 'USER' ? Alignment.centerRight : Alignment.centerLeft,
                  child: FractionallySizedBox(
                    widthFactor: 0.88,
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 12),
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(color: m['author_role'] == 'USER' ? c.accentSoft : c.surface2, border: Border.all(color: m['author_role'] == 'USER' ? c.primary.withValues(alpha: 0.3) : c.line), borderRadius: BorderRadius.circular(16)),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Muted('${m['author_name']} · ${fmtDateTime(m['created_at'])}', size: 12, w: 600),
                        const Gap(4),
                        SelectableText('${m['body']}', style: kText(color: c.fg, height: 1.45)),
                        for (final a in jsonList(m['attachments'])) Padding(padding: const EdgeInsets.only(top: 8), child: DownloadButton(path: '$path/attachments/${a['id']}', name: '${a['filename']}', label: '${a['filename']}', icon: LucideIcons.paperclip, small: true)),
                      ]),
                    ),
                  ),
                ),
              if (closed) ...[
                const Muted('This request is closed. Raise a new one if you still need help.'),
                KButton('New request', kind: 'link', onTap: () => context.go('/dashboard/help?new=1')),
              ] else ...[
                KField(label: 'Reply', lines: 3, maxLength: 2000, placeholder: 'Write a message to support', value: reply, error: error, onChanged: (v) => setState(() {
                  reply = v;
                  error = '';
                })),
                const Gap(12),
                KButton('Send', icon: LucideIcons.send, loading: busy == 'send', onTap: send),
              ],
            ]),
          ),
      ],
    );
  }
}
