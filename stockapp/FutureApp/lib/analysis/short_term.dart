import "framework.dart";

class DayBar {
  const DayBar({
    required this.date,
    required this.open,
    required this.high,
    required this.low,
    required this.close,
    required this.volume,
  });

  final DateTime date;
  final double open;
  final double high;
  final double low;
  final double close;
  final double volume;
}

class ShortTermView {
  const ShortTermView({
    required this.status,
    required this.title,
    required this.verdict,
    required this.lines,
    required this.nextStep,
  });

  final LayerStatus status;
  final String title;
  final String verdict;
  final List<String> lines;
  final String nextStep;

  Map<String, Object?> toJson() => {
    "status": status.name,
    "title": title,
    "verdict": verdict,
    "lines": lines,
    "nextStep": nextStep,
  };

  factory ShortTermView.fromJson(Map<String, Object?> json) => ShortTermView(
    status: LayerStatus.values.byName(json["status"] as String? ?? "unknown"),
    title: json["title"] as String? ?? "",
    verdict: json["verdict"] as String? ?? "",
    lines: [
      for (final item in (json["lines"] as List? ?? const [])) item.toString(),
    ],
    nextStep: json["nextStep"] as String? ?? "",
  );
}

ShortTermView analyzeShortTerm(List<DayBar> bars, {String? mailBadge}) {
  if (bars.length < 20) {
    return const ShortTermView(
      status: LayerStatus.unknown,
      title: "短线数据不够",
      verdict: "日线样本不足，这轮先不谈短线强弱。",
      lines: ["至少需要约 20 根日线，才能看均线和近段涨跌。"],
      nextStep: "先把基本面看完；短线等行情数据齐了再补。",
    );
  }

  final ordered = [...bars]..sort((a, b) => a.date.compareTo(b.date));
  final last = ordered.last;
  final prev = ordered[ordered.length - 2];
  final ma5 = _ma(ordered, 5);
  final ma20 = _ma(ordered, 20);
  final ret5 = _return(ordered, 5);
  final ret20 = _return(ordered, 20);
  final volAvg = _avgVolume(ordered, 20);
  final high60 = _rangeHigh(ordered, 60);
  final low60 = _rangeLow(ordered, 60);
  final pos60 = high60 == low60
      ? null
      : (last.close - low60) / (high60 - low60) * 100;

  var score = 0;
  final reasons = <String>[];

  if (ma5 != null && ma20 != null) {
    if (last.close > ma5 && ma5 > ma20) {
      score += 2;
      reasons.add("收盘站上 5 日和 20 日均线，短线结构偏顺。");
    } else if (last.close < ma5 && ma5 < ma20) {
      score -= 2;
      reasons.add("收盘掉到 5 日和 20 日均线下面，短线偏弱。");
    } else {
      reasons.add("股价在均线附近来回，短线更像震荡。");
    }
  }

  if (ret5 != null) {
    if (ret5 >= 5) {
      score += 1;
      reasons.add("近 5 个交易日涨了 ${ret5.toStringAsFixed(1)}%，动能偏强。");
    } else if (ret5 <= -5) {
      score -= 1;
      reasons.add("近 5 个交易日跌了 ${ret5.abs().toStringAsFixed(1)}%，短线在泄压。");
    } else {
      reasons.add("近 5 日涨跌不大（${ret5.toStringAsFixed(1)}%），还在消化。");
    }
  }

  if (ret20 != null) {
    reasons.add("近 20 日累计 ${ret20 >= 0 ? "涨" : "跌"} ${ret20.abs().toStringAsFixed(1)}%。");
  }

  if (volAvg != null && volAvg > 0) {
    final ratio = last.volume / volAvg;
    if (ratio >= 1.5 && last.close >= prev.close) {
      score += 1;
      reasons.add("今天量能大约是近 20 日均量的 ${ratio.toStringAsFixed(1)} 倍，而且收红，有资金愿意跟。");
    } else if (ratio >= 1.5 && last.close < prev.close) {
      score -= 1;
      reasons.add("放量下跌，短线要小心抛压。");
    } else {
      reasons.add("量能大致正常，没有特别夸张的放量或缩量。");
    }
  }

  if (pos60 != null) {
    if (pos60 >= 80) {
      score -= 1;
      reasons.add("已经靠近近 60 日高位（约 ${pos60.toStringAsFixed(0)}% 分位），追高空间有限。");
    } else if (pos60 <= 25) {
      score += 1;
      reasons.add("还在近 60 日偏低位置（约 ${pos60.toStringAsFixed(0)}% 分位），短线位置不贵。");
    } else {
      reasons.add("在近 60 日区间中部附近（约 ${pos60.toStringAsFixed(0)}% 分位）。");
    }
  }

  final status = score >= 2
      ? LayerStatus.pass
      : score <= -2
      ? LayerStatus.fail
      : LayerStatus.warn;

  final title = switch (status) {
    LayerStatus.pass => "短线偏强",
    LayerStatus.fail => "短线偏弱",
    LayerStatus.warn => "短线震荡",
    LayerStatus.unknown => "短线不明",
  };

  final verdict = switch (status) {
    LayerStatus.pass => "短线动量和位置都不错，但短线强弱不等于该买。",
    LayerStatus.fail => "短线偏弱，即使基本面还过得去，也先别急着追。",
    LayerStatus.warn => "短线没有一边倒，更适合观察，不适合凭感觉下重手。",
    LayerStatus.unknown => "短线还看不清。",
  };

  final next = _shortNext(status, mailBadge);
  return ShortTermView(
    status: status,
    title: title,
    verdict: verdict,
    lines: [
      "最新收盘 ${last.close.toStringAsFixed(2)} 元",
      if (ma5 != null) "5 日均线 ${ma5.toStringAsFixed(2)}",
      if (ma20 != null) "20 日均线 ${ma20.toStringAsFixed(2)}",
      ...reasons,
    ],
    nextStep: next,
  );
}

String _shortNext(LayerStatus status, String? mailBadge) {
  final badge = mailBadge ?? "";
  if (badge == "可以买一半") {
    if (status == LayerStatus.fail) {
      return "邮件说可以买一半，但短线偏弱。更稳妥的做法是先观察回踩，不追当天情绪。";
    }
    if (status == LayerStatus.pass) {
      return "邮件给了买一半的参考，短线也不差。仍只按计划仓位试，不要一次性买满。";
    }
    return "邮件给了买一半的参考，短线一般。可以等更清楚的回踩或放量确认，再决定要不要动手。";
  }
  if (badge == "即将金叉" || badge == "先观察") {
    return "这还是观察名单，不是买点。短线再好看，也先放到自选里盯着。";
  }
  if (badge == "先别买") {
    return "邮件已经说先别买。短线再强也不要抢跑，等开盘价或分位确认。";
  }
  if (status == LayerStatus.fail) return "短线偏弱，优先防守，不适合加仓。";
  if (status == LayerStatus.pass) return "短线有点气，但仍要以你自己的仓位和风险承受为准。";
  return "短线没有明确方向，继续观察比急着动手更合适。";
}

double? _ma(List<DayBar> bars, int n) {
  if (bars.length < n) return null;
  final slice = bars.sublist(bars.length - n);
  return slice.map((item) => item.close).reduce((a, b) => a + b) / n;
}

double? _return(List<DayBar> bars, int n) {
  if (bars.length <= n) return null;
  final now = bars.last.close;
  final then = bars[bars.length - 1 - n].close;
  if (then == 0) return null;
  return (now - then) / then * 100;
}

double? _avgVolume(List<DayBar> bars, int n) {
  if (bars.length < n) return null;
  final slice = bars.sublist(bars.length - n);
  return slice.map((item) => item.volume).reduce((a, b) => a + b) / n;
}

double _rangeHigh(List<DayBar> bars, int n) {
  final slice = bars.length <= n ? bars : bars.sublist(bars.length - n);
  return slice.map((item) => item.high).reduce((a, b) => a > b ? a : b);
}

double _rangeLow(List<DayBar> bars, int n) {
  final slice = bars.length <= n ? bars : bars.sublist(bars.length - n);
  return slice.map((item) => item.low).reduce((a, b) => a < b ? a : b);
}
