import "package:flutter/material.dart";
import "package:google_fonts/google_fonts.dart";

import "../analysis/framework.dart";
import "../mail/mail_parser.dart";
import "../storage/app_store.dart";
import "report_page.dart";

typedef OpenPickFn = Future<AnalysisReport> Function(
  String code, {
  String? name,
  String? badge,
});

typedef ToggleWatchFn = Future<void> Function({
  required String code,
  required String name,
  required String badge,
});

/// 单独展示邮件 STOCKAPP_VALUE 价值成长名单。
class ValuePage extends StatelessWidget {
  const ValuePage({
    super.key,
    required this.store,
    required this.busy,
    required this.onOpen,
    required this.onToggleWatch,
    required this.onReload,
  });

  final AppStore store;
  final bool busy;
  final OpenPickFn onOpen;
  final ToggleWatchFn onToggleWatch;
  final Future<void> Function() onReload;

  @override
  Widget build(BuildContext context) {
    final rows = store.valueRows;
    final scheme = Theme.of(context).colorScheme;
    final lowCount = rows.where((row) => row.undervalued).length;

    return Scaffold(
      appBar: AppBar(
        title: const Text("价值成长"),
        actions: [
          if (rows.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(
                child: Text(
                  "${rows.length} 只",
                  style: Theme.of(context).textTheme.labelLarge,
                ),
              ),
            ),
        ],
      ),
      body: rows.isEmpty
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(28),
                child: Text(
                  "还没有价值成长名单。\n到「推荐」页点检查邮箱后，这里会单独展示 STOCKAPP_VALUE 里的票。",
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.bodyLarge,
                ),
              ),
            )
          : ListView.builder(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
              itemCount: rows.length + 1,
              itemBuilder: (context, index) {
                if (index == 0) {
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 14),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          colors: [
                            const Color(0xFF1B5E49).withValues(alpha: 0.12),
                            const Color(0xFF2F6FAD).withValues(alpha: 0.10),
                          ],
                        ),
                        borderRadius: BorderRadius.circular(18),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            "连续增长，估值还不算贵",
                            style: GoogleFonts.notoSerifSc(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(
                            "来自邮件 STOCKAPP_VALUE：营收和利润连续多年稳健增长，"
                            "再按市盈率分位、PEG 排序。偏低 $lowCount 只，合理 ${rows.length - lowCount} 只。",
                            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                                  color: scheme.onSurface.withValues(alpha: 0.72),
                                  height: 1.4,
                                ),
                          ),
                        ],
                      ),
                    ),
                  );
                }
                final row = rows[index - 1];
                final watched = store.isWatched(row.code);
                return Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: _ValueCard(
                    row: row,
                    watched: watched,
                    busy: busy,
                    onOpen: () async {
                      final report = await onOpen(
                        row.code,
                        name: row.name,
                        badge: "价值成长",
                      );
                      if (!context.mounted) return;
                      await Navigator.of(context).push(
                        MaterialPageRoute(
                          builder: (_) => ReportPage(
                            report: report,
                            watched: store.isWatched(row.code),
                            onToggleWatch: () => onToggleWatch(
                              code: row.code,
                              name: row.name,
                              badge: "价值成长",
                            ),
                          ),
                        ),
                      );
                      await onReload();
                    },
                    onToggleWatch: () => onToggleWatch(
                      code: row.code,
                      name: row.name,
                      badge: "价值成长",
                    ),
                  ),
                );
              },
            ),
    );
  }
}

class _ValueCard extends StatelessWidget {
  const _ValueCard({
    required this.row,
    required this.watched,
    required this.busy,
    required this.onOpen,
    required this.onToggleWatch,
  });

  final ValueStockRow row;
  final bool watched;
  final bool busy;
  final VoidCallback onOpen;
  final VoidCallback onToggleWatch;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final klassColor = row.undervalued ? scheme.primary : const Color(0xFFB07A2A);
    return Material(
      color: scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: klassColor.withValues(alpha: 0.28)),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: busy ? null : onOpen,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 6, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              CircleAvatar(
                radius: 16,
                backgroundColor: klassColor.withValues(alpha: 0.14),
                foregroundColor: klassColor,
                child: Text(
                  "${row.rank}",
                  style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "${row.name}  ${row.code}",
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      "${row.industry} · 连续 ${row.years} 年增长",
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                            color: scheme.onSurface.withValues(alpha: 0.65),
                          ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        _Chip(text: row.klass, strong: true, color: klassColor),
                        if (row.pe != null) _Chip(text: "PE ${row.pe!.toStringAsFixed(1)}"),
                        if (row.pePct != null)
                          _Chip(text: "分位 ${row.pePct!.toStringAsFixed(1)}%"),
                        if (row.peg != null) _Chip(text: "PEG ${row.peg!.toStringAsFixed(2)}"),
                        if (row.revY != null)
                          _Chip(text: "营收 ${row.revY!.toStringAsFixed(0)}%"),
                        if (row.profitY != null)
                          _Chip(text: "净利 ${row.profitY!.toStringAsFixed(0)}%"),
                      ],
                    ),
                    if (row.note.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      Text(
                        row.note,
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                              color: scheme.onSurface.withValues(alpha: 0.75),
                              height: 1.35,
                            ),
                      ),
                    ],
                  ],
                ),
              ),
              IconButton(
                tooltip: watched ? "移出自选" : "加入自选",
                onPressed: busy ? null : onToggleWatch,
                icon: Icon(watched ? Icons.star_rounded : Icons.star_outline_rounded),
                color: watched ? Colors.amber.shade700 : null,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Chip extends StatelessWidget {
  const _Chip({
    required this.text,
    this.strong = false,
    this.color,
  });

  final String text;
  final bool strong;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final ink = color ?? scheme.onSurface.withValues(alpha: 0.75);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: strong
            ? ink.withValues(alpha: 0.14)
            : scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: strong ? ink : scheme.onSurface.withValues(alpha: 0.75),
        ),
      ),
    );
  }
}
