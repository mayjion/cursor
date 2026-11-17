import "../format.dart";

enum InflectionKind {
  profit("利润"),
  revenue("营收"),
  deduct("扣非"),
  margin("毛利率"),
  cashflow("现金流"),
  quarterProfit("单季利润"),
  quarterRevenue("单季营收"),
  segment("业务"),
  forecast("预告");

  const InflectionKind(this.label);
  final String label;

  static InflectionKind byName(String name) =>
      InflectionKind.values.firstWhere((item) => item.name == name);
}

enum InflectionDirection {
  up("向上"),
  down("向下");

  const InflectionDirection(this.label);
  final String label;

  static InflectionDirection byName(String name) =>
      InflectionDirection.values.firstWhere((item) => item.name == name);
}

class WatchCompany {
  const WatchCompany({
    required this.code,
    required this.name,
    this.quoteId,
    required this.addedAt,
  });

  final String code;
  final String name;
  final String? quoteId;
  final DateTime addedAt;

  WatchCompany copyWith({String? name, String? quoteId}) {
    return WatchCompany(
      code: code,
      name: name ?? this.name,
      quoteId: quoteId ?? this.quoteId,
      addedAt: addedAt,
    );
  }

  Map<String, Object?> toJson() => {
    "code": code,
    "name": name,
    "quoteId": quoteId,
    "addedAt": addedAt.toIso8601String(),
  };

  factory WatchCompany.fromJson(Map<String, Object?> json) {
    return WatchCompany(
      code: json["code"] as String? ?? "",
      name: json["name"] as String? ?? "",
      quoteId: json["quoteId"] as String?,
      addedAt:
          DateTime.tryParse(json["addedAt"] as String? ?? "") ?? DateTime.now(),
    );
  }
}

class CompanyProfile {
  const CompanyProfile({
    required this.code,
    required this.name,
    required this.industry,
    required this.profile,
    this.listDate,
    this.employees,
  });

  final String code;
  final String name;
  final String industry;
  final String profile;
  final String? listDate;
  final double? employees;

  Map<String, Object?> toJson() => {
    "code": code,
    "name": name,
    "industry": industry,
    "profile": profile,
    "listDate": listDate,
    "employees": employees,
  };

  factory CompanyProfile.fromJson(Map<String, Object?> json) {
    return CompanyProfile(
      code: json["code"] as String? ?? "",
      name: json["name"] as String? ?? "",
      industry: json["industry"] as String? ?? "",
      profile: json["profile"] as String? ?? "",
      listDate: json["listDate"] as String?,
      employees: asDouble(json["employees"]),
    );
  }
}

class QuoteSnap {
  const QuoteSnap({
    this.price,
    this.change,
    this.changePct,
    this.pe,
    this.pb,
    this.marketCap,
  });

  final double? price;
  final double? change;
  final double? changePct;
  final double? pe;
  final double? pb;
  final double? marketCap;

  Map<String, Object?> toJson() => {
    "price": price,
    "change": change,
    "changePct": changePct,
    "pe": pe,
    "pb": pb,
    "marketCap": marketCap,
  };

  factory QuoteSnap.fromJson(Map<String, Object?> json) {
    return QuoteSnap(
      price: asDouble(json["price"]),
      change: asDouble(json["change"]),
      changePct: asDouble(json["changePct"]),
      pe: asDouble(json["pe"]),
      pb: asDouble(json["pb"]),
      marketCap: asDouble(json["marketCap"]),
    );
  }
}

class FinancePeriod {
  const FinancePeriod({
    required this.reportDate,
    required this.reportType,
    required this.reportName,
    this.noticeDate,
    this.revenue,
    this.netProfit,
    this.deductProfit,
    this.ocf,
    this.grossMargin,
    this.netMargin,
    this.roe,
    this.eps,
    this.revenueYoy,
    this.profitYoy,
    this.deductYoy,
  });

  final DateTime reportDate;
  final String reportType;
  final String reportName;
  final DateTime? noticeDate;
  final double? revenue;
  final double? netProfit;
  final double? deductProfit;
  final double? ocf;
  final double? grossMargin;
  final double? netMargin;
  final double? roe;
  final double? eps;
  final double? revenueYoy;
  final double? profitYoy;
  final double? deductYoy;

  Map<String, Object?> toJson() => {
    "reportDate": dayKey(reportDate),
    "reportType": reportType,
    "reportName": reportName,
    "noticeDate": noticeDate == null ? null : dayKey(noticeDate!),
    "revenue": revenue,
    "netProfit": netProfit,
    "deductProfit": deductProfit,
    "ocf": ocf,
    "grossMargin": grossMargin,
    "netMargin": netMargin,
    "roe": roe,
    "eps": eps,
    "revenueYoy": revenueYoy,
    "profitYoy": profitYoy,
    "deductYoy": deductYoy,
  };

  factory FinancePeriod.fromJson(Map<String, Object?> json) {
    return FinancePeriod(
      reportDate: parseDay(json["reportDate"]) ?? DateTime(1970),
      reportType: json["reportType"] as String? ?? "",
      reportName: json["reportName"] as String? ?? "",
      noticeDate: parseDay(json["noticeDate"]),
      revenue: asDouble(json["revenue"]),
      netProfit: asDouble(json["netProfit"]),
      deductProfit: asDouble(json["deductProfit"]),
      ocf: asDouble(json["ocf"]),
      grossMargin: asDouble(json["grossMargin"]),
      netMargin: asDouble(json["netMargin"]),
      roe: asDouble(json["roe"]),
      eps: asDouble(json["eps"]),
      revenueYoy: asDouble(json["revenueYoy"]),
      profitYoy: asDouble(json["profitYoy"]),
      deductYoy: asDouble(json["deductYoy"]),
    );
  }
}

class SingleQuarter {
  const SingleQuarter({
    required this.year,
    required this.quarter,
    required this.reportDate,
    this.revenue,
    this.netProfit,
    this.revenueYoy,
    this.profitYoy,
  });

  final int year;
  final int quarter;
  final DateTime reportDate;
  final double? revenue;
  final double? netProfit;
  final double? revenueYoy;
  final double? profitYoy;

  String get label {
    final yy = (year % 100).toString().padLeft(2, "0");
    return "$yy${quarterName(quarter)}";
  }
}

class BizSegment {
  const BizSegment({
    required this.reportDate,
    required this.type,
    required this.name,
    this.income,
    this.ratio,
    this.grossMargin,
    this.profit,
    this.yoy,
    this.ratioDelta,
  });

  /// 1 行业，2 产品，3 地区。占比与毛利率单位为百分点数值，如 86 表示 86%。
  final DateTime reportDate;
  final String type;
  final String name;
  final double? income;
  final double? ratio;
  final double? grossMargin;
  final double? profit;
  final double? yoy;
  final double? ratioDelta;

  Map<String, Object?> toJson() => {
    "reportDate": dayKey(reportDate),
    "type": type,
    "name": name,
    "income": income,
    "ratio": ratio,
    "grossMargin": grossMargin,
    "profit": profit,
    "yoy": yoy,
    "ratioDelta": ratioDelta,
  };

  factory BizSegment.fromJson(Map<String, Object?> json) {
    return BizSegment(
      reportDate: parseDay(json["reportDate"]) ?? DateTime(1970),
      type: json["type"] as String? ?? "",
      name: json["name"] as String? ?? "",
      income: asDouble(json["income"]),
      ratio: asDouble(json["ratio"]),
      grossMargin: asDouble(json["grossMargin"]),
      profit: asDouble(json["profit"]),
      yoy: asDouble(json["yoy"]),
      ratioDelta: asDouble(json["ratioDelta"]),
    );
  }
}

class PerformanceNotice {
  const PerformanceNotice({
    required this.title,
    required this.date,
    required this.category,
    this.url,
    this.summary,
  });

  final String title;
  final DateTime date;
  final String category;
  final String? url;
  final String? summary;

  Map<String, Object?> toJson() => {
    "title": title,
    "date": dayKey(date),
    "category": category,
    "url": url,
    "summary": summary,
  };

  factory PerformanceNotice.fromJson(Map<String, Object?> json) {
    return PerformanceNotice(
      title: json["title"] as String? ?? "",
      date: parseDay(json["date"]) ?? DateTime(1970),
      category: json["category"] as String? ?? "",
      url: json["url"] as String?,
      summary: json["summary"] as String?,
    );
  }
}

class ProfitForecast {
  const ProfitForecast({
    required this.noticeDate,
    required this.reportDate,
    required this.predictType,
    this.summary,
    this.reason,
    this.ampLower,
    this.ampUpper,
    this.amtLower,
    this.amtUpper,
  });

  final DateTime noticeDate;
  final DateTime reportDate;
  final String predictType;
  final String? summary;
  final String? reason;
  final double? ampLower;
  final double? ampUpper;
  final double? amtLower;
  final double? amtUpper;

  Map<String, Object?> toJson() => {
    "noticeDate": dayKey(noticeDate),
    "reportDate": dayKey(reportDate),
    "predictType": predictType,
    "summary": summary,
    "reason": reason,
    "ampLower": ampLower,
    "ampUpper": ampUpper,
    "amtLower": amtLower,
    "amtUpper": amtUpper,
  };

  factory ProfitForecast.fromJson(Map<String, Object?> json) {
    return ProfitForecast(
      noticeDate: parseDay(json["noticeDate"]) ?? DateTime(1970),
      reportDate: parseDay(json["reportDate"]) ?? DateTime(1970),
      predictType: json["predictType"] as String? ?? "",
      summary: json["summary"] as String?,
      reason: json["reason"] as String?,
      ampLower: asDouble(json["ampLower"]),
      ampUpper: asDouble(json["ampUpper"]),
      amtLower: asDouble(json["amtLower"]),
      amtUpper: asDouble(json["amtUpper"]),
    );
  }
}

class Inflection {
  const Inflection({
    required this.id,
    required this.code,
    required this.name,
    required this.kind,
    required this.direction,
    required this.title,
    required this.detail,
    required this.reportDate,
    this.noticeDate,
    this.isLatest = false,
    this.high = false,
    this.subject = "",
  });

  final String id;
  final String code;
  final String name;
  final InflectionKind kind;
  final InflectionDirection direction;
  final String title;
  final String detail;
  final DateTime reportDate;
  final DateTime? noticeDate;
  final bool isLatest;
  final bool high;
  final String subject;

  Inflection copyWith({bool? isLatest}) {
    return Inflection(
      id: id,
      code: code,
      name: name,
      kind: kind,
      direction: direction,
      title: title,
      detail: detail,
      reportDate: reportDate,
      noticeDate: noticeDate,
      isLatest: isLatest ?? this.isLatest,
      high: high,
      subject: subject,
    );
  }

  Map<String, Object?> toJson() => {
    "id": id,
    "code": code,
    "name": name,
    "kind": kind.name,
    "direction": direction.name,
    "title": title,
    "detail": detail,
    "reportDate": dayKey(reportDate),
    "noticeDate": noticeDate == null ? null : dayKey(noticeDate!),
    "isLatest": isLatest,
    "high": high,
    "subject": subject,
  };

  factory Inflection.fromJson(Map<String, Object?> json) {
    return Inflection(
      id: json["id"] as String? ?? "",
      code: json["code"] as String? ?? "",
      name: json["name"] as String? ?? "",
      kind: InflectionKind.byName(json["kind"] as String? ?? "profit"),
      direction: InflectionDirection.byName(
        json["direction"] as String? ?? "up",
      ),
      title: json["title"] as String? ?? "",
      detail: json["detail"] as String? ?? "",
      reportDate: parseDay(json["reportDate"]) ?? DateTime(1970),
      noticeDate: parseDay(json["noticeDate"]),
      isLatest: json["isLatest"] as bool? ?? false,
      high: json["high"] as bool? ?? false,
      subject: json["subject"] as String? ?? "",
    );
  }
}

class Outlook {
  const Outlook({
    required this.stance,
    required this.headline,
    required this.nowPoints,
    required this.futurePoints,
    required this.risks,
    this.revenueCagr,
    this.profitCagr,
  });

  final String stance;
  final String headline;
  final List<String> nowPoints;
  final List<String> futurePoints;
  final List<String> risks;
  final double? revenueCagr;
  final double? profitCagr;

  Map<String, Object?> toJson() => {
    "stance": stance,
    "headline": headline,
    "nowPoints": nowPoints,
    "futurePoints": futurePoints,
    "risks": risks,
    "revenueCagr": revenueCagr,
    "profitCagr": profitCagr,
  };

  factory Outlook.fromJson(Map<String, Object?> json) {
    return Outlook(
      stance: json["stance"] as String? ?? "分化",
      headline: json["headline"] as String? ?? "",
      nowPoints: _strings(json["nowPoints"]),
      futurePoints: _strings(json["futurePoints"]),
      risks: _strings(json["risks"]),
      revenueCagr: asDouble(json["revenueCagr"]),
      profitCagr: asDouble(json["profitCagr"]),
    );
  }
}

class CompanySnapshot {
  const CompanySnapshot({
    required this.code,
    required this.name,
    this.profile,
    this.quote,
    this.periods = const [],
    this.quarters = const [],
    this.segments = const [],
    this.notices = const [],
    this.forecasts = const [],
    this.inflections = const [],
    required this.outlook,
    this.warnings = const [],
    required this.fetchedAt,
  });

  final String code;
  final String name;
  final CompanyProfile? profile;
  final QuoteSnap? quote;
  final List<FinancePeriod> periods;
  final List<SingleQuarter> quarters;
  final List<BizSegment> segments;
  final List<PerformanceNotice> notices;
  final List<ProfitForecast> forecasts;
  final List<Inflection> inflections;
  final Outlook outlook;
  final List<String> warnings;
  final DateTime fetchedAt;

  Map<String, Object?> toJson() => {
    "version": 1,
    "code": code,
    "name": name,
    "profile": profile?.toJson(),
    "quote": quote?.toJson(),
    "periods": periods.map((item) => item.toJson()).toList(),
    "segments": segments.map((item) => item.toJson()).toList(),
    "notices": notices.map((item) => item.toJson()).toList(),
    "forecasts": forecasts.map((item) => item.toJson()).toList(),
    "inflections": inflections.map((item) => item.toJson()).toList(),
    "outlook": outlook.toJson(),
    "warnings": warnings,
    "fetchedAt": fetchedAt.toIso8601String(),
  };

  factory CompanySnapshot.fromJson(Map<String, Object?> json) {
    final periods = _maps(json["periods"]).map(FinancePeriod.fromJson).toList();
    final segments = _maps(json["segments"]).map(BizSegment.fromJson).toList();
    final name = json["name"] as String? ?? "";
    final code = json["code"] as String? ?? "";
    return CompanySnapshot(
      code: code,
      name: name,
      profile: json["profile"] is Map
          ? CompanyProfile.fromJson(_stringKey(json["profile"]))
          : null,
      quote: json["quote"] is Map
          ? QuoteSnap.fromJson(_stringKey(json["quote"]))
          : null,
      periods: periods,
      quarters: const [],
      segments: segments,
      notices: _maps(json["notices"]).map(PerformanceNotice.fromJson).toList(),
      forecasts: _maps(json["forecasts"]).map(ProfitForecast.fromJson).toList(),
      inflections: _maps(json["inflections"]).map(Inflection.fromJson).toList(),
      outlook: json["outlook"] is Map
          ? Outlook.fromJson(_stringKey(json["outlook"]))
          : const Outlook(
              stance: "分化",
              headline: "",
              nowPoints: [],
              futurePoints: [],
              risks: [],
            ),
      warnings: _strings(json["warnings"]),
      fetchedAt:
          DateTime.tryParse(json["fetchedAt"] as String? ?? "") ??
          DateTime.now(),
    );
  }
}

class SearchHit {
  const SearchHit({
    required this.code,
    required this.name,
    required this.quoteId,
    required this.market,
  });

  final String code;
  final String name;
  final String quoteId;
  final String market;
}

List<String> _strings(Object? raw) {
  if (raw is! List) return const [];
  return raw.map((item) => item.toString()).toList();
}

List<Map<String, Object?>> _maps(Object? raw) {
  if (raw is! List) return const [];
  return raw.whereType<Map>().map(_stringKey).toList();
}

Map<String, Object?> _stringKey(Object? raw) {
  final map = raw as Map;
  return map.map((key, value) => MapEntry(key.toString(), value));
}
