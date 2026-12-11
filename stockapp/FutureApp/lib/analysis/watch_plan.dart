import "framework.dart";
import "short_term.dart";

/// 自选观察：相对加入价的收益率，以及短线进场 / 止盈 / 止损参考。
class WatchPlan {
  const WatchPlan({
    required this.since,
    required this.refPrice,
    required this.lastPrice,
    required this.pricedAt,
    required this.returnPct,
    required this.entryHint,
    required this.takeProfit,
    required this.stopLoss,
    required this.action,
    required this.actionTone,
    required this.entryNote,
    required this.takeProfitNote,
    required this.stopLossNote,
    required this.shortTitle,
    this.buyPrice,
  });

  final DateTime since;
  final double refPrice;
  final double lastPrice;
  final DateTime pricedAt;
  final double returnPct;
  final double entryHint;
  final double takeProfit;
  final double stopLoss;
  final String action;
  final LayerStatus actionTone;
  final String entryNote;
  final String takeProfitNote;
  final String stopLossNote;
  final String shortTitle;
  final double? buyPrice;

  double get costBasis => buyPrice ?? refPrice;

  double get pnlPct => costBasis == 0 ? 0 : (lastPrice - costBasis) / costBasis * 100;

  String get returnLabel {
    final sign = returnPct >= 0 ? "+" : "";
    return "自选后 $sign${returnPct.toStringAsFixed(1)}%";
  }

  String get pnlLabel {
    if (buyPrice == null) return returnLabel;
    final sign = pnlPct >= 0 ? "+" : "";
    return "相对买入 $sign${pnlPct.toStringAsFixed(1)}%";
  }

  Map<String, Object?> toJson() => {
    "since": since.toIso8601String(),
    "refPrice": refPrice,
    "lastPrice": lastPrice,
    "pricedAt": pricedAt.toIso8601String(),
    "returnPct": returnPct,
    "entryHint": entryHint,
    "takeProfit": takeProfit,
    "stopLoss": stopLoss,
    "action": action,
    "actionTone": actionTone.name,
    "entryNote": entryNote,
    "takeProfitNote": takeProfitNote,
    "stopLossNote": stopLossNote,
    "shortTitle": shortTitle,
    "buyPrice": buyPrice,
  };

  factory WatchPlan.fromJson(Map<String, Object?> json) => WatchPlan(
    since: DateTime.tryParse(json["since"] as String? ?? "") ?? DateTime.now(),
    refPrice: (json["refPrice"] as num?)?.toDouble() ?? 0,
    lastPrice: (json["lastPrice"] as num?)?.toDouble() ?? 0,
    pricedAt:
        DateTime.tryParse(json["pricedAt"] as String? ?? "") ?? DateTime.now(),
    returnPct: (json["returnPct"] as num?)?.toDouble() ?? 0,
    entryHint: (json["entryHint"] as num?)?.toDouble() ?? 0,
    takeProfit: (json["takeProfit"] as num?)?.toDouble() ?? 0,
    stopLoss: (json["stopLoss"] as num?)?.toDouble() ?? 0,
    action: json["action"] as String? ?? "",
    actionTone: LayerStatus.values.byName(
      json["actionTone"] as String? ?? "unknown",
    ),
    entryNote: json["entryNote"] as String? ?? "",
    takeProfitNote: json["takeProfitNote"] as String? ?? "",
    stopLossNote: json["stopLossNote"] as String? ?? "",
    shortTitle: json["shortTitle"] as String? ?? "",
    buyPrice: (json["buyPrice"] as num?)?.toDouble(),
  );

  WatchPlan copyWith({double? buyPrice}) => WatchPlan(
    since: since,
    refPrice: refPrice,
    lastPrice: lastPrice,
    pricedAt: pricedAt,
    returnPct: returnPct,
    entryHint: entryHint,
    takeProfit: takeProfit,
    stopLoss: stopLoss,
    action: action,
    actionTone: actionTone,
    entryNote: entryNote,
    takeProfitNote: takeProfitNote,
    stopLossNote: stopLossNote,
    shortTitle: shortTitle,
    buyPrice: buyPrice ?? this.buyPrice,
  );
}

WatchPlan buildWatchPlan({
  required List<DayBar> bars,
  required DateTime since,
  required double refPrice,
  double? buyPrice,
  String? mailBadge,
}) {
  final short = analyzeShortTerm(bars, mailBadge: mailBadge);
  if (bars.length < 5) {
    final last = bars.isEmpty ? refPrice : bars.last.close;
    final ret = refPrice == 0 ? 0.0 : (last - refPrice) / refPrice * 100;
    return WatchPlan(
      since: since,
      refPrice: refPrice,
      lastPrice: last,
      pricedAt: DateTime.now(),
      returnPct: ret,
      entryHint: refPrice,
      takeProfit: refPrice * 1.12,
      stopLoss: refPrice * 0.925,
      action: "行情不够，先记下观察价",
      actionTone: LayerStatus.unknown,
      entryNote: "日线样本少，进场位暂用观察价。",
      takeProfitNote: "先按观察价上浮约 12% 作为短线止盈参考。",
      stopLossNote: "先按观察价下浮 7.5% 作为防守线（对齐质量线口径）。",
      shortTitle: short.title,
      buyPrice: buyPrice,
    );
  }

  final ordered = [...bars]..sort((a, b) => a.date.compareTo(b.date));
  final last = ordered.last;
  final ma5 = _ma(ordered, 5);
  final ma20 = _ma(ordered, 20);
  final low10 = _rangeLow(ordered, 10);
  final high60 = _rangeHigh(ordered, 60);
  final cost = buyPrice ?? refPrice;
  final ret = refPrice == 0 ? 0.0 : (last.close - refPrice) / refPrice * 100;

  // 进场：偏弱等回踩 MA5/近低；偏强可接近现价，但仍提示别追高。
  late final double entry;
  late final String entryNote;
  if (short.status == LayerStatus.fail) {
    entry = _minNonNull([ma5, low10, last.close * 0.98]) ?? last.close * 0.98;
    entryNote =
        "短线偏弱，更合适的试探位在 ${entry.toStringAsFixed(2)} 附近（回踩均线/近低），不要抢反弹。";
  } else if (short.status == LayerStatus.pass) {
    entry = ma5 != null && ma5 < last.close ? ma5 : last.close;
    entryNote = ma5 != null && ma5 < last.close
        ? "短线偏强，优先等回踩 5 日线 ${ma5.toStringAsFixed(2)}；现价追的性价比一般。"
        : "短线偏强，可按现价 ${last.close.toStringAsFixed(2)} 小仓试，仍控制仓位。";
  } else {
    entry = ma5 ?? last.close * 0.99;
    entryNote =
        "短线震荡，等靠近 ${entry.toStringAsFixed(2)} 再考虑，比追在区间上沿更稳。";
  }

  // 止损：成本×0.925 与 MA20/近10日低 取更紧的防守，但不要比现价还高。
  final softStop = cost * 0.925;
  final structureStop = _minNonNull([ma20, low10]) ?? softStop;
  var stop = structureStop < softStop ? softStop : structureStop;
  if (stop >= last.close) stop = last.close * 0.97;
  final stopNote =
      "短线止损参考 ${stop.toStringAsFixed(2)}（质量线约 ${softStop.toStringAsFixed(2)}，结构位看均线/近低）。跌破就先减仓，不扛。";

  // 止盈：成本+12%，或靠近 60 日高位前留一点余地。
  final stretch = cost * 1.12;
  final ceiling = high60 * 0.98;
  final take = stretch < ceiling ? stretch : ceiling;
  final takeNote = take < stretch
      ? "上方靠近近 60 日高位，短线止盈先看 ${take.toStringAsFixed(2)}，别幻想一口气翻倍。"
      : "短线止盈参考 ${take.toStringAsFixed(2)}（约合观察/买入成本 +12%）。到了先减一半，剩下让利润跑。";

  final action = _action(
    last: last.close,
    entry: entry,
    take: take,
    stop: stop,
    short: short,
    mailBadge: mailBadge,
  );

  return WatchPlan(
    since: since,
    refPrice: refPrice,
    lastPrice: last.close,
    pricedAt: DateTime.now(),
    returnPct: ret,
    entryHint: entry,
    takeProfit: take,
    stopLoss: stop,
    action: action.$1,
    actionTone: action.$2,
    entryNote: entryNote,
    takeProfitNote: takeNote,
    stopLossNote: stopNote,
    shortTitle: short.title,
    buyPrice: buyPrice,
  );
}

(String, LayerStatus) _action({
  required double last,
  required double entry,
  required double take,
  required double stop,
  required ShortTermView short,
  required String? mailBadge,
}) {
  if (last <= stop) {
    return ("已靠近/跌破止损区，先减仓防守", LayerStatus.fail);
  }
  if (last >= take) {
    return ("已进入止盈区，先兑现一部分利润", LayerStatus.pass);
  }
  final nearEntry = (last - entry).abs() / entry <= 0.015;
  if (nearEntry && short.status != LayerStatus.fail) {
    final mail = mailBadge == "可以买一半" ? "邮件也给了买一半参考，" : "";
    return ("$mail现价靠近进场参考，可小仓试探", LayerStatus.pass);
  }
  if (short.status == LayerStatus.fail) {
    return ("短线偏弱，继续观察，等待回踩进场位", LayerStatus.warn);
  }
  if (last > entry * 1.03) {
    return ("已高于进场参考，追价性价比一般，等回踩", LayerStatus.warn);
  }
  return ("持续观察中，盯进场 ${entry.toStringAsFixed(2)} / 止盈 ${take.toStringAsFixed(2)} / 止损 ${stop.toStringAsFixed(2)}", LayerStatus.warn);
}

double? _ma(List<DayBar> bars, int n) {
  if (bars.length < n) return null;
  final slice = bars.sublist(bars.length - n);
  return slice.map((item) => item.close).reduce((a, b) => a + b) / n;
}

double _rangeHigh(List<DayBar> bars, int n) {
  final slice = bars.length <= n ? bars : bars.sublist(bars.length - n);
  return slice.map((item) => item.high).reduce((a, b) => a > b ? a : b);
}

double _rangeLow(List<DayBar> bars, int n) {
  final slice = bars.length <= n ? bars : bars.sublist(bars.length - n);
  return slice.map((item) => item.low).reduce((a, b) => a < b ? a : b);
}

double? _minNonNull(List<double?> values) {
  double? best;
  for (final value in values) {
    if (value == null) continue;
    if (best == null || value < best) best = value;
  }
  return best;
}
