/// The payment partner's own secure page, inside the app. Card numbers, CVVs, UPI PINs and OTPs are typed on that page and never
/// reach Kredo. How the window ends says nothing about the payment: the server always checks with the partner.
library;

import 'dart:async';
import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:razorpay_flutter/razorpay_flutter.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../core/api.dart';
import '../ui/kit.dart';

/// returned: the partner sent the customer back · closed: the customer closed it · failed: it never loaded
enum CheckoutEnd { returned, closed, failed }

const _sdk = 'https://sdk.cashfree.com/js/v3/cashfree.js';

/// Cashfree's checkout for one payment session.
Future<CheckoutEnd> openCashfree(String session, String environment) => _open(_CheckoutPage(
      title: 'Cashfree secure checkout',
      html: '''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>
<script>
  function fail() { Kredo.postMessage("failed"); }
</script>
<script src="$_sdk" onerror="fail()"></script>
<script>
  try {
    Cashfree({ mode: ${jsonEncode(environment == 'production' ? 'production' : 'sandbox')} })
      .checkout({ paymentSessionId: ${jsonEncode(session).replaceAll('<', r'\u003c')}, redirectTarget: "_self" })
      .then(function (r) { if (r && r.error) fail(); }, fail);
  } catch (e) { fail(); }
</script></body></html>''',
    ));

/// Razorpay's own checkout, for the order our server made. `signed` is what Razorpay hands back after a payment; the server checks its
/// signature, and asks Razorpay itself, before anything counts as paid.
Future<({CheckoutEnd end, Map<String, String> signed})> openRazorpay(Map<String, dynamic> options) async {
  final done = Completer<({CheckoutEnd end, Map<String, String> signed})>();
  void finish(CheckoutEnd end, [Map<String, String> signed = const {}]) {
    if (!done.isCompleted) done.complete((end: end, signed: signed));
  }

  // Holding the session open while the customer types in Razorpay's window: their taps aren't seen by Kredo.
  final keepAwake = Timer.periodic(const Duration(minutes: 1), (_) => auth.touched());
  Razorpay? window;
  runZonedGuarded(() {
    window = Razorpay()
      ..on(Razorpay.EVENT_PAYMENT_SUCCESS, (PaymentSuccessResponse r) => finish(CheckoutEnd.returned, {'razorpay_payment_id': r.paymentId ?? '', 'razorpay_signature': r.signature ?? ''}))
      ..on(Razorpay.EVENT_PAYMENT_ERROR, (PaymentFailureResponse r) => finish([Razorpay.INVALID_OPTIONS, Razorpay.TLS_ERROR].contains(r.code) ? CheckoutEnd.failed : CheckoutEnd.closed))
      ..on(Razorpay.EVENT_EXTERNAL_WALLET, (ExternalWalletResponse _) => finish(CheckoutEnd.closed))
      ..open(options);
  }, (_, _) => finish(CheckoutEnd.failed));
  final end = await done.future;
  keepAwake.cancel();
  window?.clear();
  auth.touched();
  return end;
}

/// A transfer provider's page, where the card charge is authorised.
Future<CheckoutEnd> openPartnerPage(Uri url) => _open(_CheckoutPage(title: 'Secure payment page', url: url));

Future<CheckoutEnd> _open(Widget page) async => await rootKey.currentState!.push<CheckoutEnd>(MaterialPageRoute(fullscreenDialog: true, builder: (_) => page)) ?? CheckoutEnd.closed;

/// Is this one of Kredo's own return addresses (/dashboard/bill-pay/return, …/transfers/return)?
bool isReturn(Uri u) => RegExp(r'^/dashboard/bill-pay/(transfers/)?return/?$').hasMatch(u.path);

class _CheckoutPage extends StatefulWidget {
  final String title;
  final String? html;
  final Uri? url;
  const _CheckoutPage({required this.title, this.html, this.url});
  @override
  State<_CheckoutPage> createState() => _CheckoutPageState();
}

class _CheckoutPageState extends State<_CheckoutPage> {
  late final WebViewController _web;
  bool loading = true, ended = false;
  String host = '';

  void end(CheckoutEnd e) {
    if (ended || !mounted) return;
    ended = true;
    Navigator.of(context).pop(e);
  }

  @override
  void initState() {
    super.initState();
    // Holding the session open while the customer types on the partner's page: their taps aren't seen by Kredo.
    _keepAwake = Timer.periodic(const Duration(minutes: 1), (_) => auth.touched());
    _web = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..addJavaScriptChannel('Kredo', onMessageReceived: (m) => m.message == 'failed' ? end(CheckoutEnd.failed) : null)
      ..setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: (r) {
          final u = Uri.tryParse(r.url);
          if (u == null) return NavigationDecision.prevent;
          if (isReturn(u)) {
            end(CheckoutEnd.returned);
            return NavigationDecision.prevent;
          }
          if (['https', 'about', 'data', 'blob'].contains(u.scheme)) return NavigationDecision.navigate;
          if (u.scheme != 'http') _openApp(r.url); // the customer's UPI or bank app
          return NavigationDecision.prevent;
        },
        onPageStarted: (url) => _page(url, true),
        onPageFinished: (url) => _page(url, false),
        onWebResourceError: (e) {
          if (e.isForMainFrame == true && widget.url != null && host.isEmpty) end(CheckoutEnd.failed);
        },
      ));
    widget.url != null ? _web.loadRequest(widget.url!) : _web.loadHtmlString(widget.html!, baseUrl: '${auth.client.server}/');
  }

  late final Timer _keepAwake;
  @override
  void dispose() {
    _keepAwake.cancel();
    super.dispose();
  }

  void _page(String url, bool on) {
    if (!mounted) return;
    final h = Uri.tryParse(url)?.host ?? '';
    setState(() {
      loading = on;
      if (h != Uri.parse(auth.client.server).host) host = h;
    });
  }

  Future<void> _openApp(String url) async {
    try {
      if (await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication)) return;
    } catch (_) {/* no app for it */}
    toast('error', "That app isn't on this phone. Choose another way to pay.");
  }

  Future<void> _close() async {
    final stop = await confirm(context, title: 'Leave the payment page?', label: 'Leave', message: "If you haven't finished paying, no money is taken. If you have, Kredo checks and shows the result.");
    if (stop) end(CheckoutEnd.closed);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (done, _) async {
        if (done || ended) return;
        await _web.canGoBack() ? _web.goBack() : _close();
      },
      child: Scaffold(
        appBar: AppBar(
          backgroundColor: c.surface,
          leading: IconButton(onPressed: _close, tooltip: 'Close', icon: Icon(LucideIcons.x, color: c.fg)),
          title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            T(widget.title, size: 15, w: 700),
            if (host.isNotEmpty) Row(mainAxisSize: MainAxisSize.min, children: [Icon(LucideIcons.lock, size: 11, color: c.accent), const Gap(4), Flexible(child: Muted(host, size: 12, max: 1))]),
          ]),
          bottom: PreferredSize(preferredSize: const Size.fromHeight(2), child: SizedBox(height: 2, child: loading ? LinearProgressIndicator(color: c.primary, backgroundColor: c.line) : null)),
        ),
        body: SafeArea(child: WebViewWidget(controller: _web)),
      ),
    );
  }
}
