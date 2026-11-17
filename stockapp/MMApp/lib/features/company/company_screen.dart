import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../state/app_controller.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";
import "notice_timeline.dart";
import "segment_panel.dart";
import "trend_chart.dart";

class CompanyScreen extends ConsumerStatefulWidget {
  const CompanyScreen({super.key, required this.code});

  final String code;

  @override
  ConsumerState<CompanyScreen> createState() => _CompanyScreenState();
}

class _CompanyScreenState extends ConsumerState<CompanyScreen> {
  var _profileOpen = false;

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(appControllerProvider);
    final snapshot = state.snapshots[widget.code];
    WatchCompany? company;
    for (final item in state.watch) {
      if (item.code == widget.code) company = item;
    }
    final loading = state.loading.contains(widget.code);
    final title = snapshot?.name ?? company?.name ?? widget.code;
    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        actions: [
          IconButton(
            tooltip: "刷新",
            onPressed: loading
                ? null
                : () => ref
                      .read(appControllerProvider.notifier)
                      .refreshOne(widget.code),
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            tooltip: "移出监测",
            onPressed: () => _remove(context, title),
            icon: const Icon(Icons.delete_outline),
          ),
        ],
      ),
      body: PageFrame(
        child: snapshot == null
            ? Center(
                child: loading
                    ? const CircularProgressIndicator()
                    : const Text("还没有这份公司的数据"),
              )
            : ListView(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
                children: [
                  if (loading) const LinearProgressIndicator(minHeight: 2),
                  _Header(
                    snapshot: snapshot,
                    profileOpen: _profileOpen,
                    onToggle: () {
                      setState(() => _profileOpen = !_profileOpen);
                    },
                  ),
                  const SectionTitle("现在与以后"),
                  _OutlookCard(outlook: snapshot.outlook),
                  if (snapshot.inflections.isNotEmpty) ...[
                    const SectionTitle("业绩拐点"),
                    for (final item in snapshot.inflections.take(8))
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: _InflectionTile(item: item),
                      ),
                  ],
                  PerformanceCharts(
                    periods: snapshot.periods,
                    quarters: snapshot.quarters,
                  ),
                  const SectionTitle("报告期对照"),
                  _PeriodTable(periods: snapshot.periods),
                  const SizedBox(height: 8),
                  SegmentPanel(segments: snapshot.segments),
                  const SizedBox(height: 8),
                  NoticeTimeline(
                    notices: snapshot.notices,
                    forecasts: snapshot.forecasts,
                  ),
                  if (snapshot.warnings.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    Text(
                      "部分数据没有取到：${snapshot.warnings.join("、")}",
                      style: const TextStyle(
                        color: AppColors.inkSoft,
                        fontSize: 12,
                      ),
                    ),
                  ],
                  const SizedBox(height: 16),
                  Text(
                    "数据整理自公开定期报告、业绩预告和主营构成，更新于 ${formatClock(snapshot.fetchedAt)}。仅供研究，不构成投资建议。",
                    style: const TextStyle(
                      color: AppColors.inkSoft,
                      fontSize: 12,
                      height: 1.4,
                    ),
                  ),
                ],
              ),
      ),
    );
  }

  Future<void> _remove(BuildContext context, String title) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text("移出监测"),
        content: Text("不再监测 $title，本地缓存会一并删除。"),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text("取消"),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text("移出"),
          ),
        ],
      ),
    );
    if (ok != true || !context.mounted) return;
    await ref.read(appControllerProvider.notifier).removeCompany(widget.code);
    if (context.mounted) Navigator.pop(context);
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.snapshot,
    required this.profileOpen,
    required this.onToggle,
  });

  final CompanySnapshot snapshot;
  final bool profileOpen;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    final quote = snapshot.quote;
    final latest = snapshot.periods.isEmpty ? null : snapshot.periods.first;
    final profile = snapshot.profile;
    return SoftCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(
                snapshot.code,
                style: const TextStyle(
                  color: AppColors.inkSoft,
                  fontWeight: FontWeight.w700,
                ),
              ),
              if ((profile?.industry ?? "").isNotEmpty) ...[
                const SizedBox(width: 8),
                Text(
                  profile!.industry,
                  style: const TextStyle(color: AppColors.teal),
                ),
              ],
              const Spacer(),
              StanceChip(snapshot.outlook.stance),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 16,
            runSpacing: 6,
            children: [
              _QuoteBit(label: "现价", value: formatPrice(quote?.price)),
              _QuoteBit(
                label: "涨跌",
                value: formatPct(quote?.changePct, signed: true),
                color: yoyColor(quote?.changePct),
              ),
              _QuoteBit(
                label: "市盈率",
                value: quote?.pe == null ? "—" : quote!.pe!.toStringAsFixed(1),
              ),
              _QuoteBit(
                label: "市净率",
                value: quote?.pb == null ? "—" : quote!.pb!.toStringAsFixed(2),
              ),
              _QuoteBit(label: "市值", value: formatCap(quote?.marketCap)),
            ],
          ),
          if (latest != null) ...[
            const SizedBox(height: 14),
            Text(
              latest.reportName.isEmpty
                  ? periodTitle(latest.reportDate)
                  : latest.reportName,
              style: const TextStyle(fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 18,
              runSpacing: 8,
              children: [
                _Metric(
                  label: "营收",
                  value: formatYi(latest.revenue),
                  yoy: latest.revenueYoy,
                ),
                _Metric(
                  label: "归母净利",
                  value: formatYi(latest.netProfit),
                  yoy: latest.profitYoy,
                ),
                _Metric(label: "毛利率", value: formatPct(latest.grossMargin)),
                _Metric(label: "净资产收益率", value: formatPct(latest.roe)),
              ],
            ),
          ],
          if ((profile?.profile ?? "").isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              profile!.profile,
              maxLines: profileOpen ? 12 : 3,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(height: 1.45, color: AppColors.inkSoft),
            ),
            TextButton(
              onPressed: onToggle,
              child: Text(profileOpen ? "收起简介" : "展开简介"),
            ),
          ],
        ],
      ),
    );
  }
}

class _OutlookCard extends StatelessWidget {
  const _OutlookCard({required this.outlook});

  final Outlook outlook;

  @override
  Widget build(BuildContext context) {
    return SoftCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            outlook.headline,
            style: const TextStyle(
              fontSize: 16,
              height: 1.45,
              fontWeight: FontWeight.w700,
            ),
          ),
          if (outlook.revenueCagr != null || outlook.profitCagr != null) ...[
            const SizedBox(height: 8),
            Text(
              "年报复合增速  营收 ${formatPct(outlook.revenueCagr, signed: true)}  ·  净利 ${formatPct(outlook.profitCagr, signed: true)}",
              style: const TextStyle(color: AppColors.inkSoft),
            ),
          ],
          const SizedBox(height: 14),
          const Text("当前业绩", style: TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 8),
          BulletList(outlook.nowPoints),
          const Text("往后看", style: TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 8),
          BulletList(outlook.futurePoints),
          const Text("需要留意", style: TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 8),
          BulletList(outlook.risks),
        ],
      ),
    );
  }
}

class _InflectionTile extends StatelessWidget {
  const _InflectionTile({required this.item});

  final Inflection item;

  @override
  Widget build(BuildContext context) {
    final up = item.direction == InflectionDirection.up;
    final color = directionColor(up);
    return SoftCard(
      padding: const EdgeInsets.all(14),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(up ? Icons.trending_up : Icons.trending_down, color: color),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "${item.kind.label} · ${item.title}",
                  style: const TextStyle(fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 4),
                Text(item.detail, style: const TextStyle(height: 1.4)),
                const SizedBox(height: 4),
                Text(
                  formatDay(item.reportDate),
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.inkSoft,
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

class _PeriodTable extends StatelessWidget {
  const _PeriodTable({required this.periods});

  final List<FinancePeriod> periods;

  @override
  Widget build(BuildContext context) {
    final rows = periods.take(12).toList();
    if (rows.isEmpty) return const SoftCard(child: Text("没有财务指标。"));
    return SoftCard(
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: DataTable(
          headingTextStyle: const TextStyle(
            fontWeight: FontWeight.w800,
            color: AppColors.ink,
            fontSize: 13,
          ),
          columns: const [
            DataColumn(label: Text("报告期")),
            DataColumn(label: Text("营收")),
            DataColumn(label: Text("营收同比")),
            DataColumn(label: Text("归母净利")),
            DataColumn(label: Text("净利同比")),
            DataColumn(label: Text("毛利率")),
          ],
          rows: [
            for (final item in rows)
              DataRow(
                cells: [
                  DataCell(
                    Text(
                      item.reportName.isEmpty
                          ? periodTitle(item.reportDate)
                          : item.reportName,
                    ),
                  ),
                  DataCell(Text(formatYi(item.revenue))),
                  DataCell(YoyText(item.revenueYoy)),
                  DataCell(Text(formatYi(item.netProfit))),
                  DataCell(YoyText(item.profitYoy)),
                  DataCell(Text(formatPct(item.grossMargin))),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _Metric extends StatelessWidget {
  const _Metric({required this.label, required this.value, this.yoy});

  final String label;
  final String value;
  final double? yoy;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: const TextStyle(fontSize: 12, color: AppColors.inkSoft),
        ),
        const SizedBox(height: 2),
        Text(
          value,
          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
        ),
        if (yoy != null) YoyText(yoy),
      ],
    );
  }
}

class _QuoteBit extends StatelessWidget {
  const _QuoteBit({required this.label, required this.value, this.color});

  final String label;
  final String value;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    return RichText(
      text: TextSpan(
        style: const TextStyle(color: AppColors.inkSoft, fontSize: 13),
        children: [
          TextSpan(text: "$label "),
          TextSpan(
            text: value,
            style: TextStyle(
              color: color ?? AppColors.ink,
              fontWeight: FontWeight.w800,
            ),
          ),
        ],
      ),
    );
  }
}
