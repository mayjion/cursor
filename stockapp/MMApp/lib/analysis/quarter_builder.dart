import "../format.dart";
import "../models/models.dart";

/// 定期报告是年初至报告期的累计数。这里还原单季营收和归母净利。
List<SingleQuarter> buildSingleQuarters(List<FinancePeriod> periods) {
  final byYear = <int, Map<int, FinancePeriod>>{};
  for (final period in periods) {
    final quarter = quarterOf(period.reportType);
    if (quarter == null) continue;
    byYear.putIfAbsent(period.reportDate.year, () => {})[quarter] = period;
  }

  final points = <SingleQuarter>[];
  final years = byYear.keys.toList()..sort();
  for (final year in years) {
    final row = byYear[year]!;
    for (var quarter = 1; quarter <= 4; quarter++) {
      final current = row[quarter];
      if (current == null) continue;
      double? revenue;
      double? profit;
      if (quarter == 1) {
        revenue = current.revenue;
        profit = current.netProfit;
      } else {
        final prev = row[quarter - 1];
        if (prev != null && current.revenue != null && prev.revenue != null) {
          revenue = current.revenue! - prev.revenue!;
        }
        if (prev != null &&
            current.netProfit != null &&
            prev.netProfit != null) {
          profit = current.netProfit! - prev.netProfit!;
        }
      }
      points.add(
        SingleQuarter(
          year: year,
          quarter: quarter,
          reportDate: current.reportDate,
          revenue: revenue,
          netProfit: profit,
        ),
      );
    }
  }

  final indexed = <String, SingleQuarter>{
    for (final point in points) "${point.year}-${point.quarter}": point,
  };
  return [
    for (final point in points)
      SingleQuarter(
        year: point.year,
        quarter: point.quarter,
        reportDate: point.reportDate,
        revenue: point.revenue,
        netProfit: point.netProfit,
        revenueYoy: _yoy(
          point.revenue,
          indexed["${point.year - 1}-${point.quarter}"]?.revenue,
        ),
        profitYoy: _yoy(
          point.netProfit,
          indexed["${point.year - 1}-${point.quarter}"]?.netProfit,
        ),
      ),
  ];
}

double? _yoy(double? current, double? base) {
  if (current == null || base == null || base == 0) return null;
  return (current / base - 1) * 100;
}
