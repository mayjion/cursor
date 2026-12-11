// 四层基本面框架。阈值是需求文档里的示例默认值。
// 同业分位拿不到时降级为绝对阈值，并在文案里说明，不把缺数当成通过。

import "short_term.dart";

const disclaimer = "基于公开数据的框架化分析，不构成投资建议。";
const passIsNotBuy = "通过 = 未发现框架内硬伤，不代表值得买入";
const relativeValuationNote =
    "相对估值只说明市场今天怎么给同类公司定价，整个行业被高估时，相对便宜不等于便宜";
const signalCaveat = "这只是信号，需结合业务判断";

enum LayerStatus { pass, warn, fail, unknown }

extension LayerStatusText on LayerStatus {
  String get label {
    switch (this) {
      case LayerStatus.pass:
        return "通过";
      case LayerStatus.warn:
        return "预警";
      case LayerStatus.fail:
        return "不通过";
      case LayerStatus.unknown:
        return "数据不足";
    }
  }
}

enum Light { green, yellow, red, na }

extension LightText on Light {
  String get label {
    switch (this) {
      case Light.green:
        return "绿色";
      case Light.yellow:
        return "黄色";
      case Light.red:
        return "红色";
      case Light.na:
        return "不适用";
    }
  }
}

class AnnualFacts {
  const AnnualFacts({
    required this.reportDate,
    this.revenue,
    this.revenueYoy,
    this.netProfit,
    this.deductProfit,
    this.ocf,
    this.roe,
    this.grossMargin,
    this.netMargin,
    this.turnover,
    this.equityMultiplier,
    this.debtRatio,
    this.interestCover,
    this.cashToProfit,
    this.shares,
    this.receivables,
    this.inventory,
    this.goodwill,
    this.equity,
    this.inventoryTurnover,
  });

  final DateTime reportDate;
  final double? revenue;
  final double? revenueYoy;
  final double? netProfit;
  final double? deductProfit;
  final double? ocf;
  final double? roe;
  final double? grossMargin;
  final double? netMargin;
  final double? turnover;
  final double? equityMultiplier;
  final double? debtRatio;
  final double? interestCover;
  final double? cashToProfit;
  final double? shares;
  final double? receivables;
  final double? inventory;
  final double? goodwill;
  final double? equity;
  final double? inventoryTurnover;

  double? get eps {
    if (netProfit == null || shares == null || shares! <= 0) return null;
    return netProfit! / shares!;
  }
}

class CheckItem {
  const CheckItem({
    required this.group,
    required this.name,
    required this.value,
    required this.light,
    required this.note,
  });

  final String group;
  final String name;
  final String value;
  final Light light;
  final String note;

  Map<String, Object?> toJson() => {
    "group": group,
    "name": name,
    "value": value,
    "light": light.name,
    "note": note,
  };

  factory CheckItem.fromJson(Map<String, Object?> json) => CheckItem(
    group: json["group"] as String? ?? "",
    name: json["name"] as String? ?? "",
    value: json["value"] as String? ?? "",
    light: Light.values.byName(json["light"] as String? ?? "na"),
    note: json["note"] as String? ?? "",
  );
}

class AnalysisReport {
  const AnalysisReport({
    required this.code,
    required this.name,
    required this.industry,
    required this.reportPeriod,
    required this.generatedAt,
    required this.completeness,
    required this.lifecycle,
    required this.qualitative,
    required this.dupont,
    required this.landmine,
    required this.valuation,
    required this.summary,
    required this.hardFails,
    required this.businessLines,
    required this.moat,
    required this.controllerText,
    required this.capitalText,
    required this.businessModel,
    required this.roeSeries,
    required this.longRoe,
    required this.dupontConclusion,
    required this.checks,
    required this.valuationLines,
    required this.uncertainty,
    required this.valuationTag,
    required this.cautions,
    required this.headline,
    required this.fundamentalStory,
    required this.nextStep,
    required this.shortTerm,
    this.mailBadge,
    this.error,
  });

  final String code;
  final String name;
  final String industry;
  final String reportPeriod;
  final DateTime generatedAt;
  final int completeness;
  final String lifecycle;
  final LayerStatus qualitative;
  final LayerStatus dupont;
  final LayerStatus landmine;
  final LayerStatus valuation;
  final String summary;
  final List<String> hardFails;
  final List<String> businessLines;
  final String moat;
  final String controllerText;
  final String capitalText;
  final String businessModel;
  final List<String> roeSeries;
  final String longRoe;
  final String dupontConclusion;
  final List<CheckItem> checks;
  final List<String> valuationLines;
  final String uncertainty;
  final String valuationTag;
  final List<String> cautions;
  final String headline;
  final String fundamentalStory;
  final String nextStep;
  final ShortTermView shortTerm;
  final String? mailBadge;
  final String? error;

  bool get failed => error != null;

  /// 基本面越好分数越高，用来给推荐列表排序。
  int get fundamentalScore {
    if (failed) return -1000;
    var score = 0;
    score += _layerScore(qualitative) * 4;
    score += _layerScore(landmine) * 5;
    score += _layerScore(dupont) * 3;
    score += _layerScore(valuation) * 2;
    score -= hardFails.length * 40;
    final reds = checks.where((item) => item.light == Light.red).length;
    final yellows = checks.where((item) => item.light == Light.yellow).length;
    final greens = checks.where((item) => item.light == Light.green).length;
    score -= reds * 12;
    score -= yellows * 4;
    score += greens * 2;
    score += (completeness / 20).floor();
    if (valuationTag.contains("偏低")) score += 6;
    if (valuationTag.contains("偏高") || valuationTag.contains("显著偏高")) score -= 6;
    return score;
  }

  Map<String, Object?> toJson() => {
    "code": code,
    "name": name,
    "industry": industry,
    "reportPeriod": reportPeriod,
    "generatedAt": generatedAt.toIso8601String(),
    "completeness": completeness,
    "lifecycle": lifecycle,
    "qualitative": qualitative.name,
    "dupont": dupont.name,
    "landmine": landmine.name,
    "valuation": valuation.name,
    "summary": summary,
    "hardFails": hardFails,
    "businessLines": businessLines,
    "moat": moat,
    "controllerText": controllerText,
    "capitalText": capitalText,
    "businessModel": businessModel,
    "roeSeries": roeSeries,
    "longRoe": longRoe,
    "dupontConclusion": dupontConclusion,
    "checks": checks.map((item) => item.toJson()).toList(),
    "valuationLines": valuationLines,
    "uncertainty": uncertainty,
    "valuationTag": valuationTag,
    "cautions": cautions,
    "headline": headline,
    "fundamentalStory": fundamentalStory,
    "nextStep": nextStep,
    "shortTerm": shortTerm.toJson(),
    "mailBadge": mailBadge,
    "error": error,
  };

  factory AnalysisReport.fromJson(Map<String, Object?> json) {
    final shortRaw = json["shortTerm"];
    return AnalysisReport(
      code: json["code"] as String? ?? "",
      name: json["name"] as String? ?? "",
      industry: json["industry"] as String? ?? "",
      reportPeriod: json["reportPeriod"] as String? ?? "",
      generatedAt:
          DateTime.tryParse(json["generatedAt"] as String? ?? "") ??
          DateTime.now(),
      completeness: (json["completeness"] as num?)?.toInt() ?? 0,
      lifecycle: json["lifecycle"] as String? ?? "",
      qualitative: LayerStatus.values.byName(
        json["qualitative"] as String? ?? "unknown",
      ),
      dupont: LayerStatus.values.byName(json["dupont"] as String? ?? "unknown"),
      landmine: LayerStatus.values.byName(
        json["landmine"] as String? ?? "unknown",
      ),
      valuation: LayerStatus.values.byName(
        json["valuation"] as String? ?? "unknown",
      ),
      summary: json["summary"] as String? ?? "",
      hardFails: _strings(json["hardFails"]),
      businessLines: _strings(json["businessLines"]),
      moat: json["moat"] as String? ?? "",
      controllerText: json["controllerText"] as String? ?? "",
      capitalText: json["capitalText"] as String? ?? "",
      businessModel: json["businessModel"] as String? ?? "",
      roeSeries: _strings(json["roeSeries"]),
      longRoe: json["longRoe"] as String? ?? "",
      dupontConclusion: json["dupontConclusion"] as String? ?? "",
      checks: [
        for (final item in (json["checks"] as List? ?? const []))
          if (item is Map)
            CheckItem.fromJson(item.map((k, v) => MapEntry(k.toString(), v))),
      ],
      valuationLines: _strings(json["valuationLines"]),
      uncertainty: json["uncertainty"] as String? ?? "",
      valuationTag: json["valuationTag"] as String? ?? "",
      cautions: _strings(json["cautions"]),
      headline: json["headline"] as String? ?? json["summary"] as String? ?? "",
      fundamentalStory: json["fundamentalStory"] as String? ?? "",
      nextStep: json["nextStep"] as String? ?? "",
      shortTerm: shortRaw is Map
          ? ShortTermView.fromJson(
              shortRaw.map((key, value) => MapEntry(key.toString(), value)),
            )
          : const ShortTermView(
              status: LayerStatus.unknown,
              title: "短线未分析",
              verdict: "这是旧报告，没有短线部分。",
              lines: [],
              nextStep: "",
            ),
      mailBadge: json["mailBadge"] as String?,
      error: json["error"] as String?,
    );
  }

  AnalysisReport copyWith({String? mailBadge}) => AnalysisReport(
    code: code,
    name: name,
    industry: industry,
    reportPeriod: reportPeriod,
    generatedAt: generatedAt,
    completeness: completeness,
    lifecycle: lifecycle,
    qualitative: qualitative,
    dupont: dupont,
    landmine: landmine,
    valuation: valuation,
    summary: summary,
    hardFails: hardFails,
    businessLines: businessLines,
    moat: moat,
    controllerText: controllerText,
    capitalText: capitalText,
    businessModel: businessModel,
    roeSeries: roeSeries,
    longRoe: longRoe,
    dupontConclusion: dupontConclusion,
    checks: checks,
    valuationLines: valuationLines,
    uncertainty: uncertainty,
    valuationTag: valuationTag,
    cautions: cautions,
    headline: headline,
    fundamentalStory: fundamentalStory,
    nextStep: nextStep,
    shortTerm: shortTerm,
    mailBadge: mailBadge ?? this.mailBadge,
    error: error,
  );
}

List<String> _strings(Object? raw) {
  if (raw is! List) return const [];
  return [for (final item in raw) item.toString()];
}

int _layerScore(LayerStatus status) {
  return switch (status) {
    LayerStatus.pass => 10,
    LayerStatus.warn => 3,
    LayerStatus.unknown => 0,
    LayerStatus.fail => -12,
  };
}

class AnalysisInput {
  const AnalysisInput({
    required this.code,
    required this.name,
    required this.industry,
    required this.annuals,
    this.businessLines = const [],
    this.controllerRatio,
    this.pledgeRatio,
    this.auditOpinion,
    this.pe,
    this.pb,
    this.ps,
    this.dividendYield,
    this.yearEndPes = const [],
    this.dailyBars = const [],
    this.mailBadge,
  });

  final String code;
  final String name;
  final String industry;
  final List<AnnualFacts> annuals;
  final List<String> businessLines;
  final double? controllerRatio;
  final double? pledgeRatio;
  final String? auditOpinion;
  final double? pe;
  final double? pb;
  final double? ps;
  final double? dividendYield;
  final List<double> yearEndPes;
  final List<DayBar> dailyBars;
  final String? mailBadge;
}

AnalysisReport analyzeCompany(AnalysisInput input) {
  final years = [...input.annuals]
    ..sort((a, b) => b.reportDate.compareTo(a.reportDate));
  if (years.isEmpty) {
    return _errorReport(
      input,
      "没有读到年度财报，无法生成四层报告。",
    );
  }
  final latest = years.first;
  final checks = <CheckItem>[
    _cashQuality(years),
    _receivable(years),
    _inventory(years),
    _solvency(years),
    _profitQuality(years),
    _goodwill(latest),
    _audit(input.auditOpinion),
  ];
  final reds = checks.where((item) => item.light == Light.red).length;
  final yellows = checks.where((item) => item.light == Light.yellow).length;
  final landmine = reds > 0
      ? LayerStatus.fail
      : yellows > 0
      ? LayerStatus.warn
      : checks.every((item) => item.light == Light.na)
      ? LayerStatus.unknown
      : LayerStatus.pass;

  final hardFails = <String>[];
  if (_nonStandardAudit(input.auditOpinion)) {
    hardFails.add("审计意见为非标");
  }
  if (input.pledgeRatio != null && input.pledgeRatio! > 80) {
    hardFails.add("实控人质押比例 ${input.pledgeRatio!.toStringAsFixed(1)}%");
  }
  if (_ocfNegativeTwoYears(years)) {
    hardFails.add("经营活动现金流净额连续 2 年为负");
  }

  final model = _businessModel(years, input.industry);
  final qualitativeYellow = <String>[];
  if (input.pledgeRatio != null &&
      input.pledgeRatio! > 50 &&
      input.pledgeRatio! <= 80) {
    qualitativeYellow.add("质押比例超过 50%");
  }
  if (model.contains("杠杆")) qualitativeYellow.add("商业模式为杠杆驱动");
  final qualitative = hardFails.isNotEmpty
      ? LayerStatus.fail
      : qualitativeYellow.length >= 2
      ? LayerStatus.warn
      : LayerStatus.pass;

  final dupont = _dupontStatus(years);
  final uncertainty = _uncertainty(years, reds, yellows);
  final peRank = _percentile(input.pe, input.yearEndPes);
  final valuationTag = _valuationTag(peRank);
  final valuation = _valuationStatus(
    peRank,
    uncertainty,
    yellows,
    reds,
    input.pe,
  );
  final cautions = _cautions(peRank, uncertainty, yellows, reds);
  final roeSeries = [
    for (final year in years.take(5).toList().reversed)
      "${year.reportDate.year} ${_pct(year.roe)}",
  ];
  final shortTerm = analyzeShortTerm(input.dailyBars, mailBadge: input.mailBadge);
  final headline = _headline(
    qualitative: qualitative,
    landmine: landmine,
    valuationTag: valuationTag,
    shortTerm: shortTerm,
    mailBadge: input.mailBadge,
    hardFails: hardFails,
  );
  final fundamentalStory = _fundamentalStory(
    input: input,
    years: years,
    qualitative: qualitative,
    dupont: dupont,
    landmine: landmine,
    valuation: valuation,
    valuationTag: valuationTag,
    uncertainty: uncertainty,
    hardFails: hardFails,
    yellows: yellows,
    reds: reds,
    model: model,
    moat: _moat(years),
  );
  final nextStep = _nextStep(
    hardFails: hardFails,
    landmine: landmine,
    valuation: valuation,
    shortTerm: shortTerm,
    mailBadge: input.mailBadge,
  );
  final summary =
      "$headline · 基本面${_layerTone(qualitative, landmine)} · ${shortTerm.title}";

  return AnalysisReport(
    code: input.code,
    name: input.name,
    industry: input.industry,
    reportPeriod: "${latest.reportDate.year}年报",
    generatedAt: DateTime.now(),
    completeness: _completeness(input, years),
    lifecycle: _lifecycle(years),
    qualitative: qualitative,
    dupont: dupont,
    landmine: landmine,
    valuation: valuation,
    summary: summary,
    hardFails: hardFails,
    businessLines: input.businessLines,
    moat: _moat(years),
    controllerText: _controllerText(input),
    capitalText: "资本配置：公开接口没有稳定的分红、回购和并购序列，本项标为数据不足，不参与评级。",
    businessModel: model,
    roeSeries: roeSeries,
    longRoe: _longRoe(years),
    dupontConclusion: _dupontText(years, dupont),
    checks: checks,
    valuationLines: _valuationLines(input, peRank),
    uncertainty: uncertainty,
    valuationTag: valuationTag,
    cautions: cautions,
    headline: headline,
    fundamentalStory: fundamentalStory,
    nextStep: nextStep,
    shortTerm: shortTerm,
    mailBadge: input.mailBadge,
  );
}

AnalysisReport _errorReport(AnalysisInput input, String reason) {
  return AnalysisReport(
    code: input.code,
    name: input.name,
    industry: input.industry,
    reportPeriod: "—",
    generatedAt: DateTime.now(),
    completeness: 0,
    lifecycle: "数据不足",
    qualitative: LayerStatus.unknown,
    dupont: LayerStatus.unknown,
    landmine: LayerStatus.unknown,
    valuation: LayerStatus.unknown,
    summary: "报告没有生成",
    hardFails: const [],
    businessLines: const [],
    moat: "",
    controllerText: "",
    capitalText: "",
    businessModel: "",
    roeSeries: const [],
    longRoe: "",
    dupontConclusion: "",
    checks: const [],
    valuationLines: const [],
    uncertainty: "",
    valuationTag: "",
    cautions: const [],
    headline: "报告没有生成",
    fundamentalStory: reason,
    nextStep: "先检查网络或稍后再试。",
    shortTerm: const ShortTermView(
      status: LayerStatus.unknown,
      title: "短线未分析",
      verdict: "基本面都没出来，短线先不看。",
      lines: [],
      nextStep: "",
    ),
    mailBadge: input.mailBadge,
    error: reason,
  );
}

String _headline({
  required LayerStatus qualitative,
  required LayerStatus landmine,
  required String valuationTag,
  required ShortTermView shortTerm,
  required String? mailBadge,
  required List<String> hardFails,
}) {
  if (hardFails.isNotEmpty) return "先放一边：账上有硬伤";
  if (landmine == LayerStatus.fail) return "基本面有雷，不适合追";
  if (qualitative == LayerStatus.fail) return "生意底色不过关";
  final mail = mailBadge == null || mailBadge.isEmpty || mailBadge == "手动分析"
      ? null
      : mailBadge;
  if (landmine == LayerStatus.warn) {
    return mail == null
        ? "能看，但要带着提醒 · $valuationTag"
        : "$mail · 能看但要小心 · $valuationTag";
  }
  return mail == null
      ? "底子暂过关 · $valuationTag · ${shortTerm.title}"
      : "$mail · 底子暂过关 · ${shortTerm.title}";
}

String _layerTone(LayerStatus qualitative, LayerStatus landmine) {
  if (qualitative == LayerStatus.fail || landmine == LayerStatus.fail) {
    return "有硬伤";
  }
  if (qualitative == LayerStatus.warn || landmine == LayerStatus.warn) {
    return "要小心";
  }
  return "暂无硬伤";
}

String _fundamentalStory({
  required AnalysisInput input,
  required List<AnnualFacts> years,
  required LayerStatus qualitative,
  required LayerStatus dupont,
  required LayerStatus landmine,
  required LayerStatus valuation,
  required String valuationTag,
  required String uncertainty,
  required List<String> hardFails,
  required int yellows,
  required int reds,
  required String model,
  required String moat,
}) {
  final latest = years.first;
  final who = input.name.isEmpty ? "这家公司" : input.name;
  final industry = input.industry.isEmpty ? "它所在的行业" : input.industry;
  final lines = input.businessLines.take(2).join("、");

  final paras = <String>[];
  paras.add(
    lines.isEmpty
        ? "先把 $who 当一个生意看：它处在$industry。"
        : "先把 $who 当一个生意看：它处在$industry，手里主要做的是 $lines。",
  );

  final moatPlain = moat
      .replaceAll("护城河来源候选：", "看起来有点像靠")
      .replaceAll("护城河来源：未识别。", "护城河暂时看不清。")
      .replaceAll("这是毛利率持续偏高的代理标签，需人工判断，不是宽护城河结论。", "毛利率一直不低，但还不能直接当成护城河。")
      .replaceAll("没有足够的品牌、费用率或市占率证据，不自动下结论。", "公开数据里还找不到足够硬的品牌或份额证据。");
  final modelPlain = model
      .replaceAll("茅台模式（产品/品牌驱动，按净利率绝对阈值，同业分位暂缺）", "更像靠产品和品牌吃饭")
      .replaceAll("沃尔玛模式（周转驱动，按周转率绝对阈值，同业分位暂缺）", "更像靠周转速度赚钱")
      .replaceAll("均衡型。没有明显占优的单一因子，同业分位暂缺", "没有哪一项特别突出，比较均衡")
      .replaceAll("杠杆模式（风险提示）", "杠杆用得偏多，要额外小心");
  final earn = latest.roe == null
      ? "赚钱能力这栏数据不太齐。"
      : "最近一年股东回报（ROE）大约 ${_pct(latest.roe)}，商业模式$modelPlain。";
  paras.add("$moatPlain $earn ${_humanDupont(years, dupont)}");

  if (hardFails.isNotEmpty) {
    paras.add("真正要盯住的是硬伤：${hardFails.join("；")}。这种时候别因为“看起来便宜”就上手。");
  } else if (reds > 0) {
    paras.add("排雷仪表盘亮了 $reds 个红灯、${yellows} 个黄灯。更像“先把问题查清”，而不是急着找买点。");
  } else if (yellows > 0) {
    paras.add("排雷没有大红灯，但仍有 $yellows 个黄灯在提醒你：能看，可别当成完美公司。");
  } else {
    paras.add("排雷这边暂时没踩到框架里的坑。这只说明“没发现明显雷”，不等于“值得买”。");
  }

  paras.add(
    "估值上，现在的标签是「$valuationTag」，生意本身的不确定性偏「$uncertainty」。"
    "相对估值只说明市场今天怎么给同类定价；行业整体贵的时候，相对便宜也不等于真便宜。",
  );

  paras.add(
    _humanVerdict(
      qualitative: qualitative,
      dupont: dupont,
      landmine: landmine,
      valuation: valuation,
    ),
  );
  return paras.join("\n\n");
}

String _humanDupont(List<AnnualFacts> years, LayerStatus status) {
  final latest = years.first;
  final driver = _mainDriver(latest)
      .replaceAll("近一年更像靠高净利率。", "利润率是主要支撑。")
      .replaceAll("近一年更像靠周转。", "周转效率是主要支撑。")
      .replaceAll("近一年杠杆贡献偏高，不把它当成经营竞争力。", "杠杆贡献偏高，这不算真本事。")
      .replaceAll("三个因子没有哪一个特别突出。", "利润率、周转、杠杆都比较平均。");
  if (status == LayerStatus.warn) {
    return "拆开看，$driver 同时盈利质量在走弱，要提高警惕。";
  }
  if (status == LayerStatus.fail) {
    return "拆开看，$driver 而且回报水平已经偏低。";
  }
  return "拆开看，$driver";
}

String _humanVerdict({
  required LayerStatus qualitative,
  required LayerStatus dupont,
  required LayerStatus landmine,
  required LayerStatus valuation,
}) {
  if (landmine == LayerStatus.fail || qualitative == LayerStatus.fail) {
    return "一句话：基本面这边我不会当成主仓候选。";
  }
  if (landmine == LayerStatus.warn || valuation == LayerStatus.fail) {
    return "一句话：生意勉强能看，但要么有提醒、要么价格不舒服，更适合放自选慢慢盯。";
  }
  if (dupont == LayerStatus.warn) {
    return "一句话：没有明显雷，但赚钱质量在变差，先观察比追更合适。";
  }
  return "一句话：框架里暂时没抓到硬伤，可以继续往后看短线和仓位，而不是直接当成买入指令。";
}

String _nextStep({
  required List<String> hardFails,
  required LayerStatus landmine,
  required LayerStatus valuation,
  required ShortTermView shortTerm,
  required String? mailBadge,
}) {
  if (hardFails.isNotEmpty || landmine == LayerStatus.fail) {
    return "先从自选里拿掉或降到观察，不要因为邮件信号去硬接。";
  }
  if (mailBadge == "可以买一半") {
    if (shortTerm.status == LayerStatus.fail) {
      return "邮件说可以买一半，但短线偏弱。更稳妥是等回踩或量能冷静后再按计划小仓试。";
    }
    if (valuation == LayerStatus.fail) {
      return "邮件给了买一半参考，但估值层不舒服。最多按更小仓位试，别一口气买满。";
    }
    return "如果认可生意，可按“买一半”做小仓试探；另一半留给确认，不要追着当天情绪买满。";
  }
  if (mailBadge == "即将金叉" || mailBadge == "先观察") {
    return "这还是观察名单。基本面过关也只放自选盯着，等更明确的买点或邮件升级再说。";
  }
  if (mailBadge == "先别买") {
    return "邮件已经说先别买。基本面再好看也不抢跑。";
  }
  if (shortTerm.nextStep.isNotEmpty) return shortTerm.nextStep;
  return "把基本面结论和短线位置分开看：前者决定值不值得长拿，后者只决定今天急不急。";
}

CheckItem _cashQuality(List<AnnualFacts> years) {
  final ratios = <double>[];
  for (final year in years.take(3)) {
    if (year.netProfit == null || year.netProfit! <= 0) continue;
    final ratio = year.cashToProfit ??
        (year.ocf == null ? null : year.ocf! / year.netProfit!);
    if (ratio != null) ratios.add(ratio);
  }
  if (ratios.isEmpty) {
    return const CheckItem(
      group: "盈利质量",
      name: "现金流含金量",
      value: "不适用",
      light: Light.na,
      note: "净利润不为正时，这个比值没有比较意义。$signalCaveat",
    );
  }
  final anyNegative = ratios.any((item) => item < 0);
  final recent = ratios.take(2).toList();
  final light = anyNegative || (recent.length >= 2 && recent.every((item) => item < 0.5))
      ? Light.red
      : recent.length >= 2 && recent.every((item) => item < 0.8)
      ? Light.yellow
      : ratios.first >= 1
      ? Light.green
      : Light.yellow;
  return CheckItem(
    group: "盈利质量",
    name: "现金流含金量",
    value: recent.map((item) => item.toStringAsFixed(2)).join(" / "),
    light: light,
    note: "经营现金流相对净利润的倍数。$signalCaveat",
  );
}

CheckItem _receivable(List<AnnualFacts> years) {
  final gaps = _growthGaps(years, (year) => year.receivables);
  if (gaps == null) {
    return const CheckItem(
      group: "盈利质量",
      name: "应收账款异常",
      value: "数据不足",
      light: Light.na,
      note: "缺少连续年度的应收或营收，未评分。$signalCaveat",
    );
  }
  final latest = years.first;
  final ratio = (latest.receivables != null &&
          latest.revenue != null &&
          latest.revenue! > 0)
      ? latest.receivables! / latest.revenue!
      : null;
  final two = gaps.take(2).toList();
  final light = two.length >= 2 && two.every((item) => item > 20) && (ratio ?? 0) > 0.5
      ? Light.red
      : two.length >= 2 && two.every((item) => item > 10)
      ? Light.yellow
      : gaps.first <= 10
      ? Light.green
      : Light.yellow;
  return CheckItem(
    group: "盈利质量",
    name: "应收账款异常",
    value: "应收增速比营收高 ${gaps.first.toStringAsFixed(1)} 个百分点",
    light: light,
    note: "应收涨得比收入快，可能是回款变慢。$signalCaveat",
  );
}

CheckItem _inventory(List<AnnualFacts> years) {
  final gaps = _growthGaps(years, (year) => year.inventory);
  if (gaps == null) {
    return const CheckItem(
      group: "盈利质量",
      name: "存货异常",
      value: "数据不足",
      light: Light.na,
      note: "缺少连续年度存货，未评分。$signalCaveat",
    );
  }
  final turnDown = _downPct(years.map((year) => year.inventoryTurnover).toList());
  final light = gaps.length >= 2 &&
          gaps.take(2).every((item) => item > 25) &&
          turnDown != null &&
          turnDown > 20
      ? Light.red
      : gaps.first > 15 || (turnDown != null && turnDown > 10)
      ? Light.yellow
      : Light.green;
  return CheckItem(
    group: "盈利质量",
    name: "存货异常",
    value: "存货增速比营收高 ${gaps.first.toStringAsFixed(1)} 个百分点",
    light: light,
    note: "存货积压或周转变慢都只是信号。$signalCaveat",
  );
}

CheckItem _solvency(List<AnnualFacts> years) {
  final debt = years.first.debtRatio;
  final cover = years.first.interestCover;
  if (debt == null) {
    return const CheckItem(
      group: "稳健性",
      name: "偿债能力",
      value: "数据不足",
      light: Light.na,
      note: "没有资产负债率。行业分位暂缺，未评分。$signalCaveat",
    );
  }
  final light = debt > 70 || (cover != null && cover < 2)
      ? Light.red
      : debt > 60 || (cover != null && cover < 5)
      ? Light.yellow
      : Light.green;
  return CheckItem(
    group: "稳健性",
    name: "偿债能力",
    value:
        "资产负债率 ${debt.toStringAsFixed(1)}%${cover == null ? "" : "，利息保障 ${cover.toStringAsFixed(1)} 倍"}",
    light: light,
    note: "没有同业分位，黄色线暂用 60%，红色线用 70% 或利息保障低于 2 倍。$signalCaveat",
  );
}

CheckItem _profitQuality(List<AnnualFacts> years) {
  final ratios = <double>[];
  for (final year in years.take(3)) {
    if (year.netProfit == null || year.netProfit! <= 0 || year.deductProfit == null) {
      continue;
    }
    ratios.add(year.deductProfit! / year.netProfit!);
  }
  if (ratios.isEmpty) {
    return const CheckItem(
      group: "盈利质量",
      name: "利润质量",
      value: "数据不足",
      light: Light.na,
      note: "缺少扣非净利润。$signalCaveat",
    );
  }
  final light = ratios.any((item) => item < 0.5) ||
          (ratios.length >= 3 && ratios.every((item) => item < 0.7))
      ? Light.red
      : ratios.length >= 3 && ratios.every((item) => item < 0.9)
      ? Light.yellow
      : ratios.first >= 0.9
      ? Light.green
      : Light.yellow;
  return CheckItem(
    group: "盈利质量",
    name: "利润质量",
    value: "扣非/归母 ${ratios.first.toStringAsFixed(2)}",
    light: light,
    note: "扣非利润占比低，说明利润里非经常项目多。$signalCaveat",
  );
}

CheckItem _goodwill(AnnualFacts latest) {
  if (latest.goodwill == null || latest.equity == null || latest.equity! <= 0) {
    return const CheckItem(
      group: "稳健性",
      name: "商誉风险",
      value: "数据不足",
      light: Light.na,
      note: "没有商誉或净资产。商誉为空时不视为零。$signalCaveat",
    );
  }
  final ratio = latest.goodwill! / latest.equity! * 100;
  final light = ratio >= 20
      ? Light.red
      : ratio >= 10
      ? Light.yellow
      : Light.green;
  return CheckItem(
    group: "稳健性",
    name: "商誉风险",
    value: "${ratio.toStringAsFixed(1)}%",
    light: light,
    note: "商誉占净资产越高，减值时对利润的冲击越大。$signalCaveat",
  );
}

CheckItem _audit(String? opinion) {
  if (opinion == null || opinion.isEmpty) {
    return const CheckItem(
      group: "报告质量",
      name: "审计意见",
      value: "数据不足",
      light: Light.na,
      note: "没有读到年报审计意见，不把缺失当成标准无保留。报表清晰不等于生意赚钱。",
    );
  }
  final light = _nonStandardAudit(opinion) ? Light.red : Light.green;
  return CheckItem(
    group: "报告质量",
    name: "审计意见",
    value: opinion,
    light: light,
    note: "报告质量看审计意见，盈利质量看现金流和扣非。两者分开判断。",
  );
}

bool _nonStandardAudit(String? opinion) {
  if (opinion == null) return false;
  return opinion.contains("保留") ||
      opinion.contains("否定") ||
      opinion.contains("无法表示");
}

bool _ocfNegativeTwoYears(List<AnnualFacts> years) {
  final values = [
    for (final year in years.take(2))
      if (year.ocf != null) year.ocf!,
  ];
  return values.length >= 2 && values.every((item) => item < 0);
}

String _businessModel(List<AnnualFacts> years, String industry) {
  final recent = years.take(3).toList();
  final margins = [for (final year in recent) year.netMargin].whereType<double>();
  final turns = [for (final year in recent) year.turnover].whereType<double>();
  final levers = [for (final year in recent) year.equityMultiplier].whereType<double>();
  final avgMargin = _avg(margins.toList());
  final avgTurn = _avg(turns.toList());
  final risingLeverage = _rising(levers.toList());
  final financial = RegExp("银行|保险|证券|多元金融").hasMatch(industry);
  final notes = <String>[];
  if (!financial && risingLeverage && avgTurn != null && (levers.isNotEmpty && levers.first >= 3)) {
    notes.add("杠杆模式（风险提示）");
  }
  if (avgMargin != null && avgMargin >= 20) {
    notes.insert(0, "茅台模式（产品/品牌驱动，按净利率绝对阈值，同业分位暂缺）");
  } else if (avgTurn != null && avgTurn >= 1.2 && (avgMargin == null || avgMargin < 8)) {
    notes.insert(0, "沃尔玛模式（周转驱动，按周转率绝对阈值，同业分位暂缺）");
  } else {
    notes.insert(0, "均衡型。没有明显占优的单一因子，同业分位暂缺");
  }
  return notes.join("；");
}

LayerStatus _dupontStatus(List<AnnualFacts> years) {
  final roes = [for (final year in years.take(3)) year.roe].whereType<double>().toList();
  if (roes.length < 2) return LayerStatus.unknown;
  final down = roes.length >= 3 && roes[0] < roes[1] && roes[1] < roes[2];
  final factorDown = _factorWorsened(years);
  if (down && factorDown) return LayerStatus.warn;
  if (down && roes.first < 8) return LayerStatus.fail;
  if (down) return LayerStatus.warn;
  return LayerStatus.pass;
}

bool _factorWorsened(List<AnnualFacts> years) {
  bool down(double? Function(AnnualFacts year) pick) {
    final values = [for (final year in years.take(3)) pick(year)].whereType<double>().toList();
    return values.length >= 3 && values[0] < values[1] && values[1] < values[2];
  }

  return down((year) => year.netMargin) ||
      down((year) => year.turnover) ||
      down((year) => year.equityMultiplier);
}

String _dupontText(List<AnnualFacts> years, LayerStatus status) {
  final latest = years.first;
  final driver = _mainDriver(latest);
  final warning = status == LayerStatus.warn ? "触发盈利质量预警。" : "";
  return "ROE 拆成净利率 ${_pct(latest.netMargin)}、资产周转 ${_num(latest.turnover)}、权益乘数 ${_num(latest.equityMultiplier)}。$driver$warning 行业分位暂缺，恶化只按自身连续下降判断。";
}

String _mainDriver(AnnualFacts latest) {
  if ((latest.netMargin ?? 0) >= 20) return "近一年更像靠高净利率。";
  if ((latest.turnover ?? 0) >= 1.2) return "近一年更像靠周转。";
  if ((latest.equityMultiplier ?? 0) >= 3) return "近一年杠杆贡献偏高，不把它当成经营竞争力。";
  return "三个因子没有哪一个特别突出。";
}

String _longRoe(List<AnnualFacts> years) {
  final values = [for (final year in years) year.roe].whereType<double>().toList();
  if (values.isEmpty) return "长周期 ROE 数据不足";
  final three = _avg(values.take(3).toList());
  final five = _avg(values.take(5).toList());
  return "当年 ${_pct(values.first)} ｜ 3 年平均 ${_pct(three)} ｜ 5 年平均 ${_pct(five)}。只展示，不计入评分。";
}

String _moat(List<AnnualFacts> years) {
  final margins = [
    for (final year in years.take(3)) year.grossMargin,
  ].whereType<double>().toList();
  if (margins.length >= 2 && margins.every((item) => item >= 40)) {
    return "护城河来源候选：无形资产（品牌）。这是毛利率持续偏高的代理标签，需人工判断，不是宽护城河结论。";
  }
  return "护城河来源：未识别。没有足够的品牌、费用率或市占率证据，不自动下结论。";
}

String _controllerText(AnalysisInput input) {
  final hold = input.controllerRatio == null
      ? "实控人持股数据不足"
      : "实控人持股 ${input.controllerRatio!.toStringAsFixed(1)}%";
  final pledge = input.pledgeRatio == null
      ? "质押比例数据不足，不把缺失当成零质押"
      : "质押比例 ${input.pledgeRatio!.toStringAsFixed(1)}%";
  return "$hold；$pledge。";
}

String _lifecycle(List<AnnualFacts> years) {
  final growth = [
    for (final year in years.take(3)) year.revenueYoy,
  ].whereType<double>().toList();
  final avg = _avg(growth);
  if (avg == null) return "生命周期未判断，不参与评分";
  if (avg >= 15) return "成长（仅展示，不参与评分）";
  if (avg >= 0) return "成熟（仅展示，不参与评分）";
  return "衰退（仅展示，不参与评分）";
}

String _uncertainty(List<AnnualFacts> years, int reds, int yellows) {
  if (reds > 0) return "极高";
  final growth = [
    for (final year in years.take(4)) year.revenueYoy,
  ].whereType<double>().toList();
  final volatile = growth.length >= 3 &&
      (growth.reduce((a, b) => a > b ? a : b) -
              growth.reduce((a, b) => a < b ? a : b) >
          40);
  if (yellows >= 2 || volatile) return "高";
  if (yellows == 1) return "中";
  return "低";
}

double? _percentile(double? current, List<double> history) {
  if (current == null || current <= 0 || history.length < 3) return null;
  final samples = [...history, current];
  final below = samples.where((item) => item <= current).length;
  return below / samples.length * 100;
}

String _valuationTag(double? percentile) {
  if (percentile == null) return "数据不足";
  if (percentile < 30) return "偏低";
  if (percentile <= 70) return "合理";
  if (percentile <= 90) return "偏高";
  return "显著偏高";
}

LayerStatus _valuationStatus(
  double? percentile,
  String uncertainty,
  int yellows,
  int reds,
  double? pe,
) {
  if (pe != null && pe <= 0) return LayerStatus.unknown;
  if (percentile == null) return LayerStatus.unknown;
  final highUncertainty = uncertainty == "高" || uncertainty == "极高";
  if (percentile > 90 ||
      (percentile > 80 && yellows > 0) ||
      (percentile > 80 && highUncertainty)) {
    return LayerStatus.fail;
  }
  if ((percentile > 70 && percentile <= 90) ||
      (percentile <= 70 && highUncertainty)) {
    return LayerStatus.warn;
  }
  if (reds > 0 && percentile < 30) return LayerStatus.warn;
  return LayerStatus.pass;
}

List<String> _cautions(double? percentile, String uncertainty, int yellows, int reds) {
  final lines = <String>[relativeValuationNote];
  if (uncertainty == "高" || uncertainty == "极高") {
    lines.add("业务不确定性$uncertainty，需更大安全边际。这是对未来判断的把握程度，不是股价波动评级。");
  }
  if (percentile == null) return lines;
  if (percentile > 80 && reds > 0) lines.add("高度谨慎");
  if (percentile > 80 && yellows > 0 && reds == 0) lines.add("谨慎");
  if (percentile < 30 && reds > 0) lines.add("低价不等于安全");
  return lines;
}

List<String> _valuationLines(AnalysisInput input, double? peRank) {
  return [
    "PE(TTM) ${_num(input.pe)}，近 5 年年末采样分位 ${_pct(peRank)}",
    "PB ${_num(input.pb)}，PS ${_num(input.ps)}，股息率 ${_pct(input.dividendYield)}",
    "同业中位数暂缺，本次只使用自身历史分位。",
    "样本 ${input.yearEndPes.length} 个年末市盈率。亏损年份不参与分位。",
  ];
}

int _completeness(AnalysisInput input, List<AnnualFacts> years) {
  var hit = 0;
  var total = 8;
  if (years.isNotEmpty) hit++;
  if (input.businessLines.isNotEmpty) hit++;
  if (input.controllerRatio != null) hit++;
  if (input.pledgeRatio != null) hit++;
  if (input.auditOpinion != null) hit++;
  if (input.pe != null) hit++;
  if (years.first.ocf != null) hit++;
  if (years.first.roe != null) hit++;
  return (hit / total * 100).round();
}

List<double>? _growthGaps(
  List<AnnualFacts> years,
  double? Function(AnnualFacts year) pick,
) {
  final gaps = <double>[];
  for (var i = 0; i < years.length - 1 && gaps.length < 2; i++) {
    final now = pick(years[i]);
    final prev = pick(years[i + 1]);
    final revenueNow = years[i].revenue;
    final revenuePrev = years[i + 1].revenue;
    if (now == null || prev == null || prev == 0 || revenueNow == null || revenuePrev == null || revenuePrev == 0) {
      continue;
    }
    final itemGrowth = (now - prev) / prev.abs() * 100;
    final revenueGrowth = years[i].revenueYoy ??
        (revenueNow - revenuePrev) / revenuePrev.abs() * 100;
    gaps.add(itemGrowth - revenueGrowth);
  }
  if (gaps.isEmpty) return null;
  return gaps;
}

double? _downPct(List<double?> values) {
  final clean = values.whereType<double>().toList();
  if (clean.length < 2 || clean[1] == 0) return null;
  return (clean[1] - clean[0]) / clean[1].abs() * 100;
}

double? _avg(List<double> values) {
  if (values.isEmpty) return null;
  return values.reduce((a, b) => a + b) / values.length;
}

bool _rising(List<double> newestFirst) {
  if (newestFirst.length < 2) return false;
  return newestFirst[0] > newestFirst[1];
}

String _pct(double? value) => value == null ? "—" : "${value.toStringAsFixed(1)}%";

String _num(double? value) => value == null ? "—" : value.toStringAsFixed(2);
