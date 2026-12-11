import "../mail/mail_parser.dart" show MailPick, mailBadgePriority;
import "short_term.dart";

/// 资金流一日：明盘≈主力，暗盘近似≈超大单（机构大单），可选大宗。
class FlowDay {
  const FlowDay({
    required this.date,
    required this.mainNet,
    required this.superNet,
    required this.bigNet,
    this.changePct,
  });

  final DateTime date;
  final double mainNet;
  final double superNet;
  final double bigNet;
  final double? changePct;
}

class EliteFeatures {
  const EliteFeatures({
    required this.code,
    required this.ret5,
    required this.ret20,
    required this.maxDayGain10,
    required this.mainNet5,
    required this.superNet5,
    required this.blockNet20,
    required this.volRatio,
    required this.pos60,
    required this.maAligned,
    required this.closeAboveMa20,
  });

  final String code;
  final double? ret5;
  final double? ret20;
  final double? maxDayGain10;
  final double mainNet5;
  final double superNet5;
  final double blockNet20;
  final double? volRatio;
  final double? pos60;
  final bool maAligned;
  final bool closeAboveMa20;
}

class EliteVerdict {
  const EliteVerdict({
    required this.pick,
    required this.passed,
    required this.score,
    required this.reasons,
    required this.features,
  });

  final MailPick pick;
  final bool passed;
  final double score;
  final List<String> reasons;
  final EliteFeatures features;
}

const elitePickLimit = 20;

/// 从邮件大名单里优中选优，硬条件不达标直接淘汰，再按分取前 [limit] 只。
List<EliteVerdict> selectElitePicks({
  required List<MailPick> picks,
  required Map<String, List<DayBar>> barsByCode,
  required Map<String, List<FlowDay>> flowsByCode,
  required Map<String, double> blockNetByCode,
  int limit = elitePickLimit,
}) {
  final verdicts = <EliteVerdict>[];
  for (final pick in picks) {
    final bars = barsByCode[pick.code] ?? const <DayBar>[];
    final flows = flowsByCode[pick.code] ?? const <FlowDay>[];
    final features = buildEliteFeatures(
      code: pick.code,
      bars: bars,
      flows: flows,
      blockNet20: blockNetByCode[pick.code] ?? 0,
    );
    verdicts.add(scoreElitePick(pick: pick, features: features));
  }

  final passed = [for (final item in verdicts) if (item.passed) item];
  passed.sort((a, b) {
    final byScore = b.score.compareTo(a.score);
    if (byScore != 0) return byScore;
    return mailBadgePriority(b.pick.badge).compareTo(mailBadgePriority(a.pick.badge));
  });
  if (passed.length <= limit) return passed;
  return passed.take(limit).toList();
}

EliteFeatures buildEliteFeatures({
  required String code,
  required List<DayBar> bars,
  required List<FlowDay> flows,
  double blockNet20 = 0,
}) {
  final ordered = [...bars]..sort((a, b) => a.date.compareTo(b.date));
  final flowOrdered = [...flows]..sort((a, b) => a.date.compareTo(b.date));

  double? retN(int n) {
    if (ordered.length <= n) return null;
    final now = ordered.last.close;
    final then = ordered[ordered.length - 1 - n].close;
    if (then == 0) return null;
    return (now - then) / then * 100;
  }

  double? maxDayGain(int n) {
    if (ordered.length < 2) return null;
    final start = ordered.length - n < 1 ? 1 : ordered.length - n;
    var best = double.negativeInfinity;
    for (var i = start; i < ordered.length; i++) {
      final prev = ordered[i - 1].close;
      if (prev <= 0) continue;
      final gain = (ordered[i].close - prev) / prev * 100;
      if (gain > best) best = gain;
    }
    return best.isFinite ? best : null;
  }

  double sumFlow(List<FlowDay> list, int n, double Function(FlowDay) pick) {
    if (list.isEmpty) return 0;
    final slice = list.length <= n ? list : list.sublist(list.length - n);
    return slice.fold<double>(0, (sum, day) => sum + pick(day));
  }

  double? volRatio() {
    if (ordered.length < 21) return null;
    final last = ordered.last.volume;
    final avg = ordered
            .sublist(ordered.length - 21, ordered.length - 1)
            .map((item) => item.volume)
            .fold<double>(0, (a, b) => a + b) /
        20;
    if (avg <= 0) return null;
    return last / avg;
  }

  double? pos60() {
    if (ordered.isEmpty) return null;
    final slice = ordered.length <= 60 ? ordered : ordered.sublist(ordered.length - 60);
    final high = slice.map((item) => item.high).reduce((a, b) => a > b ? a : b);
    final low = slice.map((item) => item.low).reduce((a, b) => a < b ? a : b);
    if (high == low) return null;
    return (ordered.last.close - low) / (high - low) * 100;
  }

  double? ma(int n) {
    if (ordered.length < n) return null;
    final slice = ordered.sublist(ordered.length - n);
    return slice.map((item) => item.close).reduce((a, b) => a + b) / n;
  }

  final ma5 = ma(5);
  final ma20 = ma(20);
  final lastClose = ordered.isEmpty ? null : ordered.last.close;
  final aligned = ma5 != null && ma20 != null && lastClose != null && lastClose > ma5 && ma5 > ma20;
  final above20 = ma20 != null && lastClose != null && lastClose > ma20;

  return EliteFeatures(
    code: code,
    ret5: retN(5),
    ret20: retN(20),
    maxDayGain10: maxDayGain(10),
    mainNet5: sumFlow(flowOrdered, 5, (day) => day.mainNet),
    superNet5: sumFlow(flowOrdered, 5, (day) => day.superNet),
    blockNet20: blockNet20,
    volRatio: volRatio(),
    pos60: pos60(),
    maAligned: aligned,
    closeAboveMa20: above20,
  );
}

EliteVerdict scoreElitePick({
  required MailPick pick,
  required EliteFeatures features,
}) {
  final reasons = <String>[];
  final fails = <String>[];

  final maxGain = features.maxDayGain10;
  if (maxGain == null) {
    fails.add("近10日涨跌样本不足");
  } else if (maxGain < 4) {
    fails.add("近10日没有单日涨超4%（最大 ${maxGain.toStringAsFixed(1)}%）");
  } else {
    reasons.add("近10日最大单日涨幅 ${maxGain.toStringAsFixed(1)}%");
  }

  if (features.mainNet5 <= 0) {
    fails.add("近5日明盘主力净流入未转正");
  } else {
    reasons.add("近5日主力净流入 ${_money(features.mainNet5)}");
  }

  // 暗盘：优先大宗；没有大宗数据时用超大单净流入近似。
  final darkNet = features.blockNet20 != 0 ? features.blockNet20 : features.superNet5;
  final darkLabel = features.blockNet20 != 0 ? "大宗净买" : "超大单净流入";
  if (darkNet <= 0) {
    fails.add("近段暗盘（$darkLabel）未净流入");
  } else {
    reasons.add("暗盘$darkLabel ${_money(darkNet)}");
  }

  final ret20 = features.ret20;
  if (ret20 == null) {
    fails.add("近一个月涨跌算不出");
  } else if (ret20 < 0) {
    fails.add("近20日累计仍为负（${ret20.toStringAsFixed(1)}%），一个月走强证据不足");
  } else {
    reasons.add("近20日累计 +${ret20.toStringAsFixed(1)}%");
  }

  if (!features.closeAboveMa20) {
    fails.add("收盘未站上20日线");
  } else {
    reasons.add(features.maAligned ? "均线多头排列" : "站上20日线");
  }

  var score = mailBadgePriority(pick.badge).toDouble();
  if (pick.badge == "可以买一半") score += 25;
  if (pick.badge == "纯右侧") score += 8;
  if (pick.badge == "短线右侧") score += 6;

  if (ret20 != null) score += ret20.clamp(-5, 25);
  if (features.ret5 != null) score += features.ret5!.clamp(-5, 12);
  if (maxGain != null) score += (maxGain - 4).clamp(0, 12);

  // 资金流：按亿元量级给分，避免超大票垄断。
  score += (features.mainNet5 / 1e8).clamp(-5, 18);
  score += (darkNet / 1e8).clamp(-5, 12);

  if (features.volRatio != null) {
    if (features.volRatio! >= 1.4) {
      score += 6;
      reasons.add("量比 ${features.volRatio!.toStringAsFixed(1)}");
    } else if (features.volRatio! < 0.7) {
      score -= 3;
    }
  }

  if (features.maAligned) score += 8;
  if (features.closeAboveMa20) score += 4;

  final pos = features.pos60;
  if (pos != null) {
    if (pos >= 92) {
      score -= 10;
      reasons.add("已近60日高位（${pos.toStringAsFixed(0)}%），追高扣分");
    } else if (pos >= 80) {
      score -= 4;
    } else if (pos <= 35) {
      score += 5;
      reasons.add("60日位置偏低（${pos.toStringAsFixed(0)}%）");
    }
  }

  final passed = fails.isEmpty;
  return EliteVerdict(
    pick: pick,
    passed: passed,
    score: passed ? score : score - 1000,
    reasons: passed ? reasons : fails,
    features: features,
  );
}

String eliteSummary(List<EliteVerdict> kept, {required int fromCount}) {
  final counts = <String, int>{};
  for (final item in kept) {
    counts.update(item.pick.badge, (value) => value + 1, ifAbsent: () => 1);
  }
  final breakdown = [
    for (final key in ["可以买一半", "纯右侧", "短线右侧", "即将金叉", "本月刚金叉"])
      if ((counts[key] ?? 0) > 0) "$key ${counts[key]}",
  ].join("，");
  final detail = breakdown.isEmpty ? "" : "（$breakdown）";
  return "从 $fromCount 只优中选优留下 ${kept.length} 只$detail";
}

String _money(double yuan) {
  final yi = yuan / 1e8;
  if (yi.abs() >= 1) return "${yi.toStringAsFixed(2)}亿";
  final wan = yuan / 1e4;
  return "${wan.toStringAsFixed(0)}万";
}
