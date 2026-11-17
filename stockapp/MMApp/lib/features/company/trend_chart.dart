import "package:fl_chart/fl_chart.dart";
import "package:flutter/material.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";

class PerformanceCharts extends StatelessWidget {
  const PerformanceCharts({
    super.key,
    required this.periods,
    required this.quarters,
  });

  final List<FinancePeriod> periods;
  final List<SingleQuarter> quarters;

  @override
  Widget build(BuildContext context) {
    final series = periods.take(12).toList().reversed.toList();
    final recentQuarters = quarters.length <= 12
        ? quarters
        : quarters.sublist(quarters.length - 12);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionTitle("同比走势"),
        SoftCard(
          child: series.length < 2
              ? const Text("报告期还不够，暂时画不出同比曲线。")
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const _Legend(),
                    const SizedBox(height: 8),
                    SizedBox(height: 220, child: _YoyChart(periods: series)),
                  ],
                ),
        ),
        const SectionTitle("单季归母净利"),
        SoftCard(
          child:
              recentQuarters.where((item) => item.netProfit != null).length < 2
              ? const Text("单季净利需要相邻两期累计报表才能还原。")
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      "红柱为同比上升，绿柱为同比下降。单位：亿元。",
                      style: TextStyle(color: AppColors.inkSoft, fontSize: 12),
                    ),
                    const SizedBox(height: 8),
                    SizedBox(
                      height: 200,
                      child: _QuarterBars(quarters: recentQuarters),
                    ),
                  ],
                ),
        ),
      ],
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend();

  @override
  Widget build(BuildContext context) {
    return const Row(
      children: [
        _Dot(color: AppColors.teal, label: "营收同比"),
        SizedBox(width: 16),
        _Dot(color: AppColors.up, label: "净利同比"),
      ],
    );
  }
}

class _Dot extends StatelessWidget {
  const _Dot({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Container(
          width: 10,
          height: 10,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 6),
        Text(
          label,
          style: const TextStyle(fontSize: 12, color: AppColors.inkSoft),
        ),
      ],
    );
  }
}

class _YoyChart extends StatelessWidget {
  const _YoyChart({required this.periods});

  final List<FinancePeriod> periods;

  @override
  Widget build(BuildContext context) {
    final revenue = <FlSpot>[];
    final profit = <FlSpot>[];
    for (var i = 0; i < periods.length; i++) {
      final x = i.toDouble();
      final item = periods[i];
      if (item.revenueYoy != null) revenue.add(FlSpot(x, item.revenueYoy!));
      if (item.profitYoy != null) profit.add(FlSpot(x, item.profitYoy!));
    }
    final values = [...revenue, ...profit].map((spot) => spot.y).toList();
    if (values.isEmpty) {
      return const Center(child: Text("这几期没有同比数据"));
    }
    var minY = values.fold<double>(0, (a, b) => a < b ? a : b);
    var maxY = values.fold<double>(0, (a, b) => a > b ? a : b);
    final pad = ((maxY - minY).abs() * 0.18).clamp(4, 30);
    minY -= pad;
    maxY += pad;
    return LineChart(
      LineChartData(
        minY: minY,
        maxY: maxY,
        gridData: FlGridData(
          show: true,
          drawVerticalLine: false,
          getDrawingHorizontalLine: (_) =>
              const FlLine(color: AppColors.line, strokeWidth: 1),
        ),
        borderData: FlBorderData(show: false),
        extraLinesData: ExtraLinesData(
          horizontalLines: [
            HorizontalLine(
              y: 0,
              color: AppColors.inkSoft.withValues(alpha: 0.45),
              strokeWidth: 1,
            ),
          ],
        ),
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          rightTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 36,
              getTitlesWidget: (value, meta) => Text(
                value.toStringAsFixed(0),
                style: const TextStyle(fontSize: 10, color: AppColors.inkSoft),
              ),
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 28,
              interval: 1,
              getTitlesWidget: (value, meta) {
                final index = value.toInt();
                if (index < 0 ||
                    index >= periods.length ||
                    value != index.toDouble()) {
                  return const SizedBox.shrink();
                }
                if (periods.length > 8 && index.isOdd) {
                  return const SizedBox.shrink();
                }
                return Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(
                    reportLabel(
                      periods[index].reportDate,
                      periods[index].reportType,
                    ),
                    style: const TextStyle(
                      fontSize: 10,
                      color: AppColors.inkSoft,
                    ),
                  ),
                );
              },
            ),
          ),
        ),
        lineBarsData: [
          _line(revenue, AppColors.teal),
          _line(profit, AppColors.up),
        ],
        lineTouchData: LineTouchData(
          touchTooltipData: LineTouchTooltipData(
            getTooltipItems: (spots) => [
              for (final spot in spots)
                LineTooltipItem(
                  "${spot.barIndex == 0 ? "营收" : "净利"} ${formatPct(spot.y, signed: true)}",
                  const TextStyle(color: Colors.white, fontSize: 12),
                ),
            ],
          ),
        ),
      ),
    );
  }

  LineChartBarData _line(List<FlSpot> spots, Color color) {
    return LineChartBarData(
      spots: spots,
      isCurved: false,
      color: color,
      barWidth: 2.4,
      dotData: const FlDotData(show: true),
      belowBarData: BarAreaData(show: false),
    );
  }
}

class _QuarterBars extends StatelessWidget {
  const _QuarterBars({required this.quarters});

  final List<SingleQuarter> quarters;

  @override
  Widget build(BuildContext context) {
    final values = [for (final item in quarters) (item.netProfit ?? 0) / 1e8];
    var minY = values.fold<double>(0, (a, b) => a < b ? a : b);
    var maxY = values.fold<double>(0, (a, b) => a > b ? a : b);
    if (minY == maxY) {
      minY -= 1;
      maxY += 1;
    }
    final pad = (maxY - minY) * 0.15;
    return BarChart(
      BarChartData(
        minY: minY - pad,
        maxY: maxY + pad,
        gridData: FlGridData(
          show: true,
          drawVerticalLine: false,
          getDrawingHorizontalLine: (_) =>
              const FlLine(color: AppColors.line, strokeWidth: 1),
        ),
        borderData: FlBorderData(show: false),
        barGroups: [
          for (var i = 0; i < quarters.length; i++)
            BarChartGroupData(
              x: i,
              barRods: [
                BarChartRodData(
                  toY: values[i],
                  width: 12,
                  color: yoyColor(quarters[i].profitYoy),
                  borderRadius: BorderRadius.circular(3),
                ),
              ],
            ),
        ],
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          rightTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 36,
              getTitlesWidget: (value, meta) => Text(
                value.toStringAsFixed(0),
                style: const TextStyle(fontSize: 10, color: AppColors.inkSoft),
              ),
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 28,
              getTitlesWidget: (value, meta) {
                final index = value.toInt();
                if (index < 0 || index >= quarters.length) {
                  return const SizedBox.shrink();
                }
                if (quarters.length > 8 && index.isOdd) {
                  return const SizedBox.shrink();
                }
                return Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(
                    quarters[index].label,
                    style: const TextStyle(
                      fontSize: 10,
                      color: AppColors.inkSoft,
                    ),
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}
