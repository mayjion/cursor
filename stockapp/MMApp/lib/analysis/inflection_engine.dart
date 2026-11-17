import "dart:math" as math;

import "../format.dart";
import "../models/models.dart";
import "segment_analyzer.dart";

List<Inflection> detectInflections({
  required String code,
  required String name,
  required List<FinancePeriod> periods,
  required List<SingleQuarter> quarters,
  required List<BizSegment> segments,
  required List<ProfitForecast> forecasts,
}) {
  final found = <Inflection>[];
  final seen = <String>{};

  void add(Inflection item) {
    if (seen.add(item.id)) found.add(item);
  }

  final grouped = <String, List<FinancePeriod>>{};
  for (final period in periods) {
    if (period.reportType.isEmpty) continue;
    grouped.putIfAbsent(period.reportType, () => []).add(period);
  }
  for (final series in grouped.values) {
    series.sort((a, b) => a.reportDate.compareTo(b.reportDate));
    _scanLevels(
      series: series,
      code: code,
      name: name,
      kind: InflectionKind.profit,
      metric: "归母净利",
      yoyOf: (item) => item.profitYoy,
      levelOf: (item) => item.netProfit,
      accel: 15,
      add: add,
    );
    _scanLevels(
      series: series,
      code: code,
      name: name,
      kind: InflectionKind.revenue,
      metric: "营收",
      yoyOf: (item) => item.revenueYoy,
      levelOf: (item) => item.revenue,
      accel: 12,
      add: add,
    );
    _scanLevels(
      series: series,
      code: code,
      name: name,
      kind: InflectionKind.deduct,
      metric: "扣非净利",
      yoyOf: (item) => item.deductYoy,
      levelOf: (item) => item.deductProfit,
      accel: 15,
      add: add,
    );
    _scanMargins(series: series, code: code, name: name, add: add);
    _scanCashflow(series: series, code: code, name: name, add: add);
  }

  _scanQuarters(
    quarters: quarters,
    code: code,
    name: name,
    profit: true,
    add: add,
  );
  _scanQuarters(
    quarters: quarters,
    code: code,
    name: name,
    profit: false,
    add: add,
  );
  _scanSegments(segments: segments, code: code, name: name, add: add);
  _scanForecasts(forecasts: forecasts, code: code, name: name, add: add);

  DateTime? newest;
  for (final period in periods) {
    if (newest == null || period.reportDate.isAfter(newest)) {
      newest = period.reportDate;
    }
  }
  DateTime? newestForecast;
  for (final item in forecasts) {
    if (newestForecast == null || item.noticeDate.isAfter(newestForecast)) {
      newestForecast = item.noticeDate;
    }
  }

  final marked = [
    for (final item in found)
      item.copyWith(
        isLatest: item.kind == InflectionKind.forecast
            ? newestForecast != null &&
                  item.noticeDate != null &&
                  sameDay(item.noticeDate!, newestForecast)
            : newest != null && sameDay(item.reportDate, newest),
      ),
  ];
  marked.sort((a, b) {
    final byDate = b.reportDate.compareTo(a.reportDate);
    if (byDate != 0) return byDate;
    if (a.high != b.high) return a.high ? -1 : 1;
    return a.kind.index.compareTo(b.kind.index);
  });
  return marked;
}

void _scanLevels({
  required List<FinancePeriod> series,
  required String code,
  required String name,
  required InflectionKind kind,
  required String metric,
  required double? Function(FinancePeriod) yoyOf,
  required double? Function(FinancePeriod) levelOf,
  required double accel,
  required void Function(Inflection) add,
}) {
  for (var i = 1; i < series.length; i++) {
    final prev = series[i - 1];
    final cur = series[i];
    if (cur.reportDate.year - prev.reportDate.year != 1) continue;
    final py = yoyOf(prev);
    final cy = yoyOf(cur);
    final prevLevel = levelOf(prev);
    final curLevel = levelOf(cur);
    final period = cur.reportName.isEmpty
        ? periodTitle(cur.reportDate)
        : cur.reportName;

    if (prevLevel != null &&
        curLevel != null &&
        prevLevel < 0 &&
        curLevel > 0) {
      add(
        _metric(
          code: code,
          name: name,
          kind: kind,
          direction: InflectionDirection.up,
          title: "$metric扭亏",
          detail:
              "$period$metric ${formatYi(curLevel)}，上年同期为 ${formatYi(prevLevel)}。",
          reportDate: cur.reportDate,
          high: true,
          subject: cur.reportType,
        ),
      );
      continue;
    }
    if (prevLevel != null &&
        curLevel != null &&
        prevLevel > 0 &&
        curLevel < 0) {
      add(
        _metric(
          code: code,
          name: name,
          kind: kind,
          direction: InflectionDirection.down,
          title: "$metric转亏",
          detail:
              "$period$metric ${formatYi(curLevel)}，上年同期为 ${formatYi(prevLevel)}。",
          reportDate: cur.reportDate,
          high: true,
          subject: cur.reportType,
        ),
      );
      continue;
    }
    if (py == null || cy == null) continue;

    InflectionDirection? direction;
    String? title;
    var high = false;
    if (py <= -3 && cy >= 3) {
      direction = InflectionDirection.up;
      title = "$metric同比由降转增";
      high = true;
    } else if (py >= 3 && cy <= -3) {
      direction = InflectionDirection.down;
      title = "$metric同比由增转降";
      high = true;
    } else if (py < 0 && cy < 0 && cy - py >= accel) {
      direction = InflectionDirection.up;
      title = "$metric降幅收窄";
    } else if (py < 0 && cy < 0 && py - cy >= accel) {
      direction = InflectionDirection.down;
      title = "$metric降幅扩大";
      high = true;
    } else if (py > 0 && cy > 0 && cy - py >= accel) {
      direction = InflectionDirection.up;
      title = "$metric增速加快";
    } else if (py > 0 && cy > 0 && py - cy >= accel) {
      direction = InflectionDirection.down;
      title = "$metric增速放缓";
    }
    if (direction == null || title == null) continue;
    add(
      _metric(
        code: code,
        name: name,
        kind: kind,
        direction: direction,
        title: title,
        detail:
            "$period$metric同比 ${formatPct(cy, signed: true)}，"
            "上年同期为 ${formatPct(py, signed: true)}。",
        reportDate: cur.reportDate,
        high: high,
        subject: cur.reportType,
      ),
    );
  }
}

void _scanMargins({
  required List<FinancePeriod> series,
  required String code,
  required String name,
  required void Function(Inflection) add,
}) {
  for (var i = 1; i < series.length; i++) {
    final prev = series[i - 1];
    final cur = series[i];
    if (cur.reportDate.year - prev.reportDate.year != 1) continue;
    if (cur.grossMargin == null || prev.grossMargin == null) continue;
    final delta = cur.grossMargin! - prev.grossMargin!;
    double? olderDelta;
    if (i >= 2 && series[i - 2].grossMargin != null) {
      olderDelta = prev.grossMargin! - series[i - 2].grossMargin!;
    }
    final turnedUp =
        delta >= 2.5 && (olderDelta == null ? delta >= 4 : olderDelta <= 0.5);
    final turnedDown =
        delta <= -2.5 &&
        (olderDelta == null ? delta <= -4 : olderDelta >= -0.5);
    if (!turnedUp && !turnedDown) continue;
    final period = cur.reportName.isEmpty
        ? periodTitle(cur.reportDate)
        : cur.reportName;
    add(
      _metric(
        code: code,
        name: name,
        kind: InflectionKind.margin,
        direction: turnedUp ? InflectionDirection.up : InflectionDirection.down,
        title: turnedUp ? "毛利率止跌回升" : "毛利率转弱",
        detail:
            "$period毛利率 ${formatPct(cur.grossMargin)}，"
            "比上年同期${delta >= 0 ? "提高" : "下降"} ${delta.abs().toStringAsFixed(1)} 个百分点。",
        reportDate: cur.reportDate,
        high: delta.abs() >= 4,
        subject: cur.reportType,
      ),
    );
  }
}

void _scanCashflow({
  required List<FinancePeriod> series,
  required String code,
  required String name,
  required void Function(Inflection) add,
}) {
  for (var i = 1; i < series.length; i++) {
    final prev = series[i - 1];
    final cur = series[i];
    if (cur.reportDate.year - prev.reportDate.year != 1) continue;
    if (cur.ocf == null || prev.ocf == null) continue;
    final period = cur.reportName.isEmpty
        ? periodTitle(cur.reportDate)
        : cur.reportName;
    if (prev.ocf! < 0 && cur.ocf! > 0) {
      add(
        _metric(
          code: code,
          name: name,
          kind: InflectionKind.cashflow,
          direction: InflectionDirection.up,
          title: "经营现金流转正",
          detail:
              "$period经营现金流 ${formatYi(cur.ocf)}，上年同期为 ${formatYi(prev.ocf)}。",
          reportDate: cur.reportDate,
          high: true,
          subject: cur.reportType,
        ),
      );
      continue;
    }
    if (prev.ocf! > 0 && cur.ocf! < 0) {
      add(
        _metric(
          code: code,
          name: name,
          kind: InflectionKind.cashflow,
          direction: InflectionDirection.down,
          title: "经营现金流转负",
          detail:
              "$period经营现金流 ${formatYi(cur.ocf)}，上年同期为 ${formatYi(prev.ocf)}。",
          reportDate: cur.reportDate,
          high: true,
          subject: cur.reportType,
        ),
      );
      continue;
    }
    final prevQuality = _quality(prev);
    final curQuality = _quality(cur);
    if (prevQuality != null &&
        curQuality != null &&
        prevQuality < 0.5 &&
        curQuality >= 1) {
      add(
        _metric(
          code: code,
          name: name,
          kind: InflectionKind.cashflow,
          direction: InflectionDirection.up,
          title: "利润含金量改善",
          detail:
              "$period经营现金流 / 归母净利升至 ${curQuality.toStringAsFixed(2)}，"
              "上年同期为 ${prevQuality.toStringAsFixed(2)}。",
          reportDate: cur.reportDate,
          subject: cur.reportType,
        ),
      );
    } else if (prevQuality != null &&
        curQuality != null &&
        prevQuality >= 1 &&
        curQuality < 0.4) {
      add(
        _metric(
          code: code,
          name: name,
          kind: InflectionKind.cashflow,
          direction: InflectionDirection.down,
          title: "利润含金量下降",
          detail:
              "$period经营现金流 / 归母净利降至 ${curQuality.toStringAsFixed(2)}，"
              "上年同期为 ${prevQuality.toStringAsFixed(2)}。",
          reportDate: cur.reportDate,
          high: true,
          subject: cur.reportType,
        ),
      );
    }
  }
}

void _scanQuarters({
  required List<SingleQuarter> quarters,
  required String code,
  required String name,
  required bool profit,
  required void Function(Inflection) add,
}) {
  final buckets = <int, List<SingleQuarter>>{};
  for (final item in quarters) {
    if (item.quarter == 1) continue;
    buckets.putIfAbsent(item.quarter, () => []).add(item);
  }
  for (final series in buckets.values) {
    series.sort((a, b) => a.year.compareTo(b.year));
    for (var i = 1; i < series.length; i++) {
      final prev = series[i - 1];
      final cur = series[i];
      if (cur.year - prev.year != 1) continue;
      final py = profit ? prev.profitYoy : prev.revenueYoy;
      final cy = profit ? cur.profitYoy : cur.revenueYoy;
      final prevLevel = profit ? prev.netProfit : prev.revenue;
      final curLevel = profit ? cur.netProfit : cur.revenue;
      final metric = profit ? "单季归母净利" : "单季营收";
      final kind = profit
          ? InflectionKind.quarterProfit
          : InflectionKind.quarterRevenue;
      final label = "${cur.year}${quarterName(cur.quarter)}";
      if (prevLevel != null &&
          curLevel != null &&
          prevLevel < 0 &&
          curLevel > 0) {
        add(
          _metric(
            code: code,
            name: name,
            kind: kind,
            direction: InflectionDirection.up,
            title: "$metric扭亏",
            detail:
                "$label$metric ${formatYi(curLevel)}，上年同期为 ${formatYi(prevLevel)}。",
            reportDate: cur.reportDate,
            high: true,
            subject: "Q${cur.quarter}",
          ),
        );
        continue;
      }
      if (py == null || cy == null) continue;
      if (py <= -3 && cy >= 5) {
        add(
          _metric(
            code: code,
            name: name,
            kind: kind,
            direction: InflectionDirection.up,
            title: "$metric同比转正",
            detail:
                "$label同比 ${formatPct(cy, signed: true)}，"
                "上年同期为 ${formatPct(py, signed: true)}。",
            reportDate: cur.reportDate,
            high: true,
            subject: "Q${cur.quarter}",
          ),
        );
      } else if (py >= 3 && cy <= -5) {
        add(
          _metric(
            code: code,
            name: name,
            kind: kind,
            direction: InflectionDirection.down,
            title: "$metric同比转负",
            detail:
                "$label同比 ${formatPct(cy, signed: true)}，"
                "上年同期为 ${formatPct(py, signed: true)}。",
            reportDate: cur.reportDate,
            high: true,
            subject: "Q${cur.quarter}",
          ),
        );
      }
    }
  }
}

void _scanSegments({
  required List<BizSegment> segments,
  required String code,
  required String name,
  required void Function(Inflection) add,
}) {
  if (segments.isEmpty) return;
  final newest = segments
      .map((item) => item.reportDate)
      .reduce((a, b) => a.isAfter(b) ? a : b);
  final consider = <String>{
    dayKey(newest),
    for (final item in segments)
      if (item.reportDate.month == 12 && item.reportDate.day == 31)
        dayKey(item.reportDate),
  };
  final hits = <_SegHit>[];
  for (final item in segments) {
    if (!consider.contains(dayKey(item.reportDate))) continue;
    if (isNoiseSegment(item.name)) continue;
    if ((item.ratio ?? 0) < 5 && (item.income ?? 0) <= 0) continue;
    final prevYoy = _previousSegmentYoy(segments, item);
    InflectionDirection? direction;
    String? title;
    var high = false;
    var importance = (item.income ?? 0).abs();
    if (prevYoy != null &&
        item.yoy != null &&
        prevYoy <= -5 &&
        item.yoy! >= 8) {
      direction = InflectionDirection.up;
      title = "「${item.name}」收入同比转正";
      high = true;
      importance *= 3;
    } else if (prevYoy != null &&
        item.yoy != null &&
        prevYoy >= 5 &&
        item.yoy! <= -8) {
      direction = InflectionDirection.down;
      title = "「${item.name}」收入同比转负";
      high = true;
      importance *= 3;
    } else if ((item.ratioDelta ?? 0) >= 5) {
      direction = InflectionDirection.up;
      title = "「${item.name}」收入占比提升";
      importance *= 1.4;
    } else if ((item.ratioDelta ?? 0) <= -5) {
      direction = InflectionDirection.down;
      title = "「${item.name}」收入占比下降";
      importance *= 1.4;
    }
    if (direction == null || title == null) continue;
    final detail = StringBuffer("${periodTitle(item.reportDate)}$title。");
    if (item.ratio != null) {
      detail.write(" 占营收 ${formatPct(item.ratio)}。");
    }
    if (item.yoy != null) {
      detail.write(" 收入同比 ${formatPct(item.yoy, signed: true)}。");
    }
    if (item.grossMargin != null) {
      detail.write(" 毛利率 ${formatPct(item.grossMargin)}。");
    }
    hits.add(
      _SegHit(
        dateKey: dayKey(item.reportDate),
        importance: importance,
        item: _metric(
          code: code,
          name: name,
          kind: InflectionKind.segment,
          direction: direction,
          title: title,
          detail: detail.toString(),
          reportDate: item.reportDate,
          high: high,
          subject: item.name,
        ),
      ),
    );
  }
  final grouped = <String, List<_SegHit>>{};
  for (final hit in hits) {
    grouped.putIfAbsent(hit.dateKey, () => []).add(hit);
  }
  for (final group in grouped.values) {
    group.sort((a, b) => b.importance.compareTo(a.importance));
    for (final hit in group.take(2)) {
      add(hit.item);
    }
  }
}

double? _previousSegmentYoy(List<BizSegment> segments, BizSegment current) {
  final prevDate = DateTime(
    current.reportDate.year - 1,
    current.reportDate.month,
    current.reportDate.day,
  );
  for (final item in segments) {
    if (item.type == current.type &&
        item.name == current.name &&
        sameDay(item.reportDate, prevDate)) {
      return item.yoy;
    }
  }
  return null;
}

void _scanForecasts({
  required List<ProfitForecast> forecasts,
  required String code,
  required String name,
  required void Function(Inflection) add,
}) {
  final ordered = [...forecasts]
    ..sort((a, b) => a.noticeDate.compareTo(b.noticeDate));
  for (var i = 1; i < ordered.length; i++) {
    final prev = ordered[i - 1];
    final cur = ordered[i];
    final delta =
        _forecastScore(cur.predictType) - _forecastScore(prev.predictType);
    if (delta.abs() < 2 || cur.predictType == prev.predictType) continue;
    final up = delta > 0;
    final amp = _ampText(cur.ampLower, cur.ampUpper);
    final reason = clipText(cur.reason ?? cur.summary ?? "", 80);
    add(
      _metric(
        code: code,
        name: name,
        kind: InflectionKind.forecast,
        direction: up ? InflectionDirection.up : InflectionDirection.down,
        title: up ? "业绩预告转向改善" : "业绩预告转向承压",
        detail:
            "${periodTitle(cur.reportDate)}预告由「${prev.predictType}」变为「${cur.predictType}」"
            "${amp.isEmpty ? "" : "，$amp"}。"
            "${reason.isEmpty ? "" : reason}",
        reportDate: cur.reportDate,
        noticeDate: cur.noticeDate,
        high: delta.abs() >= 3,
        subject: cur.predictType,
      ),
    );
  }
}

int _forecastScore(String type) {
  if (type.contains("扭亏")) return 3;
  if (type.contains("预增")) return 2;
  if (type.contains("略增") || type.contains("减亏")) return 1;
  if (type.contains("略减")) return -1;
  if (type.contains("预减")) return -2;
  if (type.contains("首亏") || type.contains("续亏") || type.contains("增亏")) {
    return -3;
  }
  return 0;
}

String _ampText(double? lower, double? upper) {
  if (lower == null && upper == null) return "";
  if (lower != null && upper != null) {
    return "同比区间 ${formatPct(lower, signed: true)} ~ ${formatPct(upper, signed: true)}";
  }
  return "同比 ${formatPct(lower ?? upper, signed: true)}";
}

double? _quality(FinancePeriod period) {
  if (period.ocf == null || period.netProfit == null || period.netProfit == 0) {
    return null;
  }
  return period.ocf! / period.netProfit!;
}

Inflection _metric({
  required String code,
  required String name,
  required InflectionKind kind,
  required InflectionDirection direction,
  required String title,
  required String detail,
  required DateTime reportDate,
  DateTime? noticeDate,
  required String subject,
  bool high = false,
}) {
  return Inflection(
    id: "$code|${kind.name}|${direction.name}|${dayKey(reportDate)}|$subject",
    code: code,
    name: name,
    kind: kind,
    direction: direction,
    title: title,
    detail: detail,
    reportDate: reportDate,
    noticeDate: noticeDate,
    high: high,
    subject: subject,
  );
}

class _SegHit {
  const _SegHit({
    required this.dateKey,
    required this.importance,
    required this.item,
  });

  final String dateKey;
  final double importance;
  final Inflection item;
}

double cagrPercent(double? end, double? start, int years) {
  if (end == null || start == null || start <= 0 || end <= 0 || years <= 0) {
    return double.nan;
  }
  return (math.pow(end / start, 1 / years) - 1) * 100;
}
