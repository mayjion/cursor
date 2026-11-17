import "package:flutter_test/flutter_test.dart";
import "package:mm_app/analysis/inflection_engine.dart";
import "package:mm_app/analysis/outlook_builder.dart";
import "package:mm_app/analysis/quarter_builder.dart";
import "package:mm_app/analysis/segment_analyzer.dart";
import "package:mm_app/format.dart";
import "package:mm_app/models/models.dart";

void main() {
  test("还原单季营收并计算同比", () {
    final periods = [
      _period(DateTime(2024, 3, 31), "一季报", revenue: 100, profit: 40),
      _period(DateTime(2024, 6, 30), "中报", revenue: 250, profit: 90),
      _period(DateTime(2024, 9, 30), "三季报", revenue: 400, profit: 130),
      _period(DateTime(2024, 12, 31), "年报", revenue: 500, profit: 160),
      _period(DateTime(2025, 3, 31), "一季报", revenue: 120, profit: 30),
      _period(DateTime(2025, 6, 30), "中报", revenue: 260, profit: 80),
      _period(DateTime(2025, 9, 30), "三季报", revenue: 380, profit: 100),
      _period(DateTime(2025, 12, 31), "年报", revenue: 520, profit: 150),
    ];
    final quarters = buildSingleQuarters(periods);
    final q2 = quarters.firstWhere(
      (item) => item.year == 2025 && item.quarter == 2,
    );
    expect(q2.revenue, closeTo(140, 0.001));
    expect(q2.revenueYoy, closeTo(140 / 150 * 100 - 100, 0.001));
    final q4 = quarters.firstWhere(
      (item) => item.year == 2025 && item.quarter == 4,
    );
    expect(q4.netProfit, closeTo(50, 0.001));
    expect(q4.profitYoy, closeTo(50 / 30 * 100 - 100, 0.001));
  });

  test("利润同比由降转增，营收增速放缓", () {
    final periods = [
      _period(
        DateTime(2024, 6, 30),
        "中报",
        profitYoy: -20,
        revenueYoy: 30,
        profit: 10,
        revenue: 100,
      ),
      _period(
        DateTime(2025, 6, 30),
        "中报",
        profitYoy: 12,
        revenueYoy: 8,
        profit: 12,
        revenue: 108,
      ),
    ];
    final found = detectInflections(
      code: "600000",
      name: "测试",
      periods: periods,
      quarters: const [],
      segments: const [],
      forecasts: const [],
    );
    expect(found.any((item) => item.title == "归母净利同比由降转增"), isTrue);
    expect(
      found.any(
        (item) =>
            item.title == "营收增速放缓" &&
            item.direction == InflectionDirection.down,
      ),
      isTrue,
    );
  });

  test("毛利率先降后升记为向上拐点", () {
    final periods = [
      _period(DateTime(2023, 12, 31), "年报", gross: 20),
      _period(DateTime(2024, 12, 31), "年报", gross: 19),
      _period(DateTime(2025, 12, 31), "年报", gross: 24),
    ];
    final found = detectInflections(
      code: "600000",
      name: "测试",
      periods: periods,
      quarters: const [],
      segments: const [],
      forecasts: const [],
    );
    expect(found.single.kind, InflectionKind.margin);
    expect(found.single.direction, InflectionDirection.up);
    expect(found.single.isLatest, isTrue);
  });

  test("业务收入同比转正", () {
    final segments = withSegmentChanges([
      _segment(DateTime(2023, 12, 31), "系列酒", 100, 20),
      _segment(DateTime(2024, 12, 31), "系列酒", 80, 18),
      _segment(DateTime(2025, 12, 31), "系列酒", 100, 24),
    ]);
    final found = detectInflections(
      code: "600000",
      name: "测试",
      periods: const [],
      quarters: const [],
      segments: segments,
      forecasts: const [],
    );
    expect(found.single.title, "「系列酒」收入同比转正");
  });

  test("业绩预告从预减到扭亏", () {
    final found = detectInflections(
      code: "600000",
      name: "测试",
      periods: const [],
      quarters: const [],
      segments: const [],
      forecasts: [
        ProfitForecast(
          noticeDate: DateTime(2025, 1, 10),
          reportDate: DateTime(2024, 12, 31),
          predictType: "预减",
        ),
        ProfitForecast(
          noticeDate: DateTime(2025, 7, 10),
          reportDate: DateTime(2025, 6, 30),
          predictType: "扭亏",
        ),
      ],
    );
    expect(found.single.direction, InflectionDirection.up);
    expect(found.single.isLatest, isTrue);
  });

  test("高增长且现金流匹配时判断为改善", () {
    final outlook = buildOutlook(
      name: "测试公司",
      periods: [
        _period(
          DateTime(2023, 12, 31),
          "年报",
          revenue: 80,
          profit: 10,
          gross: 30,
          revenueYoy: 8,
          profitYoy: 8,
          ocf: 8,
        ),
        _period(
          DateTime(2024, 12, 31),
          "年报",
          revenue: 100,
          profit: 16,
          gross: 32,
          revenueYoy: 10,
          profitYoy: 12,
          ocf: 14,
        ),
        _period(
          DateTime(2025, 12, 31),
          "年报",
          revenue: 130,
          profit: 24,
          gross: 36,
          revenueYoy: 18,
          profitYoy: 22,
          ocf: 26,
        ),
      ],
      quarters: const [],
      segments: [
        _segment(DateTime(2025, 12, 31), "新能源", 40, 30, yoy: 16, margin: 28),
      ],
      forecasts: const [],
    );
    expect(outlook.stance, "改善");
    expect(outlook.revenueCagr, isNotNull);
    expect(outlook.futurePoints.join(), contains("新能源"));
  });

  test("占比小于 1.5 时按小数换算成百分数", () {
    expect(ratioToPercent(0.856), closeTo(85.6, 0.001));
    expect(ratioToPercent(89.5), 89.5);
  });
}

FinancePeriod _period(
  DateTime date,
  String type, {
  double? revenue,
  double? profit,
  double? revenueYoy,
  double? profitYoy,
  double? gross,
  double? ocf,
}) {
  return FinancePeriod(
    reportDate: date,
    reportType: type,
    reportName: periodTitle(date),
    revenue: revenue,
    netProfit: profit,
    revenueYoy: revenueYoy,
    profitYoy: profitYoy,
    grossMargin: gross,
    ocf: ocf,
  );
}

BizSegment _segment(
  DateTime date,
  String name,
  double income,
  double ratio, {
  double? yoy,
  double? margin,
}) {
  return BizSegment(
    reportDate: date,
    type: "2",
    name: name,
    income: income,
    ratio: ratio,
    yoy: yoy,
    grossMargin: margin,
  );
}
