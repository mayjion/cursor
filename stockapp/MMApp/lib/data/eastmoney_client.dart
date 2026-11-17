import "dart:convert";

import "package:http/http.dart" as http;

import "../format.dart";
import "../models/models.dart";

class EastmoneyException implements Exception {
  EastmoneyException(this.message);
  final String message;

  @override
  String toString() => message;
}

class EastmoneyClient {
  EastmoneyClient({http.Client? httpClient})
    : _http = httpClient ?? http.Client();

  final http.Client _http;

  static const _web = {
    "User-Agent": "Mozilla/5.0 mm_app/1.0 (research)",
    "Referer": "https://emweb.securities.eastmoney.com/",
  };

  Future<CompanyProfile> fetchProfile(String code) async {
    final body = await _get(
      Uri.parse(
        "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/"
        "CompanySurveyAjax?code=${exchangePrefix(code)}$code",
      ),
      headers: _web,
    );
    final basic = _map(body["jbzl"]);
    final issue = _map(body["fxxg"]);
    return CompanyProfile(
      code: code,
      name: (basic["agjc"] ?? code).toString(),
      industry: (basic["sshy"] ?? basic["sszjhhy"] ?? "").toString(),
      profile: (basic["gsjj"] ?? "").toString().trim(),
      listDate: _dayText(issue["ssrq"]),
      employees: asDouble(basic["gyrs"]),
    );
  }

  Future<List<FinancePeriod>> fetchFinancials(String code) async {
    final body = await _get(
      _dataCenter("https://datacenter-web.eastmoney.com/api/data/v1/get", {
        "reportName": "RPT_F10_FINANCE_MAINFINADATA",
        "columns": "ALL",
        "filter": '(SECURITY_CODE="$code")',
        "pageNumber": "1",
        "pageSize": "20",
        "sortColumns": "REPORT_DATE",
        "sortTypes": "-1",
        "source": "WEB",
        "client": "WEB",
      }),
      headers: _web,
    );
    return _rows(
      body,
    ).map(_period).where((item) => item.reportType.isNotEmpty).toList();
  }

  Future<List<BizSegment>> fetchSegments(String code) async {
    final secu = "$code.${exchangePrefix(code)}";
    final rows = await _paged(
      host: "https://datacenter.eastmoney.com/securities/api/data/get",
      query: {
        "type": "RPT_F10_FN_MAINOP",
        "sty": "ALL",
        "filter": "(SECUCODE=\"$secu\")(REPORT_DATE>='2022-01-01')",
        "sr": "-1",
        "st": "REPORT_DATE",
        "source": "HSF10",
        "client": "PC",
      },
    );
    return [
      for (final row in rows)
        if (!isBlankSegment(row))
          BizSegment(
            reportDate: parseDay(row["REPORT_DATE"]) ?? DateTime(1970),
            type: (row["MAINOP_TYPE"] ?? "").toString(),
            name: (row["ITEM_NAME"] ?? "").toString().trim(),
            income: asDouble(row["MAIN_BUSINESS_INCOME"]),
            ratio: ratioToPercent(asDouble(row["MBI_RATIO"])),
            grossMargin: ratioToPercent(asDouble(row["GROSS_RPOFIT_RATIO"])),
            profit: asDouble(row["MAIN_BUSINESS_RPOFIT"]),
          ),
    ];
  }

  Future<List<PerformanceNotice>> fetchNotices(String code) async {
    final cutoff = DateTime.now().subtract(const Duration(days: 365 * 3 + 40));
    final notices = <PerformanceNotice>[];
    for (var page = 1; page <= 8; page++) {
      final body = await _get(
        Uri.https("np-anotice-stock.eastmoney.com", "/api/security/ann", {
          "sr": "-1",
          "page_size": "50",
          "page_index": "$page",
          "ann_type": "A",
          "client_source": "web",
          "stock_list": code,
          "f_node": "0",
          "s_node": "0",
        }),
        headers: const {
          "User-Agent": "Mozilla/5.0 mm_app/1.0 (research)",
          "Referer": "https://data.eastmoney.com/notices/",
        },
      );
      final list = _noticeList(body);
      if (list.isEmpty) break;
      var reachedOld = false;
      for (final row in list) {
        final title = (row["title"] ?? row["title_ch"] ?? "").toString();
        final date = parseDay(row["notice_date"]);
        if (date == null) continue;
        if (date.isBefore(cutoff)) {
          reachedOld = true;
          continue;
        }
        if (!isPerformanceTitle(title)) continue;
        final art = (row["art_code"] ?? "").toString();
        notices.add(
          PerformanceNotice(
            title: title,
            date: date,
            category: noticeCategory(title),
            url: art.isEmpty
                ? null
                : "https://data.eastmoney.com/notices/detail/$code/$art.html",
          ),
        );
      }
      if (reachedOld || list.length < 50) break;
    }
    return notices;
  }

  Future<List<ProfitForecast>> fetchForecasts(String code) async {
    final body = await _get(
      _dataCenter("https://datacenter-web.eastmoney.com/api/data/v1/get", {
        "reportName": "RPT_PUBLIC_OP_NEWPREDICT",
        "columns": "ALL",
        "filter": '(SECURITY_CODE="$code")',
        "pageNumber": "1",
        "pageSize": "30",
        "sortColumns": "NOTICE_DATE",
        "sortTypes": "-1",
        "source": "WEB",
        "client": "WEB",
      }),
      headers: _web,
    );
    final cutoff = DateTime.now().subtract(const Duration(days: 365 * 3 + 40));
    return [
      for (final row in _rows(body))
        if (parseDay(row["NOTICE_DATE"]) != null &&
            !parseDay(row["NOTICE_DATE"])!.isBefore(cutoff))
          ProfitForecast(
            noticeDate: parseDay(row["NOTICE_DATE"])!,
            reportDate:
                parseDay(row["REPORT_DATE"]) ?? parseDay(row["NOTICE_DATE"])!,
            predictType: (row["PREDICT_TYPE"] ?? "").toString(),
            summary: _text(row["PREDICT_CONTENT"]),
            reason: _text(row["CHANGE_REASON_EXPLAIN"]),
            ampLower: asDouble(row["ADD_AMP_LOWER"]),
            ampUpper: asDouble(row["ADD_AMP_UPPER"]),
            amtLower: asDouble(row["PREDICT_AMT_LOWER"]),
            amtUpper: asDouble(row["PREDICT_AMT_UPPER"]),
          ),
    ];
  }

  Future<List<PerformanceNotice>> fetchExpress(String code, String name) async {
    final body = await _get(
      _dataCenter("https://datacenter-web.eastmoney.com/api/data/v1/get", {
        "reportName": "RPT_FCI_PERFORMANCEE",
        "columns": "ALL",
        "filter": '(SECURITY_CODE="$code")',
        "pageNumber": "1",
        "pageSize": "12",
        "sortColumns": "NOTICE_DATE",
        "sortTypes": "-1",
        "source": "WEB",
        "client": "WEB",
      }),
      headers: _web,
    );
    final cutoff = DateTime.now().subtract(const Duration(days: 365 * 3 + 40));
    return [
      for (final row in _rows(body))
        if (parseDay(row["NOTICE_DATE"]) != null &&
            !parseDay(row["NOTICE_DATE"])!.isBefore(cutoff))
          PerformanceNotice(
            title:
                "$name：${periodTitle(parseDay(row["REPORT_DATE"]) ?? DateTime.now())}业绩快报",
            date: parseDay(row["NOTICE_DATE"])!,
            category: "快报",
            summary:
                "营收 ${formatYi(asDouble(row["TOTAL_OPERATE_INCOME"]))}，"
                "同比 ${formatPct(asDouble(row["YSTZ"]), signed: true)}；"
                "归母净利 ${formatYi(asDouble(row["PARENT_NETPROFIT"]))}，"
                "同比 ${formatPct(asDouble(row["JLRTBZCL"]), signed: true)}。",
          ),
    ];
  }

  Future<QuoteSnap> fetchQuote(String code, String? quoteId) async {
    final secid = (quoteId != null && quoteId.contains("."))
        ? quoteId
        : guessQuoteId(code);
    final body = await _get(
      Uri.https("push2.eastmoney.com", "/api/qt/stock/get", {
        "secid": secid,
        "fields": "f43,f57,f58,f116,f162,f167,f169,f170",
      }),
      headers: const {
        "User-Agent": "Mozilla/5.0 mm_app/1.0 (research)",
        "Referer": "https://quote.eastmoney.com/",
      },
    );
    final data = _map(body["data"]);
    return QuoteSnap(
      price: _scaled(data["f43"]),
      change: _scaled(data["f169"]),
      changePct: _scaled(data["f170"]),
      pe: _scaled(data["f162"]),
      pb: _scaled(data["f167"]),
      marketCap: asDouble(data["f116"]),
    );
  }

  Future<List<SearchHit>> search(String keyword) async {
    final text = keyword.trim();
    if (text.isEmpty) return const [];
    final body = await _get(
      Uri.https("searchapi.eastmoney.com", "/api/suggest/get", {
        "input": text,
        "type": "14",
        "token": "D43BF722C8E33BDC906FB84D85E326E8",
        "count": "12",
      }),
      headers: const {
        "User-Agent": "Mozilla/5.0 mm_app/1.0 (research)",
        "Referer": "https://www.eastmoney.com/",
      },
    );
    final table = _map(body["QuotationCodeTable"]);
    final rows = table["Data"];
    if (rows is! List) return const [];
    return [
      for (final row in rows)
        if (row is Map && _isAshare(row))
          SearchHit(
            code: (row["Code"] ?? "").toString(),
            name: (row["Name"] ?? "").toString(),
            quoteId: (row["QuoteID"] ?? "").toString(),
            market: (row["SecurityTypeName"] ?? "").toString(),
          ),
    ];
  }

  Future<List<Map<String, Object?>>> _paged({
    required String host,
    required Map<String, String> query,
  }) async {
    final all = <Map<String, Object?>>[];
    for (var page = 1; page <= 3; page++) {
      final body = await _get(
        _dataCenter(host, {...query, "p": "$page", "ps": "500"}),
        headers: _web,
      );
      final result = _map(body["result"]);
      final rows = _rowsFrom(result["data"]);
      all.addAll(rows);
      final count = asDouble(result["count"])?.round() ?? rows.length;
      if (rows.isEmpty || all.length >= count) break;
    }
    return all;
  }

  Future<Map<String, Object?>> _get(
    Uri uri, {
    required Map<String, String> headers,
  }) async {
    final response = await _http
        .get(uri, headers: headers)
        .timeout(const Duration(seconds: 25));
    if (response.statusCode != 200) {
      throw EastmoneyException("数据接口返回 ${response.statusCode}");
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! Map) {
      throw EastmoneyException("数据接口返回格式异常");
    }
    return decoded.map((key, value) => MapEntry(key.toString(), value));
  }

  void close() => _http.close();
}

Uri _dataCenter(String url, Map<String, String> query) {
  return Uri.parse(url).replace(queryParameters: query);
}

FinancePeriod _period(Map<String, Object?> row) {
  final date = parseDay(row["REPORT_DATE"]) ?? DateTime(1970);
  final type = (row["REPORT_TYPE"] ?? "").toString();
  return FinancePeriod(
    reportDate: date,
    reportType: type,
    reportName: (row["REPORT_DATE_NAME"] ?? periodTitle(date)).toString(),
    noticeDate: parseDay(row["NOTICE_DATE"]),
    revenue: asDouble(row["TOTALOPERATEREVE"]),
    netProfit: asDouble(row["PARENTNETPROFIT"]),
    deductProfit: asDouble(row["KCFJCXSYJLR"]),
    ocf: asDouble(row["NETCASH_OPERATE_PK"]),
    grossMargin: asDouble(row["XSMLL"]),
    netMargin: asDouble(row["XSJLL"]),
    roe: asDouble(row["ROEJQ"]),
    eps: asDouble(row["EPSJB"]),
    revenueYoy: asDouble(row["TOTALOPERATEREVETZ"]),
    profitYoy: asDouble(row["PARENTNETPROFITTZ"]),
    deductYoy: asDouble(row["KCFJCXSYJLRTZ"]),
  );
}

bool isBlankSegment(Map<String, Object?> row) {
  final name = (row["ITEM_NAME"] ?? "").toString().trim();
  return name.isEmpty;
}

bool isPerformanceTitle(String title) {
  if (title.contains("摘要") || title.contains("英文")) return false;
  const keys = [
    "年度报告",
    "半年度报告",
    "季度报告",
    "第一季度",
    "第三季度",
    "一季度报告",
    "三季度报告",
    "业绩预告",
    "业绩快报",
    "年报",
    "半年报",
  ];
  return keys.any(title.contains);
}

String noticeCategory(String title) {
  if (title.contains("业绩预告")) return "预告";
  if (title.contains("业绩快报")) return "快报";
  if (title.contains("第一季度") || title.contains("一季度")) return "一季报";
  if (title.contains("第三季度") || title.contains("三季度")) return "三季报";
  if (title.contains("半年度") || title.contains("半年报")) return "半年报";
  if (title.contains("年度报告") || title.contains("年报")) return "年报";
  return "财报";
}

bool _isAshare(Map row) {
  final code = (row["Code"] ?? "").toString();
  if (!RegExp(r"^\d{6}$").hasMatch(code)) return false;
  final classify = (row["Classify"] ?? "").toString();
  final market = (row["SecurityTypeName"] ?? "").toString();
  return classify == "AStock" || market.contains("A");
}

List<Map<String, Object?>> _rows(Map<String, Object?> body) {
  return _rowsFrom(_map(body["result"])["data"]);
}

List<Map<String, Object?>> _rowsFrom(Object? raw) {
  if (raw is! List) return const [];
  return [
    for (final row in raw)
      if (row is Map) row.map((key, value) => MapEntry(key.toString(), value)),
  ];
}

List<Map<String, Object?>> _noticeList(Map<String, Object?> body) {
  final data = body["data"];
  if (data is Map && data["list"] is List) {
    return _rowsFrom(data["list"]);
  }
  return const [];
}

Map<String, Object?> _map(Object? raw) {
  if (raw is! Map) return const {};
  return raw.map((key, value) => MapEntry(key.toString(), value));
}

String? _text(Object? raw) {
  final text = (raw ?? "").toString().trim();
  if (text.isEmpty || text == "null") return null;
  return text;
}

String? _dayText(Object? raw) =>
    parseDay(raw) == null ? null : dayKey(parseDay(raw)!);

double? _scaled(Object? raw) {
  final value = asDouble(raw);
  if (value == null) return null;
  return value / 100;
}
