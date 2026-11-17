import "../analysis/inflection_engine.dart";
import "../analysis/outlook_builder.dart";
import "../analysis/quarter_builder.dart";
import "../analysis/segment_analyzer.dart";
import "../format.dart";
import "../models/models.dart";
import "eastmoney_client.dart";

class CompanyRepository {
  CompanyRepository({EastmoneyClient? client})
    : _client = client ?? EastmoneyClient();

  final EastmoneyClient _client;

  Future<CompanySnapshot> load(WatchCompany company) async {
    final warnings = <String>[];
    final results = await Future.wait<Object?>([
      _guard(() => _client.fetchProfile(company.code), warnings, "公司概况"),
      _guard(() => _client.fetchFinancials(company.code), warnings, "财务指标"),
      _guard(() => _client.fetchSegments(company.code), warnings, "主营构成"),
      _guard(() => _client.fetchNotices(company.code), warnings, "业绩公告"),
      _guard(() => _client.fetchForecasts(company.code), warnings, "业绩预告"),
      _guard(
        () => _client.fetchExpress(company.code, company.name),
        warnings,
        "业绩快报",
      ),
      _guard(
        () => _client.fetchQuote(company.code, company.quoteId),
        warnings,
        "行情",
      ),
    ]);

    final profile = results[0] as CompanyProfile?;
    final periods =
        (results[1] as List<FinancePeriod>?) ?? const <FinancePeriod>[];
    final rawSegments =
        (results[2] as List<BizSegment>?) ?? const <BizSegment>[];
    final notices = (results[3] as List<PerformanceNotice>?) ?? const [];
    final forecasts = (results[4] as List<ProfitForecast>?) ?? const [];
    final express = (results[5] as List<PerformanceNotice>?) ?? const [];
    final quote = results[6] as QuoteSnap?;

    if (profile == null && periods.isEmpty) {
      throw EastmoneyException(
        warnings.isEmpty ? "没有取到公开财务数据" : warnings.join("，"),
      );
    }

    final name = profile?.name.isNotEmpty == true
        ? profile!.name
        : company.name;
    final segments = withSegmentChanges(rawSegments);
    final quarters = buildSingleQuarters(periods);
    final mergedNotices = _mergeNotices(name, notices, express, forecasts);
    final inflections = detectInflections(
      code: company.code,
      name: name,
      periods: periods,
      quarters: quarters,
      segments: segments,
      forecasts: forecasts,
    );
    final outlook = buildOutlook(
      name: name,
      periods: periods,
      quarters: quarters,
      segments: segments,
      forecasts: forecasts,
    );
    return CompanySnapshot(
      code: company.code,
      name: name,
      profile: profile,
      quote: quote,
      periods: periods,
      quarters: quarters,
      segments: segments,
      notices: mergedNotices,
      forecasts: [...forecasts]
        ..sort((a, b) => b.noticeDate.compareTo(a.noticeDate)),
      inflections: inflections,
      outlook: outlook,
      warnings: warnings,
      fetchedAt: DateTime.now(),
    );
  }

  Future<List<SearchHit>> search(String keyword) => _client.search(keyword);

  Future<T?> _guard<T>(
    Future<T> Function() run,
    List<String> warnings,
    String label,
  ) async {
    try {
      return await run();
    } catch (_) {
      warnings.add(label);
      return null;
    }
  }
}

List<PerformanceNotice> _mergeNotices(
  String name,
  List<PerformanceNotice> notices,
  List<PerformanceNotice> express,
  List<ProfitForecast> forecasts,
) {
  final merged = <PerformanceNotice>[...notices];
  for (final item in express) {
    final exists = merged.any(
      (notice) => notice.category == "快报" && sameDay(notice.date, item.date),
    );
    if (!exists) merged.add(item);
  }
  for (final item in forecasts) {
    final exists = merged.any(
      (notice) =>
          notice.category == "预告" &&
          (sameDay(notice.date, item.noticeDate) ||
              notice.title.contains(item.predictType)),
    );
    if (exists) continue;
    final amp = _amp(item);
    merged.add(
      PerformanceNotice(
        title: "$name：${periodTitle(item.reportDate)}业绩预告（${item.predictType}）",
        date: item.noticeDate,
        category: "预告",
        summary: [
          if (amp.isNotEmpty) amp,
          if ((item.summary ?? item.reason ?? "").isNotEmpty)
            clipText(item.summary ?? item.reason ?? "", 160),
        ].join(" "),
      ),
    );
  }
  merged.sort((a, b) => b.date.compareTo(a.date));
  final seen = <String>{};
  return [
    for (final item in merged)
      if (seen.add("${item.category}|${dayKey(item.date)}|${item.title}")) item,
  ];
}

String _amp(ProfitForecast item) {
  if (item.ampLower == null && item.ampUpper == null) {
    if (item.amtLower == null && item.amtUpper == null) return "";
    return "预计金额 ${formatYi(item.amtLower)} ~ ${formatYi(item.amtUpper)}";
  }
  if (item.ampLower != null && item.ampUpper != null) {
    return "同比 ${formatPct(item.ampLower, signed: true)} ~ ${formatPct(item.ampUpper, signed: true)}";
  }
  return "同比 ${formatPct(item.ampLower ?? item.ampUpper, signed: true)}";
}

CompanySnapshot hydrateSnapshot(CompanySnapshot snapshot) {
  if (snapshot.quarters.isNotEmpty) return snapshot;
  return CompanySnapshot(
    code: snapshot.code,
    name: snapshot.name,
    profile: snapshot.profile,
    quote: snapshot.quote,
    periods: snapshot.periods,
    quarters: buildSingleQuarters(snapshot.periods),
    segments: snapshot.segments,
    notices: snapshot.notices,
    forecasts: snapshot.forecasts,
    inflections: snapshot.inflections,
    outlook: snapshot.outlook,
    warnings: snapshot.warnings,
    fetchedAt: snapshot.fetchedAt,
  );
}
