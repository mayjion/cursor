import "dart:convert";

import "package:http/http.dart" as http;

import "../analysis/elite_filter.dart";
import "../analysis/framework.dart";
import "../analysis/short_term.dart";

class MarketDataException implements Exception {
  MarketDataException(this.message);
  final String message;

  @override
  String toString() => message;
}

class MarketClient {
  MarketClient({http.Client? httpClient}) : _http = httpClient ?? http.Client();

  final http.Client _http;
  static const _headers = {
    "User-Agent": "Mozilla/5.0 future_app/1.0 (personal research)",
    "Referer": "https://emweb.securities.eastmoney.com/",
  };

  Future<List<SearchHit>> search(String keyword) async {
    final body = await _get(
      Uri.parse(
        "https://searchapi.eastmoney.com/api/suggest/get?input=${Uri.encodeQueryComponent(keyword)}&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count=8",
      ),
      const {
        "User-Agent": "Mozilla/5.0 future_app/1.0",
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
            code: row["Code"].toString(),
            name: (row["Name"] ?? "").toString(),
          ),
    ];
  }

  Future<AnalysisInput> load(String code, {String? mailBadge, String? fallbackName}) async {
    final normalized = code.padLeft(6, "0");
    final profile = await _profile(normalized);
    final annuals = await _annuals(normalized);
    final lines = await _segments(normalized);
    final controller = await _controller(normalized);
    final valuation = await _valuation(normalized);
    final pes = await _yearEndPes(normalized, annuals);
    final audit = await _audit(normalized);
    final bars = await dailyBars(normalized);
    return AnalysisInput(
      code: normalized,
      name: profile.$1.isEmpty ? (fallbackName ?? normalized) : profile.$1,
      industry: profile.$2,
      annuals: annuals,
      businessLines: lines,
      controllerRatio: controller,
      auditOpinion: audit,
      pe: valuation.$1,
      pb: valuation.$2,
      ps: valuation.$3,
      dividendYield: valuation.$4,
      yearEndPes: pes,
      dailyBars: bars,
      mailBadge: mailBadge,
    );
  }

  Future<List<DayBar>> dailyBars(String code) async {
    final normalized = code.padLeft(6, "0");
    final secid = "${_secid(normalized)}.$normalized";
    final body = await _get(
      Uri.parse(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=$secid&klt=101&fqt=1&beg=0&end=20500101&lmt=120&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
      ),
      const {
        "User-Agent": "Mozilla/5.0 future_app/1.0",
        "Referer": "https://quote.eastmoney.com/",
      },
    );
    final data = _map(body["data"]);
    final klines = data["klines"];
    if (klines is! List) return const [];
    final bars = <DayBar>[];
    for (final item in klines) {
      final parts = item.toString().split(",");
      if (parts.length < 6) continue;
      final date = DateTime.tryParse(parts[0]);
      final open = double.tryParse(parts[1]);
      final close = double.tryParse(parts[2]);
      final high = double.tryParse(parts[3]);
      final low = double.tryParse(parts[4]);
      final volume = double.tryParse(parts[5]);
      if (date == null ||
          open == null ||
          close == null ||
          high == null ||
          low == null ||
          volume == null) {
        continue;
      }
      bars.add(
        DayBar(
          date: date,
          open: open,
          high: high,
          low: low,
          close: close,
          volume: volume,
        ),
      );
    }
    return bars;
  }

  /// 东财资金流日线：主力=明盘，超大单≈暗盘代理。
  Future<List<FlowDay>> flowHistory(String code, {int limit = 30}) async {
    final normalized = code.padLeft(6, "0");
    final secid = "${_secid(normalized)}.$normalized";
    final body = await _get(
      Uri.parse(
        "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
        "?lmt=$limit&klt=101&secid=$secid"
        "&fields1=f1,f2,f3,f7"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
        "&ut=b2884a393a59ad64002292a3e90d46a5",
      ),
      const {
        "User-Agent": "Mozilla/5.0 future_app/1.0",
        "Referer": "https://data.eastmoney.com/",
      },
    );
    final data = _map(body["data"]);
    final klines = data["klines"];
    if (klines is! List) return const [];
    final days = <FlowDay>[];
    for (final item in klines) {
      final parts = item.toString().split(",");
      if (parts.length < 6) continue;
      final date = DateTime.tryParse(parts[0]);
      final main = double.tryParse(parts[1]);
      final big = double.tryParse(parts[4]);
      final superNet = double.tryParse(parts[5]);
      if (date == null || main == null || big == null || superNet == null) continue;
      days.add(
        FlowDay(
          date: date,
          mainNet: main,
          bigNet: big,
          superNet: superNet,
          changePct: parts.length >= 13 ? double.tryParse(parts[12]) : null,
        ),
      );
    }
    return days;
  }

  /// 近 [days] 个自然日内大宗成交买方-卖方金额（暗盘）。
  Future<double> blockTradeNet(String code, {int days = 20}) async {
    final normalized = code.padLeft(6, "0");
    final since = DateTime.now().subtract(Duration(days: days + 5));
    final filter =
        '(SECURITY_CODE="$normalized")(TRADE_DATE>=\'${_ymd(since)}\')';
    try {
      final rows = await _rows(
        "RPT_DATA_BLOCKTRADE",
        filter,
        pageSize: 50,
        sortColumns: "TRADE_DATE",
      );
      var buy = 0.0;
      var sell = 0.0;
      for (final row in rows) {
        final amount = _num(row["DEAL_AMOUNT"] ?? row["DEAL_AMT"] ?? row["TURNOVERRATE"]);
        final price = _num(row["DEAL_PRICE"]);
        final volume = _num(row["DEAL_VOLUME"]);
        var yuan = amount;
        if (yuan == null && price != null && volume != null) {
          yuan = price * volume * 100; // 手→股的粗略兜底
        }
        if (yuan == null) continue;
        final premium = _num(row["PREMIUM_RATIO"] ?? row["CHANGE_RATE"]);
        // 溢价偏向买方承接，折价偏向卖方出货。
        if (premium != null && premium < 0) {
          sell += yuan.abs();
        } else {
          buy += yuan.abs();
        }
      }
      return buy - sell;
    } on Object {
      return 0;
    }
  }

  String _ymd(DateTime day) =>
      "${day.year.toString().padLeft(4, "0")}-${day.month.toString().padLeft(2, "0")}-${day.day.toString().padLeft(2, "0")}";

  Future<(String, String)> _profile(String code) async {
    final body = await _get(
      Uri.parse(
        "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/CompanySurveyAjax?code=${_prefix(code)}$code",
      ),
      _headers,
    );
    final basic = _map(body["jbzl"]);
    return (
      (basic["agjc"] ?? "").toString(),
      (basic["sshy"] ?? "").toString(),
    );
  }

  Future<List<AnnualFacts>> _annuals(String code) async {
    final finance = await _rows(
      "RPT_F10_FINANCE_MAINFINADATA",
      '(SECURITY_CODE="$code")',
      pageSize: 24,
    );
    final balance = await _rows(
      "RPT_F10_FINANCE_GBALANCE",
      '(SECURITY_CODE="$code")',
      pageSize: 24,
    );
    final byDate = <String, Map<String, Object?>>{};
    for (final row in balance) {
      final key = _day(row["REPORT_DATE"]);
      if (key != null) byDate[key] = row;
    }
    final annuals = <AnnualFacts>[];
    for (final row in finance) {
      final type = (row["REPORT_TYPE"] ?? "").toString();
      if (!type.contains("年报")) continue;
      final day = _day(row["REPORT_DATE"]);
      final sheet = day == null ? null : byDate[day];
      annuals.add(
        AnnualFacts(
          reportDate: DateTime.tryParse(day ?? "") ?? DateTime(1970),
          revenue: _num(row["TOTALOPERATEREVE"]),
          revenueYoy: _num(row["TOTALOPERATEREVETZ"]),
          netProfit: _num(row["PARENTNETPROFIT"]),
          deductProfit: _num(row["KCFJCXSYJLR"]),
          ocf: _num(row["NETCASH_OPERATE_PK"]),
          roe: _num(row["ROEJQ"]),
          grossMargin: _num(row["XSMLL"]),
          netMargin: _num(row["XSJLL"]),
          turnover: _num(row["TOAZZL"]),
          equityMultiplier: _num(row["QYCS"]),
          debtRatio: _num(row["ZCFZL"]),
          interestCover: _num(row["INTSTCOVRATE"]),
          cashToProfit: _num(row["NCO_NETPROFIT"]),
          shares: _num(row["TOTAL_SHARE"]),
          receivables: _num(sheet?["NOTE_ACCOUNTS_RECE"]) ?? _num(sheet?["ACCOUNTS_RECE"]),
          inventory: _num(sheet?["INVENTORY"]),
          goodwill: _num(sheet?["GOODWILL"]),
          equity: _num(sheet?["TOTAL_EQUITY"]) ?? _num(row["TOTAL_EQUITY_PK"]),
          inventoryTurnover: _num(row["CHZZL"]),
        ),
      );
    }
    annuals.sort((a, b) => b.reportDate.compareTo(a.reportDate));
    return annuals.take(6).toList();
  }

  Future<List<String>> _segments(String code) async {
    final secu = "$code.${_market(code)}";
    final uri = Uri.parse("https://datacenter.eastmoney.com/securities/api/data/get").replace(
      queryParameters: {
        "type": "RPT_F10_FN_MAINOP",
        "sty": "ALL",
        "filter": '(SECUCODE="$secu")',
        "sr": "-1",
        "st": "REPORT_DATE",
        "p": "1",
        "ps": "80",
        "source": "HSF10",
        "client": "PC",
      },
    );
    final body = await _get(uri, _headers);
    final rows = _list(_map(body["result"])["data"]);
    if (rows.isEmpty) return const [];
    final latest = _day(rows.first["REPORT_DATE"]);
    final lines = <String>[];
    for (final row in rows) {
      if (_day(row["REPORT_DATE"]) != latest) continue;
      if ((row["MAINOP_TYPE"] ?? "").toString() != "2" &&
          (row["MAINOP_TYPE"] ?? "").toString() != "行业") {
        if ((row["MAINOP_TYPE"] ?? "").toString().isNotEmpty &&
            !(row["MAINOP_TYPE"] ?? "").toString().contains("行业")) {
          continue;
        }
      }
      final name = (row["ITEM_NAME"] ?? "").toString().trim();
      final ratio = _num(row["MBI_RATIO"]);
      if (name.isEmpty) continue;
      final shown = ratio == null
          ? name
          : "$name ${ratio > 1 ? ratio.toStringAsFixed(1) : (ratio * 100).toStringAsFixed(1)}%";
      lines.add(shown);
      if (lines.length == 4) break;
    }
    return lines;
  }

  Future<double?> _controller(String code) async {
    final body = await _get(
      Uri.parse(
        "https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/PageAjax?code=${_prefix(code)}$code",
      ),
      _headers,
    );
    final rows = body["sjkzr"];
    if (rows is! List || rows.isEmpty || rows.first is! Map) return null;
    final row = (rows.first as Map).map((k, v) => MapEntry(k.toString(), v));
    return _num(row["HOLD_RATIO"]);
  }

  Future<(double?, double?, double?, double?)> _valuation(String code) async {
    final rows = await _rows(
      "RPT_VALUEANALYSIS_DET",
      '(SECURITY_CODE="$code")',
      pageSize: 1,
    );
    if (rows.isEmpty) return (null, null, null, null);
    final row = rows.first;
    return (
      _num(row["PE_TTM"]),
      _num(row["PB_MRQ"]),
      _num(row["PS_TTM"]),
      _num(row["DIVIDEND_RATE"] ?? row["DV_TTM"]),
    );
  }

  Future<List<double>> _yearEndPes(String code, List<AnnualFacts> annuals) async {
    final secid = "${_secid(code)}.$code";
    final body = await _get(
      Uri.parse(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=$secid&klt=103&fqt=1&beg=0&end=20500101&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
      ),
      const {
        "User-Agent": "Mozilla/5.0 future_app/1.0",
        "Referer": "https://quote.eastmoney.com/",
      },
    );
    final data = _map(body["data"]);
    final klines = data["klines"];
    if (klines is! List) return const [];
    final closeByYear = <int, double>{};
    for (final item in klines) {
      final parts = item.toString().split(",");
      if (parts.length < 3) continue;
      final date = DateTime.tryParse(parts[0]);
      final close = double.tryParse(parts[2]);
      if (date == null || close == null) continue;
      closeByYear[date.year] = close;
    }
    final pes = <double>[];
    for (final year in annuals) {
      final close = closeByYear[year.reportDate.year];
      final eps = year.eps;
      if (close == null || eps == null || eps <= 0) continue;
      pes.add(close / eps);
    }
    return pes;
  }

  Future<String?> _audit(String code) async {
    final body = await _get(
      Uri.https("np-anotice-stock.eastmoney.com", "/api/security/ann", {
        "sr": "-1",
        "page_size": "40",
        "page_index": "1",
        "ann_type": "A",
        "client_source": "web",
        "stock_list": code,
        "f_node": "0",
        "s_node": "0",
      }),
      const {
        "User-Agent": "Mozilla/5.0 future_app/1.0",
        "Referer": "https://data.eastmoney.com/notices/",
      },
    );
    final data = body["data"];
    final list = data is Map ? data["list"] : null;
    if (list is! List) return null;
    for (final row in list) {
      if (row is! Map) continue;
      final title = (row["title"] ?? "").toString();
      if (!title.contains("审计")) continue;
      if (title.contains("无法表示")) return "无法表示意见";
      if (title.contains("否定意见")) return "否定意见";
      if (title.contains("保留意见")) return "保留意见";
      if (title.contains("标准无保留") || title.contains("审计报告")) {
        return "标准无保留";
      }
    }
    return null;
  }

  Future<List<Map<String, Object?>>> _rows(
    String report,
    String filter, {
    int pageSize = 8,
    String sortColumns = "REPORT_DATE",
  }) async {
    final body = await _get(
      Uri.parse("https://datacenter-web.eastmoney.com/api/data/v1/get").replace(
        queryParameters: {
          "reportName": report,
          "columns": "ALL",
          "filter": filter,
          "pageNumber": "1",
          "pageSize": "$pageSize",
          "sortColumns": sortColumns,
          "sortTypes": "-1",
          "source": "WEB",
          "client": "WEB",
        },
      ),
      _headers,
    );
    return _list(_map(body["result"])["data"]);
  }

  Future<Map<String, Object?>> _get(Uri uri, Map<String, String> headers) async {
    final response = await _http.get(uri, headers: headers).timeout(const Duration(seconds: 25));
    if (response.statusCode != 200) {
      throw MarketDataException("行情接口返回 ${response.statusCode}");
    }
    final decoded = jsonDecode(response.body);
    if (decoded is! Map) throw MarketDataException("行情接口格式异常");
    return decoded.map((key, value) => MapEntry(key.toString(), value));
  }

  void close() => _http.close();
}

class SearchHit {
  const SearchHit({required this.code, required this.name});
  final String code;
  final String name;
}

String _prefix(String code) => code.startsWith("6") || code.startsWith("9") ? "SH" : "SZ";

String _market(String code) => code.startsWith("6") || code.startsWith("9") ? "SH" : "SZ";

String _secid(String code) => code.startsWith("6") || code.startsWith("9") ? "1" : "0";

bool _isAshare(Map row) {
  final code = (row["Code"] ?? "").toString();
  if (!RegExp(r"^\d{6}$").hasMatch(code)) return false;
  final market = (row["SecurityTypeName"] ?? "").toString();
  final classify = (row["Classify"] ?? "").toString();
  return classify == "AStock" || market.contains("A");
}

Map<String, Object?> _map(Object? raw) {
  if (raw is! Map) return const {};
  return raw.map((key, value) => MapEntry(key.toString(), value));
}

List<Map<String, Object?>> _list(Object? raw) {
  if (raw is! List) return const [];
  return [
    for (final row in raw)
      if (row is Map) row.map((key, value) => MapEntry(key.toString(), value)),
  ];
}

double? _num(Object? raw) {
  if (raw == null || raw == "") return null;
  return double.tryParse(raw.toString());
}

String? _day(Object? raw) {
  final text = (raw ?? "").toString();
  if (text.length < 10) return null;
  return text.substring(0, 10);
}
