import "package:flutter/material.dart";

import "../../analysis/segment_analyzer.dart";
import "../../format.dart";
import "../../models/models.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";

class SegmentPanel extends StatefulWidget {
  const SegmentPanel({super.key, required this.segments});

  final List<BizSegment> segments;

  @override
  State<SegmentPanel> createState() => _SegmentPanelState();
}

class _SegmentPanelState extends State<SegmentPanel> {
  String _type = "2";

  @override
  Widget build(BuildContext context) {
    final dates = _dates(widget.segments, _type);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionTitle("业务分支"),
        Wrap(
          spacing: 8,
          children: [
            for (final item in const [("2", "产品"), ("3", "地区"), ("1", "行业")])
              ChoiceChip(
                label: Text(item.$2),
                selected: _type == item.$1,
                onSelected: (_) => setState(() => _type = item.$1),
              ),
          ],
        ),
        const SizedBox(height: 12),
        if (dates.isEmpty)
          const SoftCard(child: Text("暂无这一维度的主营构成。银行、保险等公司通常不按产品线披露收入。"))
        else ...[
          _LatestBreakdown(
            segments: widget.segments,
            type: _type,
            date: dates.first,
          ),
          const SizedBox(height: 12),
          _AnnualTable(segments: widget.segments, type: _type),
          const SizedBox(height: 8),
          for (final line in describeSegments(widget.segments, _type))
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Text(line, style: const TextStyle(height: 1.45)),
            ),
        ],
      ],
    );
  }
}

class _LatestBreakdown extends StatelessWidget {
  const _LatestBreakdown({
    required this.segments,
    required this.type,
    required this.date,
  });

  final List<BizSegment> segments;
  final String type;
  final DateTime date;

  @override
  Widget build(BuildContext context) {
    final rows =
        segments
            .where(
              (item) =>
                  item.type == type &&
                  sameDay(item.reportDate, date) &&
                  !isNoiseSegment(item.name),
            )
            .toList()
          ..sort((a, b) => (b.income ?? 0).compareTo(a.income ?? 0));
    final shown = rows.take(8).toList();
    final maxRatio = shown.fold<double>(1, (max, item) {
      final ratio = item.ratio ?? 0;
      return ratio > max ? ratio : max;
    });
    return SoftCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            "最新拆解 · ${periodTitle(date)}",
            style: const TextStyle(fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 12),
          for (final item in shown) ...[
            Row(
              children: [
                Expanded(
                  child: Text(
                    item.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Text(
                  formatYi(item.income),
                  style: const TextStyle(
                    fontFeatures: [FontFeature.tabularFigures()],
                  ),
                ),
                const SizedBox(width: 10),
                SizedBox(width: 62, child: YoyText(item.yoy)),
              ],
            ),
            const SizedBox(height: 4),
            ClipRRect(
              borderRadius: BorderRadius.circular(99),
              child: LinearProgressIndicator(
                minHeight: 8,
                value: ((item.ratio ?? 0) / maxRatio).clamp(0, 1),
                backgroundColor: AppColors.line,
                color: AppColors.teal,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              "占比 ${formatPct(item.ratio)} · 毛利率 ${formatPct(item.grossMargin)}"
              "${item.ratioDelta == null ? "" : " · 占比变化 ${formatPct(item.ratioDelta, signed: true)}"}",
              style: const TextStyle(fontSize: 12, color: AppColors.inkSoft),
            ),
            const SizedBox(height: 12),
          ],
        ],
      ),
    );
  }
}

class _AnnualTable extends StatelessWidget {
  const _AnnualTable({required this.segments, required this.type});

  final List<BizSegment> segments;
  final String type;

  @override
  Widget build(BuildContext context) {
    final years = _dates(segments, type)
        .where((date) => date.month == 12 && date.day == 31)
        .take(3)
        .toList()
        .reversed
        .toList();
    if (years.isEmpty) return const SizedBox.shrink();
    final names = <String>[];
    for (final date in years) {
      final rows =
          segments
              .where(
                (item) =>
                    item.type == type &&
                    sameDay(item.reportDate, date) &&
                    !isNoiseSegment(item.name),
              )
              .toList()
            ..sort((a, b) => (b.income ?? 0).compareTo(a.income ?? 0));
      for (final row in rows.take(6)) {
        if (!names.contains(row.name)) names.add(row.name);
      }
    }
    if (names.isEmpty) return const SizedBox.shrink();
    return SoftCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text("近三年年报对照", style: TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 10),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              headingTextStyle: const TextStyle(
                fontWeight: FontWeight.w800,
                color: AppColors.ink,
                fontSize: 13,
              ),
              dataTextStyle: const TextStyle(
                color: AppColors.ink,
                fontSize: 13,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
              columns: [
                const DataColumn(label: Text("业务")),
                for (final year in years)
                  DataColumn(label: Text("${year.year}")),
                const DataColumn(label: Text("最新同比")),
                const DataColumn(label: Text("毛利率")),
              ],
              rows: [
                for (final name in names)
                  DataRow(
                    cells: [
                      DataCell(Text(name)),
                      for (final year in years)
                        DataCell(
                          Text(
                            formatYi(
                              _income(segments, type, name, year),
                              digits: 1,
                            ),
                          ),
                        ),
                      DataCell(
                        YoyText(_latest(segments, type, name, years.last)?.yoy),
                      ),
                      DataCell(
                        Text(
                          formatPct(
                            _latest(
                              segments,
                              type,
                              name,
                              years.last,
                            )?.grossMargin,
                          ),
                        ),
                      ),
                    ],
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

List<DateTime> _dates(List<BizSegment> segments, String type) {
  final unique = <String, DateTime>{};
  for (final item in segments) {
    if (item.type != type || isNoiseSegment(item.name)) continue;
    unique[dayKey(item.reportDate)] = item.reportDate;
  }
  final dates = unique.values.toList()..sort((a, b) => b.compareTo(a));
  return dates;
}

double? _income(
  List<BizSegment> segments,
  String type,
  String name,
  DateTime date,
) {
  for (final item in segments) {
    if (item.type == type &&
        item.name == name &&
        sameDay(item.reportDate, date)) {
      return item.income;
    }
  }
  return null;
}

BizSegment? _latest(
  List<BizSegment> segments,
  String type,
  String name,
  DateTime date,
) {
  for (final item in segments) {
    if (item.type == type &&
        item.name == name &&
        sameDay(item.reportDate, date)) {
      return item;
    }
  }
  return null;
}
