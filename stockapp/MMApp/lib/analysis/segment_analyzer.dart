import "../format.dart";
import "../models/models.dart";

bool isNoiseSegment(String name) {
  if (name.trim().isEmpty) return true;
  const noise = ["其他(补充)", "其他（补充）", "合计", "内部抵销", "内部抵消", "抵销", "抵消"];
  return noise.any(name.contains);
}

List<BizSegment> withSegmentChanges(List<BizSegment> raw) {
  final index = <String, BizSegment>{};
  for (final item in raw) {
    index["${item.type}|${item.name}|${dayKey(item.reportDate)}"] = item;
  }
  return [
    for (final item in raw)
      () {
        final prevDate = DateTime(
          item.reportDate.year - 1,
          item.reportDate.month,
          item.reportDate.day,
        );
        final prev = index["${item.type}|${item.name}|${dayKey(prevDate)}"];
        double? yoy;
        if (prev?.income != null && prev!.income != 0 && item.income != null) {
          yoy = (item.income! / prev.income! - 1) * 100;
        }
        double? delta;
        if (item.ratio != null && prev?.ratio != null) {
          delta = item.ratio! - prev!.ratio!;
        }
        return BizSegment(
          reportDate: item.reportDate,
          type: item.type,
          name: item.name,
          income: item.income,
          ratio: item.ratio,
          grossMargin: item.grossMargin,
          profit: item.profit,
          yoy: yoy,
          ratioDelta: delta,
        );
      }(),
  ];
}

List<String> describeSegments(List<BizSegment> segments, String type) {
  final rows = segments
      .where((item) => item.type == type && !isNoiseSegment(item.name))
      .toList();
  if (rows.isEmpty) return const [];
  final latestDate = rows
      .map((item) => item.reportDate)
      .reduce((a, b) => a.isAfter(b) ? a : b);
  final latest =
      rows.where((item) => sameDay(item.reportDate, latestDate)).toList()
        ..sort((a, b) => (b.income ?? 0).compareTo(a.income ?? 0));
  if (latest.isEmpty) return const [];

  final lines = <String>[];
  final head = latest
      .take(3)
      .map((item) {
        final ratio = item.ratio == null ? "" : " ${formatPct(item.ratio)}";
        return "${item.name}$ratio";
      })
      .join("、");
  lines.add("${periodTitle(latestDate)}前几项：$head。");

  BizSegment? grow;
  BizSegment? drag;
  for (final item in latest) {
    if (item.income == null || item.yoy == null) continue;
    final delta = item.income! - item.income! / (1 + item.yoy! / 100);
    if (grow == null || delta > _delta(grow)) grow = item;
    if (drag == null || delta < _delta(drag)) drag = item;
  }
  if (grow != null && (grow.yoy ?? 0) > 0) {
    lines.add(
      "增量主要来自${grow.name}，同比 ${formatPct(grow.yoy, signed: true)}，"
      "约增加 ${formatYi(_absDelta(grow))}。",
    );
  }
  if (drag != null && drag.name != grow?.name && (drag.yoy ?? 0) < -3) {
    lines.add("${drag.name}同比 ${formatPct(drag.yoy, signed: true)}，是这一期的主要拖累。");
  }

  final withMargin = latest.where((item) => item.grossMargin != null).toList();
  if (withMargin.length >= 2) {
    withMargin.sort((a, b) => b.grossMargin!.compareTo(a.grossMargin!));
    final high = withMargin.first;
    final low = withMargin.last;
    if ((high.grossMargin! - low.grossMargin!).abs() >= 5) {
      lines.add(
        "毛利率最高的是${high.name}（${formatPct(high.grossMargin)}），"
        "最低的是${low.name}（${formatPct(low.grossMargin)}）。",
      );
    }
  }
  return lines;
}

double _delta(BizSegment item) {
  if (item.income == null || item.yoy == null || item.yoy! <= -100) return 0;
  return item.income! * item.yoy! / (100 + item.yoy!);
}

double _absDelta(BizSegment item) => _delta(item).abs();
