/// Scratch cards earned on paid bills. What a card holds comes from the server, and only when it is scratched:
/// the first touch asks the server, and the result is drawn under the cover only once the server has answered.
library;

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/bills.dart' show Json, jsonList;
import '../core/format.dart';
import '../ui/kit.dart';

String _day(dynamic iso) => fmtDate('${iso ?? ''}'.split('T').first);
String _pts(dynamic n) => '${groupIn(toNum(n) ?? 0)} point${(toNum(n) ?? 0).abs() == 1 ? '' : 's'}';

class ScratchCardsTab extends StatefulWidget {
  final VoidCallback? onChange;
  const ScratchCardsTab({super.key, this.onChange});
  @override
  State<ScratchCardsTab> createState() => _ScratchCardsTabState();
}

class _ScratchCardsTabState extends State<ScratchCardsTab> with Loads {
  Json? d;
  String error = '';

  @override
  Future<void> load() async {
    final r = await auth.api('/rewards/cards');
    put(() {
      error = r.ok ? '' : r.message;
      if (r.ok) d = r.data;
    });
  }

  void _done(Json card) {
    put(() => d = {...d!, 'cards': [for (final c in jsonList(d!['cards'])) c['id'] == card['id'] ? card : c]});
    widget.onChange?.call();
  }

  @override
  Widget build(BuildContext context) {
    if (error.isNotEmpty) return LoadError(error, load);
    final x = d;
    if (x == null) return const Bone(200);
    final cards = jsonList(x['cards']);
    if (cards.isEmpty) return const Empty(icon: LucideIcons.gift, title: 'No scratch cards yet', text: 'When a scratch card offer is running, a paid bill can earn you one.');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if ((toNum(x['points_won']) ?? 0) > 0) Padding(padding: const EdgeInsets.only(bottom: 12), child: Muted('You have won ${_pts(x['points_won'])} from scratch cards.')),
      for (final c in cards) Padding(padding: const EdgeInsets.only(bottom: 14), child: ScratchCardTile(key: ValueKey(c['id']), card: c, onScratched: _done)),
    ]);
  }
}

class ScratchCardTile extends StatefulWidget {
  final Json card;
  final void Function(Json card) onScratched;
  const ScratchCardTile({super.key, required this.card, required this.onScratched});
  @override
  State<ScratchCardTile> createState() => _ScratchCardTileState();
}

class _ScratchCardTileState extends State<ScratchCardTile> {
  static const _cols = 12, _rows = 6;
  final List<Offset> _strokes = [];
  final Set<int> _cells = {};
  Json? result;
  bool asking = false, cleared = false, told = false;

  Future<void> _reveal() async {
    if (asking || result != null) return;
    setState(() => asking = true);
    final r = await auth.post('/rewards/cards/${widget.card['id']}/scratch');
    if (!mounted) return;
    setState(() {
      asking = false;
      if (r.ok) result = (r.data['card'] as Map).cast<String, dynamic>();
    });
    if (!r.ok) toast('error', r.message);
    _maybeDone();
  }

  void _maybeDone() {
    if (result != null && cleared && !told) {
      told = true;
      widget.onScratched(result!);
    }
  }

  void _rub(Offset p, Size size) {
    _reveal();
    final col = (p.dx / size.width * _cols).floor(), row = (p.dy / size.height * _rows).floor();
    setState(() {
      _strokes.add(p);
      if (col >= 0 && col < _cols && row >= 0 && row < _rows) _cells.add(row * _cols + col);
      if (_cells.length >= _cols * _rows * 0.45) cleared = true;
    });
    _maybeDone();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.c, card = widget.card, status = '${card['status']}';
    if (status != 'UNSCRATCHED') {
      final (label, tone) = switch (status) { 'EXPIRED' => ('Expired', 'neutral'), 'VOID' => ('Payment refunded', 'neutral'), _ => ('', '') };
      return KCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Container(
            height: 132,
            decoration: BoxDecoration(color: c.surface2, border: Border.all(color: c.line), borderRadius: BorderRadius.circular(16)),
            child: Center(child: _Face(card: card, shown: status == 'SCRATCHED' ? card : null)),
          ),
          const Gap(10),
          T('${card['title']}', w: 700, size: 15),
          if ('${card['description'] ?? ''}'.isNotEmpty) Muted('${card['description']}', size: 12),
          const Gap(6),
          Row(children: [
            Expanded(child: Muted(card['scratched_at'] != null ? 'Scratched ${_day(card['scratched_at'])}' : 'Earned ${_day(card['created_at'])}', size: 12)),
            if (label.isNotEmpty) Pill(label, tone: tone),
          ]),
        ]),
      );
    }
    return KCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(16),
          child: SizedBox(
            height: 132,
            child: LayoutBuilder(builder: (context, box) {
              final size = Size(box.maxWidth, 132);
              return Stack(fit: StackFit.expand, children: [
                Container(
                  color: c.accentSoft,
                  alignment: Alignment.center,
                  child: result != null
                      ? _Face(card: card, shown: result)
                      : asking
                          ? SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: c.accent, semanticsLabel: 'Checking your card'))
                          : Muted('Keep scratching'),
                ),
                if (!(result != null && cleared))
                  Semantics(
                    label: 'Scratch card cover. Drag to scratch.',
                    child: GestureDetector(
                      key: const ValueKey('scratch-cover'),
                      onPanStart: (e) => _rub(e.localPosition, size),
                      onPanUpdate: (e) => _rub(e.localPosition, size),
                      child: CustomPaint(size: size, painter: _Cover(List.of(_strokes))),
                    ),
                  ),
              ]);
            }),
          ),
        ),
        const Gap(10),
        T('${card['title']}', w: 700, size: 15),
        Row(children: [Icon(LucideIcons.hourglass, size: 13, color: c.muted), const Gap(5), Muted('Scratch by ${_day(card['expires_at'])}', size: 12)]),
        if (!(result != null && cleared)) ...[
          const Gap(10),
          Align(
            alignment: Alignment.centerLeft,
            child: KButton('Reveal without scratching', kind: 'secondary', small: true, loading: asking, onTap: () async {
              await _reveal();
              if (!mounted) return;
              setState(() => cleared = true);
              _maybeDone();
            }),
          ),
        ],
      ]),
    );
  }
}

class _Face extends StatelessWidget {
  final Json card;
  final Json? shown;
  const _Face({required this.card, required this.shown});
  @override
  Widget build(BuildContext context) {
    final c = context.c, s = shown;
    if (s == null) return Padding(padding: const EdgeInsets.all(12), child: Muted(card['status'] == 'VOID' ? 'This card ended when the payment was refunded.' : 'Not scratched in time.', align: TextAlign.center));
    if (s['won'] == true) {
      return Column(mainAxisSize: MainAxisSize.min, children: [
        Icon(LucideIcons.sparkles, size: 22, color: c.accent),
        const Gap(4),
        T(_pts(s['points']), size: 24, w: 800),
        Muted('added to your balance', size: 12),
      ]);
    }
    return Muted('No points on this card.\nBetter luck next time.', align: TextAlign.center);
  }
}

class _Cover extends CustomPainter {
  final List<Offset> strokes;
  _Cover(this.strokes);
  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    canvas.saveLayer(rect, Paint());
    canvas.drawRect(rect, Paint()..shader = const LinearGradient(colors: [Color(0xFF0E5F49), Color(0xFF1C8A6A)]).createShader(rect));
    final tp = TextPainter(text: const TextSpan(text: 'Scratch here', style: TextStyle(color: Color(0xE6FFFFFF), fontSize: 15, fontWeight: FontWeight.w600)), textDirection: TextDirection.ltr)..layout();
    tp.paint(canvas, Offset((size.width - tp.width) / 2, (size.height - tp.height) / 2));
    final clear = Paint()..blendMode = BlendMode.clear;
    for (final p in strokes) {
      canvas.drawCircle(p, 22, clear);
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(_Cover old) => old.strokes.length != strokes.length;
}
