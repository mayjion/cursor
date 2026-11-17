import 'dart:convert';

import 'package:http/http.dart' as http;

import '../api/eastmoney_client.dart';
import 'limitup_config.dart';
import 'limitup_rules.dart';

class LimitupCandidate {
  const LimitupCandidate({
    required this.code,
    required this.name,
    this.marketCapYi,
    this.changePct,
    this.price,
    this.source = 'zt_pool',
    this.tradeDate,
  });

  final String code;
  final String name;
  final double? marketCapYi;
  final double? changePct;
  final double? price;
  final String source;
  final String? tradeDate;
}

String sinaSymbol(String code) {
  final c = code.padLeft(6, '0');
  if (c.startsWith('6') || c.startsWith('5') || c.startsWith('9')) {
    return 'sh$c';
  }
  return 'sz$c';
}

class LimitupCollectors {
  LimitupCollectors({http.Client? client, EastmoneyClient? eastmoney})
      : _client = client ?? http.Client(),
        _em = eastmoney ?? EastmoneyClient(),
        _ownsClient = client == null,
        _ownsEm = eastmoney == null;

  final http.Client _client;
  final EastmoneyClient _em;
  final bool _ownsClient;
  final bool _ownsEm;

  static const _headers = {
    'User-Agent':
        'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9',
  };

  void close() {
    if (_ownsClient) _client.close();
    if (_ownsEm) _em.close();
  }

  Future<List<LimitupCandidate>> fetchCandidates({
    LimitupConfig cfg = limitupConfig,
  }) async {
    var rows = await _fetchZtPool(cfg: cfg);
    if (rows.isEmpty) {
      rows = await _fetchFromClist(cfg: cfg);
    }
    if (rows.length > cfg.maxCandidates) {
      rows = rows.sublist(0, cfg.maxCandidates);
    }
    return rows;
  }

  Future<List<LimitupCandidate>> _fetchZtPool({
    required LimitupConfig cfg,
  }) async {
    final now = DateTime.now();
    final day =
        '${now.year}${now.month.toString().padLeft(2, '0')}${now.day.toString().padLeft(2, '0')}';
    final uri = Uri.parse('https://push2ex.eastmoney.com/getTopicZTPool')
        .replace(queryParameters: {
      'ut': '7eea3edcaed734bea9cbfc24409ed989',
      'dpt': 'wz.ztzt',
      'Pageindex': '0',
      'pagesize': '${cfg.ztPoolPagesize}',
      'sort': 'fbt:asc',
      'date': day,
    });
    try {
      final resp = await _client.get(
        uri,
        headers: {
          ..._headers,
          'Referer': 'https://quote.eastmoney.com/ztb/',
        },
      );
      if (resp.statusCode != 200) return [];
      final json = jsonDecode(resp.body);
      if (json is! Map) return [];
      final pool = ((json['data'] as Map?)?['pool'] as List?) ?? const [];
      final out = <LimitupCandidate>[];
      for (final row in pool) {
        if (row is! Map) continue;
        final code = '${row['c'] ?? ''}'.padLeft(6, '0');
        final name = '${row['n'] ?? ''}';
        if (code.length != 6 || int.tryParse(code) == null) continue;
        if (name.toUpperCase().contains('ST')) continue;
        if (code.startsWith('4') || code.startsWith('8')) continue;
        final mcap = (row['zsz'] as num?)?.toDouble() ??
            (row['tshare'] as num?)?.toDouble();
        double? yi;
        if (mcap != null && mcap > 1e6) yi = mcap / 1e8;
        if (yi != null && yi < cfg.minMarketCapYi) continue;
        out.add(
          LimitupCandidate(
            code: code,
            name: name,
            marketCapYi: yi == null ? null : double.parse(yi.toStringAsFixed(2)),
            changePct: (row['zdp'] as num?)?.toDouble(),
            price: (row['p'] as num?)?.toDouble(),
            tradeDate:
                '${day.substring(0, 4)}-${day.substring(4, 6)}-${day.substring(6, 8)}',
          ),
        );
      }
      final need = out.where((e) => e.marketCapYi == null).toList();
      if (need.isEmpty) return out;
      final caps = await _fetchLargeCapMap(minYi: cfg.minMarketCapYi);
      return [
        for (final r in out)
          if (r.marketCapYi != null)
            r
          else if (caps[r.code] != null && caps[r.code]! >= cfg.minMarketCapYi)
            LimitupCandidate(
              code: r.code,
              name: r.name,
              marketCapYi: double.parse(caps[r.code]!.toStringAsFixed(2)),
              changePct: r.changePct,
              price: r.price,
              source: r.source,
              tradeDate: r.tradeDate,
            ),
      ];
    } catch (_) {
      return [];
    }
  }

  Future<Map<String, double>> _fetchLargeCapMap({
    required double minYi,
    int pages = 8,
  }) async {
    final caps = <String, double>{};
    for (var page = 1; page <= pages; page++) {
      final diff = await _clistPage(
        page: page,
        fid: 'f20',
        fields: 'f12,f14,f20',
      );
      if (diff.isEmpty) break;
      for (final row in diff) {
        final code = '${row['f12'] ?? ''}'.padLeft(6, '0');
        final mcap = (row['f20'] as num?)?.toDouble();
        if (code.length != 6 || mcap == null) continue;
        final yi = mcap / 1e8;
        if (yi >= minYi) caps[code] = yi;
      }
      await Future<void>.delayed(const Duration(milliseconds: 150));
    }
    return caps;
  }

  Future<List<LimitupCandidate>> _fetchFromClist({
    required LimitupConfig cfg,
    int pages = 6,
  }) async {
    final out = <LimitupCandidate>[];
    for (var page = 1; page <= pages; page++) {
      final diff = await _clistPage(
        page: page,
        fid: 'f3',
        fields: 'f12,f14,f2,f3,f20',
      );
      if (diff.isEmpty) break;
      for (final row in diff) {
        final code = '${row['f12'] ?? ''}'.padLeft(6, '0');
        final name = '${row['f14'] ?? ''}';
        final chg = (row['f3'] as num?)?.toDouble() ?? 0;
        final mcap = (row['f20'] as num?)?.toDouble();
        if (code.length != 6 || name.toUpperCase().contains('ST')) continue;
        if (code.startsWith('4') || code.startsWith('8')) continue;
        if (mcap == null || mcap < cfg.minMarketCapYi * 1e8) continue;
        if (!isLimitUp(chg, code)) continue;
        out.add(
          LimitupCandidate(
            code: code,
            name: name,
            marketCapYi: double.parse((mcap / 1e8).toStringAsFixed(2)),
            changePct: chg,
            price: (row['f2'] as num?)?.toDouble(),
            source: 'clist',
          ),
        );
      }
      await Future<void>.delayed(const Duration(milliseconds: 150));
    }
    final seen = <String>{};
    return [
      for (final r in out)
        if (seen.add(r.code)) r,
    ];
  }

  Future<List<Map<String, dynamic>>> _clistPage({
    required int page,
    required String fid,
    required String fields,
  }) async {
    final urls = [
      'https://push2delay.eastmoney.com/api/qt/clist/get',
      'https://push2.eastmoney.com/api/qt/clist/get',
    ];
    final params = {
      'pn': '$page',
      'pz': '100',
      'po': '1',
      'np': '1',
      'fltt': '2',
      'invt': '2',
      'fid': fid,
      'fs': 'm:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048',
      'fields': fields,
      'ut': 'b2884a393a59ad64002292a3e90d46a5',
    };
    for (final base in urls) {
      try {
        final uri = Uri.parse(base).replace(queryParameters: params);
        final resp = await _client.get(uri, headers: _headers);
        if (resp.statusCode != 200) continue;
        final json = jsonDecode(resp.body);
        if (json is! Map) continue;
        final diff = ((json['data'] as Map?)?['diff'] as List?) ?? const [];
        return [
          for (final row in diff)
            if (row is Map) Map<String, dynamic>.from(row),
        ];
      } catch (_) {
        continue;
      }
    }
    return const [];
  }

  Future<List<Map<String, dynamic>>> fetchBars(String code, {int limit = 40}) async {
    try {
      final bars = await _em.fetchDailyBars(code, limit: limit);
      if (bars.isNotEmpty) {
        return [
          for (final b in bars)
            {
              'trade_date': b.tradeDate,
              'date': b.tradeDate,
              'open': b.open,
              'close': b.close,
              'high': b.high,
              'low': b.low,
              'volume': b.volume,
              'change_pct': b.changePercent,
            },
        ];
      }
    } catch (_) {}
    return _fetchSinaBars(code, limit: limit);
  }

  Future<List<Map<String, dynamic>>> _fetchSinaBars(
    String code, {
    int limit = 40,
  }) async {
    final uri = Uri.parse(
      'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData',
    ).replace(queryParameters: {
      'symbol': sinaSymbol(code),
      'scale': '240',
      'ma': 'no',
      'datalen': '$limit',
    });
    try {
      final resp = await _client.get(
        uri,
        headers: {..._headers, 'Referer': 'https://finance.sina.com.cn/'},
      );
      if (resp.statusCode != 200) return [];
      final rows = jsonDecode(resp.body);
      if (rows is! List) return [];
      final out = <Map<String, dynamic>>[];
      for (final row in rows) {
        if (row is! Map) continue;
        final day = '${row['day'] ?? row['date'] ?? ''}';
        final close = (row['close'] as num?)?.toDouble();
        if (day.isEmpty || close == null) continue;
        out.add({
          'trade_date': day,
          'date': day,
          'open': (row['open'] as num?)?.toDouble(),
          'close': close,
          'high': (row['high'] as num?)?.toDouble(),
          'low': (row['low'] as num?)?.toDouble(),
          'volume': (row['volume'] as num?)?.toDouble(),
          'change_pct': (row['percent'] as num?)?.toDouble() ??
              (row['change_pct'] as num?)?.toDouble(),
        });
      }
      // 补涨跌幅
      for (var i = 1; i < out.length; i++) {
        if (out[i]['change_pct'] != null) continue;
        final prev = (out[i - 1]['close'] as num?)?.toDouble();
        final cur = (out[i]['close'] as num?)?.toDouble();
        if (prev != null && prev > 0 && cur != null) {
          out[i]['change_pct'] = (cur / prev - 1) * 100;
        }
      }
      return out;
    } catch (_) {
      return [];
    }
  }

  /// 优先新浪超大单 r0_net，失败则东财超大单净流入。
  Future<Map<String, double>> fetchFlows(String code, {int limit = 30}) async {
    final sina = await _fetchSinaFlows(code, limit: limit);
    if (sina.length >= 10) return sina;
    try {
      final days = await _em.fetchFlowHistory(code, limit: limit);
      final map = <String, double>{};
      for (final d in days) {
        final v = d.superNetInflow != 0 ? d.superNetInflow : d.mainNetInflow;
        map[d.tradeDate] = v;
      }
      if (map.length >= sina.length) return map;
    } catch (_) {}
    return sina;
  }

  Future<Map<String, double>> _fetchSinaFlows(
    String code, {
    int limit = 30,
  }) async {
    final out = <String, double>{};
    const pageSize = 60;
    final pages = ((limit + pageSize - 1) / pageSize).ceil().clamp(1, 2);
    for (var page = 1; page <= pages; page++) {
      final uri = Uri.parse(
        'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_zjlrqs',
      ).replace(queryParameters: {
        'page': '$page',
        'num': '$pageSize',
        'sort': 'opendate',
        'asc': '0',
        'daima': sinaSymbol(code),
      });
      try {
        final resp = await _client.get(
          uri,
          headers: {
            ..._headers,
            'Referer': 'https://vip.stock.finance.sina.com.cn/',
          },
        );
        if (resp.statusCode != 200) break;
        final rows = jsonDecode(resp.body);
        if (rows is! List || rows.isEmpty) break;
        for (final row in rows) {
          if (row is! Map) continue;
          final d = '${row['opendate'] ?? ''}';
          final v = (row['r0_net'] as num?)?.toDouble() ??
              (row['netamount'] as num?)?.toDouble();
          if (d.isNotEmpty && v != null) out[d] = v;
        }
        if (out.length >= limit) break;
      } catch (_) {
        break;
      }
    }
    return out;
  }
}
