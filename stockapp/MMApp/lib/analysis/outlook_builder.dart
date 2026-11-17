import "../format.dart";
import "../models/models.dart";
import "inflection_engine.dart";
import "segment_analyzer.dart";

Outlook buildOutlook({
  required String name,
  required List<FinancePeriod> periods,
  required List<SingleQuarter> quarters,
  required List<BizSegment> segments,
  required List<ProfitForecast> forecasts,
}) {
  if (periods.isEmpty) {
    return Outlook(
      stance: "分化",
      headline: "$name暂时没有可用的定期报告数据。",
      nowPoints: const [],
      futurePoints: const ["补充披露后再看收入、利润和业务结构是否同向变化。"],
      risks: const [],
    );
  }

  final newestFirst = [...periods]
    ..sort((a, b) => b.reportDate.compareTo(a.reportDate));
  final latest = newestFirst.first;
  final annuals = newestFirst.where((item) => item.reportType == "年报").toList();
  final latestForecasts = [...forecasts]
    ..sort((a, b) => b.noticeDate.compareTo(a.noticeDate));
  final score = _score(latest, annuals, segments, latestForecasts);

  final stance = score >= 3 ? "改善" : (score <= -2 ? "承压" : "分化");
  final headline = _headline(name, latest, stance);
  return Outlook(
    stance: stance,
    headline: headline,
    nowPoints: _now(latest, quarters),
    futurePoints: _future(annuals, segments, latestForecasts),
    risks: _risks(latest, annuals, segments, latestForecasts),
    revenueCagr: _cagrOf(annuals, (item) => item.revenue),
    profitCagr: _cagrOf(annuals, (item) => item.netProfit),
  );
}

int _score(
  FinancePeriod latest,
  List<FinancePeriod> annuals,
  List<BizSegment> segments,
  List<ProfitForecast> forecasts,
) {
  var score = 0;
  final profit = latest.profitYoy;
  final revenue = latest.revenueYoy;
  if (profit != null) {
    if (profit >= 15) {
      score += 2;
    } else if (profit >= 3) {
      score += 1;
    } else if (profit <= -10) {
      score -= 2;
    } else if (profit < 0) {
      score -= 1;
    }
  }
  if (revenue != null) {
    if (revenue >= 10) {
      score += 1;
    } else if (revenue < 0) {
      score -= 1;
    }
  }
  if (annuals.length >= 3 &&
      annuals[0].grossMargin != null &&
      annuals[2].grossMargin != null) {
    final delta = annuals[0].grossMargin! - annuals[2].grossMargin!;
    if (delta >= 2) score += 1;
    if (delta <= -2) score -= 1;
  }
  final products = _latestOfType(segments, "2");
  if (products.any((item) => (item.yoy ?? 0) >= 10 && (item.ratio ?? 0) >= 8)) {
    score += 1;
  }
  if (products.isNotEmpty && (products.first.yoy ?? 0) <= -5) score -= 1;
  if (forecasts.isNotEmpty) {
    final type = forecasts.first.predictType;
    if (type.contains("扭亏") || type.contains("预增") || type.contains("略增")) {
      score += 1;
    }
    if (type.contains("预减") || type.contains("首亏") || type.contains("续亏")) {
      score -= 1;
    }
  }
  if (latest.ocf != null && latest.netProfit != null && latest.netProfit! > 0) {
    final quality = latest.ocf! / latest.netProfit!;
    if (latest.ocf! > 0 && quality >= 0.8) score += 1;
    if (latest.ocf! < 0) score -= 1;
  }
  return score;
}

String _headline(String name, FinancePeriod latest, String stance) {
  final period = latest.reportName.isEmpty
      ? periodTitle(latest.reportDate)
      : latest.reportName;
  final profit = formatPct(latest.profitYoy, signed: true);
  final revenue = formatPct(latest.revenueYoy, signed: true);
  switch (stance) {
    case "改善":
      return "$name $period利润同比 $profit，收入与结构仍偏向增长。";
    case "承压":
      return "$name $period利润同比 $profit，增长动能偏弱。";
    default:
      return "$name $period营收同比 $revenue、利润同比 $profit，各业务冷热不均。";
  }
}

List<String> _now(FinancePeriod latest, List<SingleQuarter> quarters) {
  final lines = <String>[
    "营收 ${formatYi(latest.revenue)}，同比 ${formatPct(latest.revenueYoy, signed: true)}。",
    "归母净利 ${formatYi(latest.netProfit)}，同比 ${formatPct(latest.profitYoy, signed: true)}；"
        "扣非 ${formatYi(latest.deductProfit)}，同比 ${formatPct(latest.deductYoy, signed: true)}。",
    "毛利率 ${formatPct(latest.grossMargin)}，净利率 ${formatPct(latest.netMargin)}，"
        "净资产收益率 ${formatPct(latest.roe)}。",
    "经营现金流 ${formatYi(latest.ocf)}。",
  ];
  if (quarters.isNotEmpty) {
    final quarter = quarters.last;
    lines.add(
      "还原后的${quarter.label}营收 ${formatYi(quarter.revenue)}、"
      "净利 ${formatYi(quarter.netProfit)}，"
      "净利同比 ${formatPct(quarter.profitYoy, signed: true)}。",
    );
  }
  return lines;
}

List<String> _future(
  List<FinancePeriod> annuals,
  List<BizSegment> segments,
  List<ProfitForecast> forecasts,
) {
  final lines = <String>[];
  final revenueCagr = _cagrOf(annuals, (item) => item.revenue);
  final profitCagr = _cagrOf(annuals, (item) => item.netProfit);
  if (revenueCagr != null || profitCagr != null) {
    final years = mathYears(annuals);
    lines.add(
      "近 $years 个完整会计年度，营收复合增速 ${formatPct(revenueCagr, signed: true)}，"
      "归母净利复合增速 ${formatPct(profitCagr, signed: true)}。",
    );
  }
  lines.addAll(describeSegments(segments, "2").take(2));
  lines.addAll(describeSegments(segments, "3").take(1));
  if (forecasts.isNotEmpty) {
    final forecast = forecasts.first;
    final amp = _range(forecast.ampLower, forecast.ampUpper);
    lines.add(
      "${formatDay(forecast.noticeDate)}业绩预告为「${forecast.predictType}」"
      "${amp.isEmpty ? "" : "，$amp"}，对应 ${periodTitle(forecast.reportDate)}。",
    );
  } else {
    lines.add("最近没有新的业绩预告，后续节奏主要看下一期定期报告。");
  }
  final growing = _latestOfType(segments, "2")
      .where((item) => (item.yoy ?? 0) >= 8 && (item.grossMargin ?? 0) >= 20)
      .toList();
  if (growing.isNotEmpty) {
    lines.add(
      "后续可以沿着${growing.first.name}看：它目前毛利率 "
      "${formatPct(growing.first.grossMargin)}，同比 "
      "${formatPct(growing.first.yoy, signed: true)}。",
    );
  }
  return lines;
}

List<String> _risks(
  FinancePeriod latest,
  List<FinancePeriod> annuals,
  List<BizSegment> segments,
  List<ProfitForecast> forecasts,
) {
  final lines = <String>[];
  final products = _latestOfType(segments, "2");
  if (products.isNotEmpty && (products.first.ratio ?? 0) >= 75) {
    lines.add(
      "收入集中在${products.first.name}（${formatPct(products.first.ratio)}），"
      "这一分支的波动会直接左右公司业绩。",
    );
  }
  final shrinking = products.where(
    (item) => (item.yoy ?? 0) <= -8 && (item.ratio ?? 0) >= 8,
  );
  for (final item in shrinking.take(2)) {
    lines.add(
      "${item.name}收入同比 ${formatPct(item.yoy, signed: true)}，占比 ${formatPct(item.ratio)}。",
    );
  }
  if (annuals.length >= 2 &&
      annuals[0].grossMargin != null &&
      annuals[1].grossMargin != null &&
      annuals[0].grossMargin! + 1.5 < annuals[1].grossMargin!) {
    lines.add(
      "最新年报毛利率 ${formatPct(annuals[0].grossMargin)}，"
      "低于前一年的 ${formatPct(annuals[1].grossMargin)}。",
    );
  }
  if (latest.ocf != null &&
      latest.netProfit != null &&
      latest.netProfit! > 0 &&
      latest.ocf! < 0) {
    lines.add("账面利润为正，但经营现金流为负，回款或备货需要单独看。");
  }
  if (forecasts.isNotEmpty) {
    final type = forecasts.first.predictType;
    if (type.contains("预减") || type.contains("首亏") || type.contains("增亏")) {
      lines.add("最新业绩预告类型为「$type」。");
    }
  }
  if (lines.isEmpty) {
    lines.add("结构上没有看到单一业务突然失速，仍需用下一期报告确认趋势是否延续。");
  }
  return lines;
}

double? _cagrOf(
  List<FinancePeriod> annuals,
  double? Function(FinancePeriod) pick,
) {
  if (annuals.length < 2) return null;
  final end = pick(annuals.first);
  final span = mathYears(annuals);
  final startIndex = annuals.length - 1 < span ? annuals.length - 1 : span;
  final start = pick(annuals[startIndex]);
  final value = cagrPercent(end, start, span);
  if (value.isNaN) return null;
  return value;
}

int mathYears(List<FinancePeriod> annuals) {
  if (annuals.length < 2) return 1;
  final years = annuals.first.reportDate.year - annuals.last.reportDate.year;
  if (years <= 0) return annuals.length - 1;
  return years > 3 ? 3 : years;
}

List<BizSegment> _latestOfType(List<BizSegment> segments, String type) {
  final rows = segments
      .where((item) => item.type == type && !isNoiseSegment(item.name))
      .toList();
  if (rows.isEmpty) return const [];
  final latest = rows
      .map((item) => item.reportDate)
      .reduce((a, b) => a.isAfter(b) ? a : b);
  final current =
      rows.where((item) => sameDay(item.reportDate, latest)).toList()
        ..sort((a, b) => (b.ratio ?? 0).compareTo(a.ratio ?? 0));
  return current;
}

String _range(double? lower, double? upper) {
  if (lower == null && upper == null) return "";
  if (lower != null && upper != null) {
    return "幅度 ${formatPct(lower, signed: true)} ~ ${formatPct(upper, signed: true)}";
  }
  return "幅度 ${formatPct(lower ?? upper, signed: true)}";
}
