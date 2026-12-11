import "package:flutter/material.dart";

import "../analysis/framework.dart";

class ReportPage extends StatelessWidget {
  const ReportPage({
    super.key,
    required this.report,
    this.watched = false,
    this.onToggleWatch,
  });

  final AnalysisReport report;
  final bool watched;
  final VoidCallback? onToggleWatch;

  @override
  Widget build(BuildContext context) {
    if (report.failed) {
      return Scaffold(
        appBar: AppBar(title: Text("${report.name} ${report.code}")),
        body: Padding(
          padding: const EdgeInsets.all(20),
          child: Text("报告没有生成。${report.error}"),
        ),
      );
    }

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Scaffold(
      backgroundColor: scheme.surface,
      body: CustomScrollView(
        slivers: [
          SliverAppBar(
            pinned: true,
            expandedHeight: 168,
            backgroundColor: scheme.primary,
            foregroundColor: scheme.onPrimary,
            actions: [
              if (onToggleWatch != null)
                IconButton(
                  tooltip: watched ? "移出自选" : "加入自选",
                  onPressed: onToggleWatch,
                  icon: Icon(watched ? Icons.star_rounded : Icons.star_outline_rounded),
                ),
            ],
            flexibleSpace: FlexibleSpaceBar(
              background: _HeroHeader(report: report),
            ),
          ),
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
            sliver: SliverList.list(
              children: [
                for (final item in report.hardFails)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: _AlertBanner(text: "硬伤：$item"),
                  ),
                _SectionLabel(text: "一眼看懂"),
                const SizedBox(height: 10),
                _ScoreStrip(report: report),
                const SizedBox(height: 16),
                _StoryCard(
                  eyebrow: "基本面",
                  title: _fundamentalLabel(report),
                  body: report.fundamentalStory,
                  tone: report.landmine == LayerStatus.fail ||
                          report.qualitative == LayerStatus.fail
                      ? _Tone.bad
                      : report.landmine == LayerStatus.warn
                      ? _Tone.warn
                      : _Tone.good,
                ),
                const SizedBox(height: 12),
                _StoryCard(
                  eyebrow: "短线",
                  title: report.shortTerm.title,
                  body:
                      "${report.shortTerm.verdict}\n\n${report.shortTerm.lines.join("\n")}",
                  tone: switch (report.shortTerm.status) {
                    LayerStatus.pass => _Tone.good,
                    LayerStatus.fail => _Tone.bad,
                    LayerStatus.warn => _Tone.warn,
                    LayerStatus.unknown => _Tone.neutral,
                  },
                ),
                const SizedBox(height: 12),
                _StoryCard(
                  eyebrow: "接下来",
                  title: "怎么做更稳妥",
                  body: report.nextStep,
                  tone: _Tone.action,
                ),
                const SizedBox(height: 22),
                _SectionLabel(text: "排雷红绿灯"),
                const SizedBox(height: 10),
                for (final item in report.checks)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: _CheckTile(item: item),
                  ),
                const SizedBox(height: 18),
                _SectionLabel(text: "想看细节再展开"),
                const SizedBox(height: 8),
                _DetailFold(
                  title: "生意与定性",
                  children: [
                    if (report.industry.isNotEmpty) "行业：${report.industry}",
                    if (report.businessLines.isNotEmpty)
                      "主营：${report.businessLines.join("，")}",
                    report.moat,
                    report.controllerText,
                    report.capitalText,
                    "商业模式：${report.businessModel}",
                  ],
                ),
                _DetailFold(
                  title: "赚钱能力（杜邦）",
                  children: [
                    ...report.roeSeries,
                    report.longRoe,
                    report.dupontConclusion,
                  ],
                ),
                _DetailFold(
                  title: "估值判断",
                  children: [
                    ...report.valuationLines,
                    "业务不确定性：${report.uncertainty}",
                    "状态标签：${report.valuationTag}",
                    ...report.cautions,
                  ],
                ),
                const SizedBox(height: 18),
                Text(
                  passIsNotBuy,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.error,
                    height: 1.4,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  disclaimer,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                    height: 1.4,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  String _fundamentalLabel(AnalysisReport report) {
    if (report.hardFails.isNotEmpty || report.landmine == LayerStatus.fail) {
      return "有硬伤，先避雷";
    }
    if (report.landmine == LayerStatus.warn ||
        report.qualitative == LayerStatus.warn) {
      return "能看，但要带着提醒";
    }
    if (report.qualitative == LayerStatus.pass &&
        report.landmine == LayerStatus.pass) {
      return "暂无框架内硬伤";
    }
    return "基本面还要再甄别";
  }
}

enum _Tone { good, warn, bad, neutral, action }

class _HeroHeader extends StatelessWidget {
  const _HeroHeader({required this.report});

  final AnalysisReport report;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            scheme.primary,
            Color.lerp(scheme.primary, scheme.tertiary, 0.35)!,
          ],
        ),
      ),
      child: SafeArea(
        bottom: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(56, 12, 56, 18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                "${report.name}  ${report.code}",
                style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                  color: scheme.onPrimary,
                  fontWeight: FontWeight.w700,
                  height: 1.15,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                report.headline,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  color: scheme.onPrimary.withValues(alpha: 0.95),
                  height: 1.3,
                ),
              ),
              const Spacer(),
              Text(
                "${report.reportPeriod} · 完整度 ${report.completeness}% · ${report.lifecycle}",
                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: scheme.onPrimary.withValues(alpha: 0.75),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      style: Theme.of(context).textTheme.titleMedium?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: 0.2,
      ),
    );
  }
}

class _ScoreStrip extends StatelessWidget {
  const _ScoreStrip({required this.report});

  final AnalysisReport report;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(child: _ScoreChip(label: "定性", status: report.qualitative)),
        const SizedBox(width: 8),
        Expanded(child: _ScoreChip(label: "杜邦", status: report.dupont)),
        const SizedBox(width: 8),
        Expanded(child: _ScoreChip(label: "排雷", status: report.landmine)),
        const SizedBox(width: 8),
        Expanded(child: _ScoreChip(label: "估值", status: report.valuation)),
      ],
    );
  }
}

class _ScoreChip extends StatelessWidget {
  const _ScoreChip({required this.label, required this.status});

  final String label;
  final LayerStatus status;

  @override
  Widget build(BuildContext context) {
    final colors = _statusColors(context, status);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
      decoration: BoxDecoration(
        color: colors.$1,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        children: [
          Text(
            label,
            style: Theme.of(context).textTheme.labelMedium?.copyWith(
              color: colors.$2.withValues(alpha: 0.8),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            status.label,
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.labelLarge?.copyWith(
              color: colors.$2,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }
}

class _StoryCard extends StatelessWidget {
  const _StoryCard({
    required this.eyebrow,
    required this.title,
    required this.body,
    required this.tone,
  });

  final String eyebrow;
  final String title;
  final String body;
  final _Tone tone;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (bg, fg, accent) = switch (tone) {
      _Tone.good => (
        const Color(0xFFE8F5EF),
        const Color(0xFF12352A),
        const Color(0xFF1F7A57),
      ),
      _Tone.warn => (
        const Color(0xFFFFF4E5),
        const Color(0xFF4A2E0C),
        const Color(0xFFB86E00),
      ),
      _Tone.bad => (
        const Color(0xFFFDECEC),
        const Color(0xFF4A1414),
        const Color(0xFFB42318),
      ),
      _Tone.neutral => (
        scheme.surfaceContainerHighest,
        scheme.onSurface,
        scheme.outline,
      ),
      _Tone.action => (
        const Color(0xFFEAF1F8),
        const Color(0xFF16324A),
        const Color(0xFF2F6FAD),
      ),
    };

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(18),
        border: Border(left: BorderSide(color: accent, width: 4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            eyebrow.toUpperCase(),
            style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: accent,
              fontWeight: FontWeight.w700,
              letterSpacing: 1.1,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            title,
            style: Theme.of(context).textTheme.titleLarge?.copyWith(
              color: fg,
              fontWeight: FontWeight.w700,
              height: 1.25,
            ),
          ),
          const SizedBox(height: 10),
          Text(
            body,
            style: Theme.of(context).textTheme.bodyLarge?.copyWith(
              color: fg.withValues(alpha: 0.92),
              height: 1.55,
            ),
          ),
        ],
      ),
    );
  }
}

class _CheckTile extends StatelessWidget {
  const _CheckTile({required this.item});

  final CheckItem item;

  @override
  Widget build(BuildContext context) {
    final colors = _lightColors(context, item.light);
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerLowest,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: Theme.of(context).colorScheme.outlineVariant.withValues(alpha: 0.55),
        ),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 10,
            height: 10,
            margin: const EdgeInsets.only(top: 5),
            decoration: BoxDecoration(color: colors.$1, shape: BoxShape.circle),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        "${item.group} · ${item.name}",
                        style: Theme.of(context).textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    Text(
                      item.light.label,
                      style: Theme.of(context).textTheme.labelMedium?.copyWith(
                        color: colors.$1,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Text(item.value, style: Theme.of(context).textTheme.bodyMedium),
                const SizedBox(height: 4),
                Text(
                  item.note,
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: Theme.of(context).colorScheme.onSurfaceVariant,
                    height: 1.4,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _DetailFold extends StatelessWidget {
  const _DetailFold({required this.title, required this.children});

  final String title;
  final List<String> children;

  @override
  Widget build(BuildContext context) {
    final lines = children.where((item) => item.trim().isNotEmpty).toList();
    if (lines.isEmpty) return const SizedBox.shrink();
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      elevation: 0,
      color: Theme.of(context).colorScheme.surfaceContainerHighest.withValues(alpha: 0.55),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 14),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
          title: Text(
            title,
            style: Theme.of(context).textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          children: [
            for (final line in lines)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Text(line, style: const TextStyle(height: 1.45)),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _AlertBanner extends StatelessWidget {
  const _AlertBanner({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: scheme.errorContainer,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Text(
        text,
        style: TextStyle(
          color: scheme.onErrorContainer,
          fontWeight: FontWeight.w600,
          height: 1.4,
        ),
      ),
    );
  }
}

(Color, Color) _statusColors(BuildContext context, LayerStatus status) {
  return switch (status) {
    LayerStatus.pass => (const Color(0xFFD9F0E5), const Color(0xFF145C3F)),
    LayerStatus.warn => (const Color(0xFFFFE9CC), const Color(0xFF8A4B00)),
    LayerStatus.fail => (const Color(0xFFFADDDD), const Color(0xFF9B1C1C)),
    LayerStatus.unknown => (
      Theme.of(context).colorScheme.surfaceContainerHighest,
      Theme.of(context).colorScheme.onSurfaceVariant,
    ),
  };
}

(Color, Color) _lightColors(BuildContext context, Light light) {
  return switch (light) {
    Light.green => (const Color(0xFF1F7A57), const Color(0xFF1F7A57)),
    Light.yellow => (const Color(0xFFB86E00), const Color(0xFFB86E00)),
    Light.red => (const Color(0xFFB42318), const Color(0xFFB42318)),
    Light.na => (
      Theme.of(context).colorScheme.outline,
      Theme.of(context).colorScheme.outline,
    ),
  };
}
