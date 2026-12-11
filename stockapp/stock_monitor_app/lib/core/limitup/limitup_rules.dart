import 'limitup_config.dart';

bool isLimitUp(double chg, String code) {
  final c = code.padLeft(6, '0');
  if (c.startsWith('300') ||
      c.startsWith('301') ||
      c.startsWith('688') ||
      c.startsWith('689')) {
    return chg >= 19.5;
  }
  if (c.startsWith('4') || c.startsWith('8') || c.startsWith('92')) {
    return chg >= 29.5;
  }
  return chg >= 9.7;
}

/// 近 5 年前复权收盘分位。不超过 20 才推送。历史不够则不推。
Map<String, dynamic> fiveYearPercentile(
  List<Map<String, dynamic>> bars,
  int signalIndex,
) {
  if (signalIndex < 0 || signalIndex >= bars.length) {
    return {'ok': false, 'reason': '信号日索引无效', 'pct': null, 'bars': 0};
  }
  final sig = bars[signalIndex];
  final rawDay = '${sig['trade_date'] ?? sig['date'] ?? ''}'.substring(0, 10);
  final close = (sig['close'] as num?)?.toDouble();
  final end = DateTime.tryParse(rawDay);
  if (end == null || close == null || close <= 0) {
    return {'ok': false, 'reason': '涨停价无效', 'pct': null, 'bars': 0};
  }
  var month = end.month - 11;
  var year = end.year - 4;
  if (month <= 0) {
    month += 12;
    year -= 1;
  }
  final earliest = DateTime(year, month, end.day.clamp(1, 28));
  final windowStart = DateTime(end.year - 5, end.month, end.day.clamp(1, 28));
  final closes = <double>[];
  DateTime? first;
  for (final bar in bars.take(signalIndex)) {
    final raw = '${bar['trade_date'] ?? bar['date'] ?? ''}';
    final day = DateTime.tryParse(raw.length >= 10 ? raw.substring(0, 10) : raw);
    final price = (bar['close'] as num?)?.toDouble();
    if (day == null || price == null || price <= 0) continue;
    if (day.isBefore(windowStart) || !day.isBefore(end)) continue;
    closes.add(price);
    if (first == null || day.isBefore(first)) first = day;
  }
  if (first == null || first.isAfter(earliest) || closes.length < 900) {
    return {
      'ok': false,
      'reason': '近 5 年收盘不足',
      'pct': null,
      'bars': closes.length,
      'close': close,
      'signal_date': rawDay,
    };
  }
  final below = closes.where((item) => item <= close).length;
  final pct = below / closes.length * 100;
  final ok = pct <= 20.0 + 1e-8;
  return {
    'ok': ok,
    'reason': ok ? 'ok' : '分位${pct.toStringAsFixed(1)}%>20%',
    'pct': double.parse(pct.toStringAsFixed(2)),
    'bars': closes.length,
    'close': close,
    'signal_date': rawDay,
  };
}

double? pullbackLimitPrice(double? signalClose, {LimitupConfig cfg = limitupConfig}) {
  if (signalClose == null || signalClose <= 0) return null;
  return double.parse(
    (signalClose * (1.0 + cfg.entryPullbackDisc)).toStringAsFixed(4),
  );
}

String buildEntryHint(double? signalClose, {LimitupConfig cfg = limitupConfig}) {
  final lim = pullbackLimitPrice(signalClose, cfg: cfg);
  final px = lim != null && lim > 0
      ? lim.toStringAsFixed(2)
      : '涨停收盘×${(1 + cfg.entryPullbackDisc).toStringAsFixed(2)}';
  final discPct = (cfg.entryPullbackDisc * 100).toStringAsFixed(0);
  final targetPct = (cfg.targetRet * 100).toStringAsFixed(0);
  final stopPct = (cfg.stopLossRet * 100).toStringAsFixed(0);
  return '次日低开则买开盘；不低开则限价挂$px（收盘$discPct%），'
      '触及才买、不触及空仓；止盈≥$targetPct%、止损$stopPct%、'
      '最长${cfg.maxHoldDays}日未达标收盘离场';
}

class LimitupEval {
  const LimitupEval({
    required this.ok,
    required this.reason,
    required this.code,
    required this.name,
    this.pool,
    this.signalDate = '',
    this.marketCapYi = 0,
    this.signalChg = 0,
    this.signalClose,
    this.limitPrice,
    this.flowSum10 = 0,
    this.flowNear5 = 0,
    this.flowPrev5 = 0,
    this.flowToMcap = 0,
    this.volMaRatio = 0,
    this.upDays = 0,
    this.entryMode = '',
    this.entryHint = '',
    this.targetRet = 0.05,
    this.floorRet = 0.05,
    this.score = 0,
  });

  final bool ok;
  final String? pool;
  final String reason;
  final String code;
  final String name;
  final String signalDate;
  final double marketCapYi;
  final double signalChg;
  final double? signalClose;
  final double? limitPrice;
  final double flowSum10;
  final double flowNear5;
  final double flowPrev5;
  final double flowToMcap;
  final double volMaRatio;
  final int upDays;
  final String entryMode;
  final String entryHint;
  final double targetRet;
  final double floorRet;
  final double score;

  Map<String, dynamic> toJson() => {
        'ok': ok,
        'pool': pool,
        'reason': reason,
        'code': code,
        'name': name,
        'signal_date': signalDate,
        'market_cap_yi': marketCapYi,
        'signal_chg': signalChg,
        'signal_close': signalClose,
        'limit_price': limitPrice,
        'flow_sum_10': flowSum10,
        'flow_near5': flowNear5,
        'flow_prev5': flowPrev5,
        'flow_to_mcap': flowToMcap,
        'vol_ma_ratio': volMaRatio,
        'up_days': upDays,
        'entry_mode': entryMode,
        'entry_hint': entryHint,
        'target_ret': targetRet,
        'floor_ret': floorRet,
        'score': score,
      };
}

class _Bar {
  _Bar({
    required this.date,
    required this.close,
    required this.changePct,
    required this.volume,
  });
  final String date;
  final double close;
  final double changePct;
  final double volume;
}

LimitupEval evaluateLimitupBar({
  required String code,
  required String name,
  required double marketCapYi,
  required List<Map<String, dynamic>> bars,
  required Map<String, double> flows,
  LimitupConfig cfg = limitupConfig,
  int? signalIndex,
}) {
  final w = cfg.flowWindow;
  var entryHint = buildEntryHint(null, cfg: cfg);

  LimitupEval fail(String reason, {Map<String, dynamic>? extra}) {
    final sc = (extra?['signal_close'] as num?)?.toDouble();
    return LimitupEval(
      ok: false,
      pool: null,
      reason: reason,
      code: code.padLeft(6, '0'),
      name: name,
      signalDate: '${extra?['signal_date'] ?? ''}',
      marketCapYi: marketCapYi,
      signalChg: (extra?['signal_chg'] as num?)?.toDouble() ?? 0,
      signalClose: sc,
      limitPrice: pullbackLimitPrice(sc, cfg: cfg),
      flowSum10: (extra?['flow_sum_10'] as num?)?.toDouble() ?? 0,
      flowNear5: (extra?['flow_near5'] as num?)?.toDouble() ?? 0,
      flowPrev5: (extra?['flow_prev5'] as num?)?.toDouble() ?? 0,
      flowToMcap: (extra?['flow_to_mcap'] as num?)?.toDouble() ?? 0,
      volMaRatio: (extra?['vol_ma_ratio'] as num?)?.toDouble() ?? 0,
      upDays: (extra?['up_days'] as num?)?.toInt() ?? 0,
      entryMode: cfg.entryMode,
      entryHint: entryHint,
      targetRet: cfg.targetRet,
      floorRet: cfg.floorRet,
    );
  }

  if (marketCapYi < cfg.minMarketCapYi) return fail('市值未达100亿');
  if (cfg.excludeSt && name.toUpperCase().contains('ST')) return fail('ST');
  if (cfg.excludeBj &&
      (code.startsWith('4') || code.startsWith('8'))) {
    return fail('北交所');
  }
  if (bars.length < w + 1) return fail('K线不足');

  final parsed = <_Bar>[];
  for (final b in bars) {
    parsed.add(
      _Bar(
        date: '${b['trade_date'] ?? b['date'] ?? ''}',
        close: (b['close'] as num?)?.toDouble() ?? 0,
        changePct: (b['change_pct'] as num?)?.toDouble() ?? 0,
        volume: (b['volume'] as num?)?.toDouble() ?? 0,
      ),
    );
  }

  var i = signalIndex ?? (parsed.length - 1);
  if (i < w || i >= parsed.length) return fail('信号日索引无效');

  final sig = parsed[i];
  entryHint = buildEntryHint(sig.close > 0 ? sig.close : null, cfg: cfg);
  if (!isLimitUp(sig.changePct, code)) {
    return fail(
      '非涨停',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'signal_close': sig.close,
      },
    );
  }

  final pre = parsed.sublist(i - w, i);
  final vols = pre.map((b) => b.volume).toList();
  if (vols.any((v) => v <= 0)) {
    return fail(
      '前量无效',
      extra: {'signal_date': sig.date, 'signal_chg': sig.changePct},
    );
  }
  final prev5 = vols.sublist(0, 5);
  final near5 = vols.sublist(5);
  final maPrev = prev5.reduce((a, b) => a + b) / 5;
  final maNear = near5.reduce((a, b) => a + b) / 5;
  if (maPrev <= 0) {
    return fail(
      '前量均值为0',
      extra: {'signal_date': sig.date, 'signal_chg': sig.changePct},
    );
  }
  final volRatio = maNear / maPrev;
  if (volRatio < cfg.minVolMaRatio) {
    return fail(
      '放量不足(${volRatio.toStringAsFixed(2)}<${cfg.minVolMaRatio})',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'vol_ma_ratio': volRatio,
      },
    );
  }
  if (cfg.maxVolMaRatio > 0 && volRatio > cfg.maxVolMaRatio) {
    return fail(
      '放量过大(${volRatio.toStringAsFixed(2)}>${cfg.maxVolMaRatio})',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'vol_ma_ratio': volRatio,
      },
    );
  }

  final chain = [...prev5.sublist(prev5.length - 1), ...near5];
  var upDays = 0;
  for (var j = 1; j < chain.length; j++) {
    if (chain[j] > chain[j - 1]) upDays++;
  }
  if (upDays < cfg.minUpDaysIn5) {
    return fail(
      '放量天数不足($upDays)',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'vol_ma_ratio': volRatio,
        'up_days': upDays,
      },
    );
  }

  if (cfg.rejectPulseFake) {
    for (var j = 0; j < vols.length; j++) {
      if (vols[j] > cfg.pulseSpike * maPrev) {
        final end = j + 3 > vols.length ? vols.length : j + 3;
        if (end > j + 1) {
          final after = vols.sublist(j + 1, end);
          if (after.isNotEmpty &&
              after.reduce((a, b) => a + b) / after.length < 1.1 * maPrev) {
            return fail(
              '脉冲假放量',
              extra: {
                'signal_date': sig.date,
                'signal_chg': sig.changePct,
                'vol_ma_ratio': volRatio,
                'up_days': upDays,
              },
            );
          }
        }
      }
    }
  }

  final flowVals = <double>[];
  for (final b in pre) {
    final v = flows[b.date];
    if (v == null) {
      return fail(
        '主力数据缺失',
        extra: {
          'signal_date': sig.date,
          'signal_chg': sig.changePct,
          'vol_ma_ratio': volRatio,
          'up_days': upDays,
        },
      );
    }
    flowVals.add(v);
  }
  final flowSum = flowVals.reduce((a, b) => a + b);
  final flowPrev5 = flowVals.sublist(0, 5).reduce((a, b) => a + b);
  final flowNear5 = flowVals.sublist(5).reduce((a, b) => a + b);
  if (cfg.requireFlowSumPositive && flowSum <= 0) {
    return fail(
      '10日主力累计≤0',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'vol_ma_ratio': volRatio,
        'up_days': upDays,
        'flow_sum_10': flowSum,
      },
    );
  }

  final mcapYuan = marketCapYi * 1e8;
  final flowToMcap = mcapYuan > 0 ? flowSum / mcapYuan : 0.0;
  if (flowToMcap < cfg.watchFlowToMcap) {
    return fail(
      '主力/市值不足(${(flowToMcap * 100).toStringAsFixed(2)}%<${(cfg.watchFlowToMcap * 100).toStringAsFixed(2)}%)',
      extra: {
        'signal_date': sig.date,
        'signal_chg': sig.changePct,
        'vol_ma_ratio': volRatio,
        'up_days': upDays,
        'flow_sum_10': flowSum,
        'flow_near5': flowNear5,
        'flow_prev5': flowPrev5,
        'flow_to_mcap': flowToMcap,
      },
    );
  }

  var pool = 'watch';
  if (flowToMcap >= cfg.focusFlowToMcap) {
    pool = 'focus';
    if (cfg.focusRequireVolBand &&
        !(cfg.focusVolMin <= volRatio && volRatio <= cfg.focusVolMax)) {
      pool = 'watch';
    }
    if (cfg.focusRequireFlowAccel && flowNear5 < flowPrev5) {
      pool = 'watch';
    }
  }

  var score = (flowToMcap / cfg.focusFlowToMcap * 70.0).clamp(0, 100).toDouble();
  if (volRatio >= 1.2 && volRatio <= 1.8) score += 15;
  if (flowNear5 >= flowPrev5) score += 10;
  if (pool == 'focus') score += 5;
  if (score > 100) score = 100;

  final closePx = sig.close > 0 ? double.parse(sig.close.toStringAsFixed(4)) : null;
  return LimitupEval(
    ok: true,
    pool: pool,
    reason: 'ok',
    code: code.padLeft(6, '0'),
    name: name,
    signalDate: sig.date,
    marketCapYi: double.parse(marketCapYi.toStringAsFixed(2)),
    signalChg: double.parse(sig.changePct.toStringAsFixed(2)),
    signalClose: closePx,
    limitPrice: pullbackLimitPrice(sig.close > 0 ? sig.close : null, cfg: cfg),
    flowSum10: double.parse(flowSum.toStringAsFixed(2)),
    flowNear5: double.parse(flowNear5.toStringAsFixed(2)),
    flowPrev5: double.parse(flowPrev5.toStringAsFixed(2)),
    flowToMcap: double.parse(flowToMcap.toStringAsFixed(6)),
    volMaRatio: double.parse(volRatio.toStringAsFixed(3)),
    upDays: upDays,
    entryMode: cfg.entryMode,
    entryHint: entryHint,
    targetRet: cfg.targetRet,
    floorRet: cfg.floorRet,
    score: double.parse(score.toStringAsFixed(2)),
  );
}
