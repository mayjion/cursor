import "package:flutter_test/flutter_test.dart";
import "package:future_app/analysis/elite_filter.dart";
import "package:future_app/analysis/framework.dart";
import "package:future_app/analysis/resonance.dart";
import "package:future_app/analysis/short_term.dart";
import "package:future_app/analysis/watch_plan.dart";
import "package:future_app/mail/imap_reader.dart";
import "package:future_app/mail/mail_parser.dart";
import "dart:io";

void main() {
  test("邮箱标题和正文能抽出股票代码", () {
    final picks = parseStockserverMail(
      subject: "可以买一半：片仔癀（600436）",
      body: "片仔癀（600436）三个条件都齐了。\n股票：片仔癀（600436）",
    );
    expect(picks, hasLength(1));
    expect(picks.single.code, "600436");
    expect(picks.single.badge, "可以买一半");
  });

  test("每日推荐主题能识别正文分区", () {
    final daily = parseStockserverMail(
      subject: "每日推荐",
      body:
          "可以买一半：5 只。顺鑫农业（000860），分位 13.9%；信邦制药（002390），分位 19.4%。即将金叉：国药一致（000028）",
    );
    expect(daily.map((item) => item.code).toSet(), containsAll(["000860", "002390", "000028"]));
    expect(daily.firstWhere((item) => item.code == "000860").badge, "可以买一半");
    expect(daily.firstWhere((item) => item.code == "000028").badge, "即将金叉");

    final digest = parseStockserverMail(
      subject: "每日推荐",
      body: "仙琚制药（002332）三个条件都齐了：月线金叉。\n贵州茅台（600519）三个条件都齐了。",
    );
    expect(digest.map((item) => item.code).toSet(), {"002332", "600519"});
    expect(digest.every((item) => item.badge == "可以买一半"), isTrue);
  });

  test("观察名单里的多只股票都要留下", () {
    final picks = parseStockserverMail(
      subject: "先观察：2 只股票价格偏低，但还没金叉",
      body: "其中几只：片仔癀（600436），分位 11.1%；贵州茅台（600519），分位 18%",
    );
    expect(picks.map((item) => item.code).toSet(), {"600436", "600519"});
  });

  test("暂停和测试邮件不产生分析对象", () {
    expect(
      parseStockserverMail(subject: "这轮暂停：行情没核对上", body: "原因：缺失"),
      isEmpty,
    );
    expect(
      parseStockserverMail(subject: "测试：邮箱已经打通", body: "片仔癀（600436）"),
      isEmpty,
    );
  });

  test("现金流连续为负是硬伤，排雷为不通过", () {
    final report = analyzeCompany(
      AnalysisInput(
        code: "000001",
        name: "示例",
        industry: "白酒",
        annuals: [
          _year(2024, ocf: -1, net: 10, roe: 12),
          _year(2023, ocf: -2, net: 11, roe: 13),
          _year(2022, ocf: 3, net: 9, roe: 14),
        ],
        pe: 10,
        yearEndPes: const [8, 9, 11, 12],
      ),
    );
    expect(report.hardFails, contains("经营活动现金流净额连续 2 年为负"));
    expect(report.qualitative, LayerStatus.fail);
    expect(report.landmine, LayerStatus.fail);
    expect(report.headline, contains("硬伤"));
    expect(report.fundamentalStory, isNotEmpty);
    expect(report.shortTerm.title, isNotEmpty);
  });

  test("质押超过 80% 直接不通过", () {
    final report = analyzeCompany(
      AnalysisInput(
        code: "600000",
        name: "示例",
        industry: "白酒",
        pledgeRatio: 85,
        annuals: [
          _year(2024, ocf: 12, net: 10, roe: 20, margin: 30),
          _year(2023, ocf: 11, net: 9, roe: 19, margin: 29),
        ],
      ),
    );
    expect(report.qualitative, LayerStatus.fail);
    expect(report.hardFails.single, contains("质押"));
  });

  test("短线均线多头偏强", () {
    final bars = <DayBar>[
      for (var i = 0; i < 60; i++)
        DayBar(
          date: DateTime(2026, 1, 1).add(Duration(days: i)),
          open: 8 + i * 0.05,
          high: 8.4 + i * 0.05,
          low: 7.8 + i * 0.05,
          // 后半段加速上扬，保证近 5 日涨幅和均线多头。
          close: i < 50 ? 8 + i * 0.04 : 10 + (i - 50) * 0.35,
          volume: i == 59 ? 5000 : 1000,
        ),
    ];
    final view = analyzeShortTerm(bars, mailBadge: "可以买一半");
    expect(view.status, LayerStatus.pass);
    expect(view.title, "短线偏强");
    expect(view.nextStep, contains("买一半"));
  });

  test("能解析 IMAP INTERNALDATE 并取较新的一封", () {
    final older = parseImapInternalDate("23-Nov-2026 08:27:46 +0800");
    final newer = parseImapInternalDate("23-Nov-2026 08:49:29 +0800");
    expect(older, isNotNull);
    expect(newer, isNotNull);
    expect(newer!.isAfter(older!), isTrue);
  });

  test("主题搜索用带引号 SUBJECT，避免 QQ 乱匹配", () {
    expect(subjectSearchCriteria("每日推荐"), 'SUBJECT "每日推荐"');
    expect(subjectSearchCriteria(r'a"b'), r'SUBJECT "a\"b"');
  });

  test("能解析 ETF、高增前夜和价值成长机器块", () {
    final body = File("/tmp/latest_mail_plain.txt").readAsStringSync();
    final digest = parseMailDigest(subject: "每日推荐", body: body);
    expect(digest.picks.length, greaterThan(80));
    expect(digest.picks.any((item) => item.badge == "主力大涨"), isTrue);
    expect(digest.picks.any((item) => item.code == "002815"), isTrue);
    expect(digest.etfRows, isNotEmpty);
    expect(digest.etfRows.any((row) => row.name == "半导体"), isTrue);
    expect(digest.earlyRows, isNotEmpty);
    expect(digest.earlyRows.any((row) => row.code == "688205"), isTrue);
    expect(digest.earlyRows.any((row) => row.stage == "前夜"), isTrue);
    expect(digest.valueRows.length, 20);
    expect(digest.valueRows.first.code, "600897");
    expect(digest.valueRows.first.name, "厦门空港");
    expect(digest.valueRows.first.klass, "偏低");
    expect(digest.valueRows.first.peg, closeTo(0.53, 0.01));
    expect(digest.valueRows.any((row) => row.code == "605499"), isTrue);
  });

  test("信号共振会优先留下两边对上的票", () {
    final mail = [
      const MailPick(
        code: "002815",
        name: "崇达技术",
        badge: "短线右侧",
        subject: "每日推荐",
        snippet: "",
      ),
      const MailPick(
        code: "000001",
        name: "平安银行",
        badge: "纯右侧",
        subject: "每日推荐",
        snippet: "",
      ),
    ];
    final early = [
      const EarlyThemeRow(
        theme: "封装材料",
        role: "跟踪",
        code: "002815",
        name: "崇达技术",
        stage: "拐点",
        signal: "拐点可跟踪",
        priceState: "走弱",
      ),
    ];
    final etfs = [
      const EtfBoardRow(
        board: "BK1036",
        name: "半导体",
        group: "科技",
        etf: "512480",
        priceState: "反弹",
        earnState: "扩张",
        signal: "等价格企稳",
      ),
    ];
    final elite = [
      EliteVerdict(
        pick: mail[0],
        passed: true,
        score: 80,
        reasons: const ["近10日最大单日涨幅 5.0%", "近5日主力净流入 1.00亿"],
        features: const EliteFeatures(
          code: "002815",
          ret5: 3,
          ret20: 8,
          maxDayGain10: 5,
          mainNet5: 1e8,
          superNet5: 5e7,
          blockNet20: 0,
          volRatio: 1.5,
          pos60: 60,
          maAligned: true,
          closeAboveMa20: true,
        ),
      ),
      EliteVerdict(
        pick: mail[1],
        passed: true,
        score: 70,
        reasons: const ["短线过筛"],
        features: const EliteFeatures(
          code: "000001",
          ret5: 2,
          ret20: 5,
          maxDayGain10: 4.2,
          mainNet5: 2e8,
          superNet5: 1e8,
          blockNet20: 0,
          volRatio: 1.2,
          pos60: 55,
          maAligned: true,
          closeAboveMa20: true,
        ),
      ),
    ];
    final picked = buildResonancePicks(
      mailPicks: mail,
      earlyRows: early,
      etfRows: etfs,
      elite: elite,
      limit: 20,
    );
    expect(picked.first.code, "002815");
    expect(picked.first.resonance, isTrue);
    expect(picked.first.badge, "信号共振");
  });

  test("STOCKAPP_PICKS v1 固定块能完整识别", () {
    final picks = parseStockserverMail(
      subject: "每日推荐",
      body: """
STOCKAPP_PICKS v1
date: 2026-11-23
month: 2026-10
可以买一半: 2
000860|顺鑫农业
600519|贵州茅台
纯右侧: 2
000001|平安银行
600519|贵州茅台
短线右侧: 1
000158|常山北明
END_STOCKAPP_PICKS

仅供个人研究，不构成投资建议，不会自动下单。
""",
    );
    expect(picks.map((item) => item.code).toSet(), {"000860", "600519", "000001", "000158"});
    expect(picks.firstWhere((item) => item.code == "000860").badge, "可以买一半");
    expect(picks.firstWhere((item) => item.code == "600519").badge, "可以买一半");
    expect(picks.firstWhere((item) => item.code == "000001").badge, "纯右侧");
    expect(picks.firstWhere((item) => item.code == "000158").badge, "短线右侧");
  });

  test("旧叙述格式里的纯右侧也能识别", () {
    final picks = parseStockserverMail(
      subject: "每日推荐",
      body:
          "说明：纯右侧是趋势名单，不是月线买点。短线右侧是另一类。\n"
          "关键数字\n"
          "可以买一半：1 只。顺鑫农业（000860），分位 13.9%\n"
          "纯右侧：2 只。农业银行（601288），近60日 +16.3%；邮储银行（601658），近60日 +16.7%\n"
          "短线右侧：1 只。常山北明（000158），近5日 +20.7%",
    );
    expect(picks.map((item) => item.code).toSet(), containsAll(["000860", "601288", "601658", "000158"]));
    expect(picks.firstWhere((item) => item.code == "000860").badge, "可以买一半");
    expect(picks.firstWhere((item) => item.code == "601288").badge, "纯右侧");
    expect(picks.firstWhere((item) => item.code == "000158").badge, "短线右侧");
  });

  test("基本面越好分数越高", () {
    final good = analyzeCompany(
      AnalysisInput(
        code: "600519",
        name: "好票",
        industry: "白酒",
        annuals: [
          _year(2024, ocf: 20, net: 18, roe: 25, margin: 30),
          _year(2023, ocf: 18, net: 16, roe: 24, margin: 29),
          _year(2022, ocf: 16, net: 14, roe: 23, margin: 28),
        ],
        pe: 20,
        yearEndPes: const [18, 22, 25, 30, 28],
      ),
    );
    final bad = analyzeCompany(
      AnalysisInput(
        code: "000001",
        name: "差票",
        industry: "白酒",
        annuals: [
          _year(2024, ocf: -1, net: 10, roe: 5),
          _year(2023, ocf: -2, net: 11, roe: 6),
          _year(2022, ocf: 3, net: 9, roe: 7),
        ],
        pledgeRatio: 85,
        pe: 80,
        yearEndPes: const [20, 25, 30, 35, 40],
      ),
    );
    expect(good.fundamentalScore, greaterThan(bad.fundamentalScore));
  });

  test("优中选优硬条件过滤并限制数量", () {
    DayBar bar(int day, double close, {double volume = 1000}) => DayBar(
          date: DateTime(2026, 1, 1).add(Duration(days: day)),
          open: close * 0.99,
          high: close * 1.02,
          low: close * 0.98,
          close: close,
          volume: volume,
        );
    FlowDay flow(int day, double main, double superNet) => FlowDay(
          date: DateTime(2026, 1, 1).add(Duration(days: day)),
          mainNet: main,
          superNet: superNet,
          bigNet: superNet * 0.5,
        );

    // 强票：近月上涨、站上均线、近10日有>4%、主力+超大单净流入
    final strongBars = <DayBar>[
      for (var i = 0; i < 40; i++)
        bar(i, 10 + i * 0.15, volume: i == 39 ? 3000 : 1000),
    ];
    // 人为制造一天大涨
    strongBars[35] = bar(35, strongBars[34].close * 1.05, volume: 2500);

    final weakBars = <DayBar>[
      for (var i = 0; i < 40; i++) bar(i, 20 - i * 0.05),
    ];

    final picks = [
      const MailPick(
        code: "000001",
        name: "强票",
        badge: "纯右侧",
        subject: "每日推荐",
        snippet: "",
      ),
      const MailPick(
        code: "000002",
        name: "弱票",
        badge: "短线右侧",
        subject: "每日推荐",
        snippet: "",
      ),
      const MailPick(
        code: "600519",
        name: "茅台半仓",
        badge: "可以买一半",
        subject: "每日推荐",
        snippet: "",
      ),
    ];

    final strongFlows = [for (var i = 30; i < 40; i++) flow(i, 2e7, 1e7)];
    final weakFlows = [for (var i = 30; i < 40; i++) flow(i, -2e7, -1e7)];

    final kept = selectElitePicks(
      picks: picks,
      barsByCode: {
        "000001": strongBars,
        "000002": weakBars,
        "600519": strongBars,
      },
      flowsByCode: {
        "000001": strongFlows,
        "000002": weakFlows,
        "600519": strongFlows,
      },
      blockNetByCode: const {},
      limit: 20,
    );

    expect(kept.map((item) => item.pick.code).toSet(), {"000001", "600519"});
    expect(kept.first.pick.code, "600519");
    expect(kept.length, lessThanOrEqualTo(20));
  });

  test("自选计划给出进场止盈止损", () {
    final bars = <DayBar>[
      for (var i = 0; i < 40; i++)
        DayBar(
          date: DateTime(2026, 1, 1).add(Duration(days: i)),
          open: 10 + i * 0.02,
          high: 10.3 + i * 0.02,
          low: 9.8 + i * 0.02,
          close: 10 + i * 0.02,
          volume: 1000,
        ),
    ];
    final plan = buildWatchPlan(
      bars: bars,
      since: DateTime(2026, 1, 1),
      refPrice: 10,
      mailBadge: "可以买一半",
    );
    expect(plan.entryHint, greaterThan(0));
    expect(plan.takeProfit, greaterThan(plan.entryHint));
    expect(plan.stopLoss, lessThan(plan.lastPrice));
    expect(plan.returnPct, greaterThan(0));
    expect(plan.action, isNotEmpty);
  });
}

AnnualFacts _year(
  int year, {
  required double ocf,
  required double net,
  required double roe,
  double margin = 15,
}) {
  return AnnualFacts(
    reportDate: DateTime(year, 12, 31),
    revenue: 100,
    revenueYoy: 5,
    netProfit: net,
    deductProfit: net,
    ocf: ocf,
    roe: roe,
    grossMargin: 40,
    netMargin: margin,
    turnover: 0.6,
    equityMultiplier: 1.4,
    debtRatio: 30,
    cashToProfit: ocf / net,
    shares: 10,
    receivables: 5,
    inventory: 8,
    goodwill: 0,
    equity: 80,
  );
}
