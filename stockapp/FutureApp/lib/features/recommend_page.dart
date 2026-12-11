import "package:flutter/material.dart";
import "package:google_fonts/google_fonts.dart";

import "../analysis/framework.dart";
import "../mail/mail_parser.dart";
import "../storage/app_store.dart";
import "progress_banner.dart";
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

class RecommendPage extends StatelessWidget {
  const RecommendPage({
    super.key,
    required this.store,
    required this.busy,
    required this.status,
    required this.progressCurrent,
    required this.progressTotal,
    required this.onOpen,
    required this.onToggleWatch,
    required this.onReload,
  });

  final AppStore store;
  final bool busy;
  final String? status;
  final int? progressCurrent;
  final int? progressTotal;
  final OpenPickFn onOpen;
  final ToggleWatchFn onToggleWatch;
  final Future<void> Function() onReload;

  @override
  Widget build(BuildContext context) {
    final picks = store.mailItems;
    final resonance = store.resonanceItems;
    final etfs = store.etfRows;
    final early = store.earlyRows;
    final scheme = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text("今日优选"),
        actions: [
          if (picks.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(
                child: Text(
                  "${picks.length} 只",
                  style: Theme.of(context).textTheme.labelLarge,
                ),
              ),
            ),
        ],
      ),
      body: Column(
        children: [
          ProgressBanner(
            busy: busy,
            message: busy
                ? status
                : [
                    if (status != null) status!,
                    if (store.lastMailSubject != null) "当前邮件：${store.lastMailSubject}",
                  ].join("\n"),
            current: progressCurrent,
            total: progressTotal,
            lastCheck: store.lastCheck,
          ),
          Expanded(
            child: picks.isEmpty && etfs.isEmpty && early.isEmpty
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(28),
                      child: Text(
                        busy
                            ? "正在读取邮件并做共振筛选…"
                            : "点右下角检查邮箱。会同时读取短线票、行业 ETF 和高增前夜，再挑信号共振的标的。",
                        textAlign: TextAlign.center,
                        style: Theme.of(context).textTheme.bodyLarge,
                      ),
                    ),
                  )
                : ListView(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
                    children: [
                      _SummaryStrip(
                        pickCount: picks.length,
                        resonanceCount: resonance.length,
                        etfCount: etfs.length,
                        earlyCount: early.length,
                      ),
                      if (resonance.isNotEmpty) ...[
                        const SizedBox(height: 18),
                        _SectionTitle(
                          title: "信号共振",
                          subtitle: "短线 + 行业/前夜至少两边对上，优先看这里",
                          color: scheme.primary,
                        ),
                        const SizedBox(height: 10),
                        for (final item in resonance)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: _PickCard(
                              item: item,
                              highlight: true,
                              rank: resonance.indexOf(item) + 1,
                              busy: busy,
                              onOpen: () => _open(context, item),
                              onToggleWatch: () => onToggleWatch(
                                code: item.pick.code,
                                name: item.pick.name,
                                badge: item.pick.badge,
                              ),
                            ),
                          ),
                      ],
                      if (picks.where((item) => !item.pick.resonance).isNotEmpty) ...[
                        const SizedBox(height: 12),
                        _SectionTitle(
                          title: "今日优选",
                          subtitle: "过短线硬筛或前夜可跟踪，合计不超过 20 只",
                          color: scheme.tertiary,
                        ),
                        const SizedBox(height: 10),
                        for (final item in picks.where((item) => !item.pick.resonance))
                          Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: _PickCard(
                              item: item,
                              highlight: false,
                              rank: picks.indexOf(item) + 1,
                              busy: busy,
                              onOpen: () => _open(context, item),
                              onToggleWatch: () => onToggleWatch(
                                code: item.pick.code,
                                name: item.pick.name,
                                badge: item.pick.badge,
                              ),
                            ),
                          ),
                      ],
                      if (etfs.isNotEmpty) ...[
                        const SizedBox(height: 12),
                        _SectionTitle(
                          title: "行业 ETF",
                          subtitle: "看价格状态和盈利信号，帮你判断板块冷热",
                          color: const Color(0xFF2F6FAD),
                        ),
                        const SizedBox(height: 10),
                        SizedBox(
                          height: 148,
                          child: ListView.separated(
                            scrollDirection: Axis.horizontal,
                            itemCount: etfs.length,
                            separatorBuilder: (_, __) => const SizedBox(width: 10),
                            itemBuilder: (context, index) => _EtfCard(row: etfs[index]),
                          ),
                        ),
                      ],
                      if (early.isNotEmpty) ...[
                        const SizedBox(height: 18),
                        _SectionTitle(
                          title: "高增前夜",
                          subtitle: "主题增速还在酝酿或刚抬头，不等于马上涨",
                          color: const Color(0xFFB07A2A),
                        ),
                        const SizedBox(height: 10),
                        for (final row in early.take(12))
                          Padding(
                            padding: const EdgeInsets.only(bottom: 8),
                            child: _EarlyTile(
                              row: row,
                              busy: busy,
                              onOpen: () async {
                                final report = await onOpen(
                                  row.code,
                                  name: row.name,
                                  badge: "高增前夜",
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
                                        badge: "高增前夜",
                                      ),
                                    ),
                                  ),
                                );
                                await onReload();
                              },
                            ),
                          ),
                      ],
                    ],
                  ),
          ),
        ],
      ),
    );
  }

  Future<void> _open(BuildContext context, SavedPick item) async {
    final current = item.report ??
        await onOpen(
          item.pick.code,
          name: item.pick.name,
          badge: item.pick.badge,
        );
    if (!context.mounted) return;
    await Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => ReportPage(
          report: current,
          watched: store.isWatched(current.code),
          onToggleWatch: () => onToggleWatch(
            code: current.code,
            name: current.name,
            badge: current.mailBadge ?? item.pick.badge,
          ),
        ),
      ),
    );
    await onReload();
  }
}

class _SummaryStrip extends StatelessWidget {
  const _SummaryStrip({
    required this.pickCount,
    required this.resonanceCount,
    required this.etfCount,
    required this.earlyCount,
  });

  final int pickCount;
  final int resonanceCount;
  final int etfCount;
  final int earlyCount;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [
            scheme.primary.withValues(alpha: 0.12),
            scheme.tertiary.withValues(alpha: 0.10),
          ],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(18),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            "先看共振，再看行业，最后才看名单",
            style: GoogleFonts.notoSerifSc(
              fontSize: 18,
              fontWeight: FontWeight.w700,
              height: 1.25,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            "把邮件里的短线票、行业 ETF、高增前夜叠在一起；两边以上对上的，才会进「信号共振」。",
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: scheme.onSurface.withValues(alpha: 0.72),
                  height: 1.4,
                ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              _StatChip(label: "共振", value: "$resonanceCount"),
              _StatChip(label: "优选", value: "$pickCount"),
              _StatChip(label: "行业ETF", value: "$etfCount"),
              _StatChip(label: "前夜", value: "$earlyCount"),
            ],
          ),
        ],
      ),
    );
  }
}

class _StatChip extends StatelessWidget {
  const _StatChip({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: scheme.surface.withValues(alpha: 0.85),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text.rich(
        TextSpan(
          children: [
            TextSpan(
              text: "$value ",
              style: TextStyle(
                fontWeight: FontWeight.w800,
                color: scheme.primary,
              ),
            ),
            TextSpan(
              text: label,
              style: TextStyle(
                color: scheme.onSurface.withValues(alpha: 0.7),
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle({
    required this.title,
    required this.subtitle,
    required this.color,
  });

  final String title;
  final String subtitle;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Container(
              width: 4,
              height: 18,
              decoration: BoxDecoration(
                color: color,
                borderRadius: BorderRadius.circular(4),
              ),
            ),
            const SizedBox(width: 8),
            Text(
              title,
              style: GoogleFonts.notoSerifSc(
                fontSize: 17,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        Padding(
          padding: const EdgeInsets.only(left: 12),
          child: Text(
            subtitle,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.62),
                ),
          ),
        ),
      ],
    );
  }
}

class _PickCard extends StatelessWidget {
  const _PickCard({
    required this.item,
    required this.highlight,
    required this.rank,
    required this.busy,
    required this.onOpen,
    required this.onToggleWatch,
  });

  final SavedPick item;
  final bool highlight;
  final int rank;
  final bool busy;
  final VoidCallback onOpen;
  final VoidCallback onToggleWatch;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final pick = item.pick;
    final report = item.report;
    final border = highlight ? scheme.primary.withValues(alpha: 0.35) : scheme.outlineVariant;
    return Material(
      color: highlight ? scheme.primary.withValues(alpha: 0.06) : scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: border),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: busy ? null : onOpen,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 8, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              CircleAvatar(
                radius: 16,
                backgroundColor: highlight
                    ? scheme.primary
                    : scheme.primaryContainer,
                foregroundColor: highlight
                    ? scheme.onPrimary
                    : scheme.onPrimaryContainer,
                child: Text(
                  "$rank",
                  style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "${pick.name}  ${pick.code}",
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      report == null
                          ? (pick.snippet.isEmpty ? "点开看为什么留下它" : pick.snippet)
                          : report.failed
                              ? "报告没生成"
                              : report.headline,
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                            color: scheme.onSurface.withValues(alpha: 0.75),
                            height: 1.35,
                          ),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        for (final tag in [
                          pick.badge,
                          if (pick.theme != null) pick.theme!,
                          if (pick.industrySignal != null) "行业${pick.industrySignal}",
                          if (report != null && !report.failed) report.shortTerm.title,
                          ...pick.tags.where(
                            (tag) =>
                                tag != pick.badge &&
                                tag != pick.theme &&
                                tag != "信号共振" &&
                                !(pick.industrySignal != null && tag == "行业${pick.industrySignal}"),
                          ).take(2),
                        ].toSet())
                          _Tag(text: tag, strong: tag == "信号共振" || tag == pick.badge),
                      ],
                    ),
                  ],
                ),
              ),
              IconButton(
                tooltip: item.watched ? "移出自选" : "加入自选",
                onPressed: busy ? null : onToggleWatch,
                icon: Icon(item.watched ? Icons.star_rounded : Icons.star_outline_rounded),
                color: item.watched ? Colors.amber.shade700 : null,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Tag extends StatelessWidget {
  const _Tag({required this.text, this.strong = false});
  final String text;
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: strong ? scheme.primary.withValues(alpha: 0.14) : scheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: strong ? scheme.primary : scheme.onSurface.withValues(alpha: 0.75),
        ),
      ),
    );
  }
}

class _EtfCard extends StatelessWidget {
  const _EtfCard({required this.row});
  final EtfBoardRow row;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final tone = _signalColor(row.signal, scheme);
    return Container(
      width: 196,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: scheme.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: tone.withValues(alpha: 0.35)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            row.name,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
          ),
          const SizedBox(height: 2),
          Text(
            "${row.group} · ${row.etf.isEmpty ? "无ETF" : row.etf}",
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const Spacer(),
          Text(
            row.signal,
            style: TextStyle(
              color: tone,
              fontWeight: FontWeight.w800,
              fontSize: 16,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            "价格${row.priceState} · 盈利${row.earnState}",
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: scheme.onSurface.withValues(alpha: 0.65),
                ),
          ),
          if (row.ret4w != null)
            Text(
              "近4周 ${row.ret4w! >= 0 ? "+" : ""}${row.ret4w!.toStringAsFixed(1)}%",
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ],
      ),
    );
  }
}

class _EarlyTile extends StatelessWidget {
  const _EarlyTile({
    required this.row,
    required this.busy,
    required this.onOpen,
  });

  final EarlyThemeRow row;
  final bool busy;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Material(
      color: scheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: scheme.outlineVariant),
      ),
      child: ListTile(
        onTap: busy ? null : onOpen,
        title: Text("${row.name}  ${row.code}", style: const TextStyle(fontWeight: FontWeight.w700)),
        subtitle: Text(
          [
            "${row.theme} · ${row.stage} · ${row.signal}",
            if (row.revLatest != null) "最新营收同比 ${row.revLatest!.toStringAsFixed(1)}%",
            if (row.note.isNotEmpty) row.note,
          ].join("\n"),
        ),
        isThreeLine: true,
        trailing: Text(
          row.priceState,
          style: TextStyle(
            color: _priceColor(row.priceState, scheme),
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
    );
  }
}

Color _signalColor(String signal, ColorScheme scheme) {
  switch (signal) {
    case "共振定投":
    case "价格先行":
      return scheme.primary;
    case "等价格企稳":
      return const Color(0xFFB07A2A);
    case "走弱":
    case "过热":
      return scheme.error;
    default:
      return scheme.tertiary;
  }
}

Color _priceColor(String state, ColorScheme scheme) {
  switch (state) {
    case "抬升":
    case "反弹":
    case "定投":
      return scheme.primary;
    case "走弱":
    case "下跌":
      return scheme.error;
    default:
      return scheme.onSurface.withValues(alpha: 0.65);
  }
}
