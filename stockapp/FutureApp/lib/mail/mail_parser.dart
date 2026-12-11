// 从 stockserver「每日推荐」邮件里抽出 A 股、行业 ETF、高增前夜个股。
// 机器块：STOCKAPP_PICKS / STOCKAPP_ETF / STOCKAPP_EARLY。

const stockserverBadges = [
  "可以买一半",
  "可以补仓",
  "考虑卖出",
  "到期卖出",
  "先别买",
  "即将金叉",
  "先观察",
  "纯右侧",
  "短线右侧",
  "主力大涨",
  "本月刚金叉",
  "待开盘确认",
  "高增前夜",
  "信号共振",
];

const ignoredSubjects = ["这轮暂停", "测试：", "A形态·推送测试"];

final _stockPattern = RegExp(
  r"([\u4e00-\u9fa5A-Za-z0-9·]{1,16})[（(](\d{6})[）)]",
);

final _sectionMarkerPattern = RegExp(
  r"(可以买一半|可以补仓|考虑卖出|到期卖出|先别买|即将金叉|先观察|纯右侧|短线右侧|主力大涨|本月刚金叉|待开盘确认)\s*[：:]",
);

final _picksBlockPattern = RegExp(
  r"STOCKAPP_PICKS\s+v1\s*([\s\S]*?)\s*END_STOCKAPP_PICKS",
  caseSensitive: false,
);

final _etfBlockPattern = RegExp(
  r"STOCKAPP_ETF\s+v1\s*([\s\S]*?)\s*END_STOCKAPP_ETF",
  caseSensitive: false,
);

final _earlyBlockPattern = RegExp(
  r"STOCKAPP_EARLY\s+v1\s*([\s\S]*?)\s*END_STOCKAPP_EARLY",
  caseSensitive: false,
);

final _valueBlockPattern = RegExp(
  r"STOCKAPP_VALUE\s+v1\s*([\s\S]*?)\s*END_STOCKAPP_VALUE",
  caseSensitive: false,
);

final _picksLinePattern = RegExp(r"^(\d{6})\|(.+)$");

final _picksSectionPattern = RegExp(
  r"^(可以买一半|可以补仓|考虑卖出|到期卖出|先别买|即将金叉|先观察|纯右侧|短线右侧|主力大涨|本月刚金叉|待开盘确认)\s*:\s*\d+\s*$",
);

class MailPick {
  const MailPick({
    required this.code,
    required this.name,
    required this.badge,
    required this.subject,
    required this.snippet,
    this.sentAt,
    this.messageId,
    this.theme,
    this.earlyStage,
    this.earlySignal,
    this.industryName,
    this.industrySignal,
    this.tags = const [],
    this.resonance = false,
  });

  final String code;
  final String name;
  final String badge;
  final String subject;
  final String snippet;
  final DateTime? sentAt;
  final String? messageId;
  final String? theme;
  final String? earlyStage;
  final String? earlySignal;
  final String? industryName;
  final String? industrySignal;
  final List<String> tags;
  final bool resonance;

  String get key => messageId ?? "$subject|$code|$badge";

  MailPick copyWith({
    String? badge,
    String? snippet,
    String? theme,
    String? earlyStage,
    String? earlySignal,
    String? industryName,
    String? industrySignal,
    List<String>? tags,
    bool? resonance,
  }) =>
      MailPick(
        code: code,
        name: name,
        badge: badge ?? this.badge,
        subject: subject,
        snippet: snippet ?? this.snippet,
        sentAt: sentAt,
        messageId: messageId,
        theme: theme ?? this.theme,
        earlyStage: earlyStage ?? this.earlyStage,
        earlySignal: earlySignal ?? this.earlySignal,
        industryName: industryName ?? this.industryName,
        industrySignal: industrySignal ?? this.industrySignal,
        tags: tags ?? this.tags,
        resonance: resonance ?? this.resonance,
      );
}

class EtfBoardRow {
  const EtfBoardRow({
    required this.board,
    required this.name,
    required this.group,
    required this.etf,
    required this.priceState,
    required this.earnState,
    required this.signal,
    this.pe,
    this.ret4w,
    this.ret13w,
    this.ret26w,
  });

  final String board;
  final String name;
  final String group;
  final String etf;
  final String priceState;
  final String earnState;
  final String signal;
  final double? pe;
  final double? ret4w;
  final double? ret13w;
  final double? ret26w;

  bool get hasEtf => etf.trim().isNotEmpty;

  Map<String, Object?> toJson() => {
        "board": board,
        "name": name,
        "group": group,
        "etf": etf,
        "priceState": priceState,
        "earnState": earnState,
        "signal": signal,
        "pe": pe,
        "ret4w": ret4w,
        "ret13w": ret13w,
        "ret26w": ret26w,
      };

  factory EtfBoardRow.fromJson(Map<String, Object?> json) => EtfBoardRow(
        board: json["board"] as String? ?? "",
        name: json["name"] as String? ?? "",
        group: json["group"] as String? ?? "",
        etf: json["etf"] as String? ?? "",
        priceState: json["priceState"] as String? ?? "",
        earnState: json["earnState"] as String? ?? "",
        signal: json["signal"] as String? ?? "",
        pe: (json["pe"] as num?)?.toDouble(),
        ret4w: (json["ret4w"] as num?)?.toDouble(),
        ret13w: (json["ret13w"] as num?)?.toDouble(),
        ret26w: (json["ret26w"] as num?)?.toDouble(),
      );
}

class EarlyThemeRow {
  const EarlyThemeRow({
    required this.theme,
    required this.role,
    required this.code,
    required this.name,
    required this.stage,
    required this.signal,
    required this.priceState,
    this.revLatest,
    this.incomeYi,
    this.ret4w,
    this.ret13w,
    this.note = "",
  });

  final String theme;
  final String role;
  final String code;
  final String name;
  final String stage;
  final String signal;
  final String priceState;
  final double? revLatest;
  final double? incomeYi;
  final double? ret4w;
  final double? ret13w;
  final String note;

  bool get actionable =>
      const {"前夜", "拐点", "刚加速"}.contains(stage) ||
      const {"仍在前夜", "拐点可跟踪", "增速已起", "价格先行"}.contains(signal);

  Map<String, Object?> toJson() => {
        "theme": theme,
        "role": role,
        "code": code,
        "name": name,
        "stage": stage,
        "signal": signal,
        "priceState": priceState,
        "revLatest": revLatest,
        "incomeYi": incomeYi,
        "ret4w": ret4w,
        "ret13w": ret13w,
        "note": note,
      };

  factory EarlyThemeRow.fromJson(Map<String, Object?> json) => EarlyThemeRow(
        theme: json["theme"] as String? ?? "",
        role: json["role"] as String? ?? "",
        code: json["code"] as String? ?? "",
        name: json["name"] as String? ?? "",
        stage: json["stage"] as String? ?? "",
        signal: json["signal"] as String? ?? "",
        priceState: json["priceState"] as String? ?? "",
        revLatest: (json["revLatest"] as num?)?.toDouble(),
        incomeYi: (json["incomeYi"] as num?)?.toDouble(),
        ret4w: (json["ret4w"] as num?)?.toDouble(),
        ret13w: (json["ret13w"] as num?)?.toDouble(),
        note: json["note"] as String? ?? "",
      );
}

class ValueStockRow {
  const ValueStockRow({
    required this.rank,
    required this.code,
    required this.name,
    required this.industry,
    required this.years,
    required this.floor,
    required this.pe,
    required this.pePct,
    required this.pb,
    required this.pbPct,
    required this.peg,
    required this.spread,
    required this.klass,
    required this.revY,
    required this.profitY,
    this.note = "",
  });

  final int rank;
  final String code;
  final String name;
  final String industry;
  final int years;
  final double? floor;
  final double? pe;
  final double? pePct;
  final double? pb;
  final double? pbPct;
  final double? peg;
  final double? spread;
  final String klass;
  final double? revY;
  final double? profitY;
  final String note;

  bool get undervalued => klass == "偏低";

  Map<String, Object?> toJson() => {
        "rank": rank,
        "code": code,
        "name": name,
        "industry": industry,
        "years": years,
        "floor": floor,
        "pe": pe,
        "pePct": pePct,
        "pb": pb,
        "pbPct": pbPct,
        "peg": peg,
        "spread": spread,
        "klass": klass,
        "revY": revY,
        "profitY": profitY,
        "note": note,
      };

  factory ValueStockRow.fromJson(Map<String, Object?> json) => ValueStockRow(
        rank: (json["rank"] as num?)?.toInt() ?? 0,
        code: json["code"] as String? ?? "",
        name: json["name"] as String? ?? "",
        industry: json["industry"] as String? ?? "",
        years: (json["years"] as num?)?.toInt() ?? 0,
        floor: (json["floor"] as num?)?.toDouble(),
        pe: (json["pe"] as num?)?.toDouble(),
        pePct: (json["pePct"] as num?)?.toDouble(),
        pb: (json["pb"] as num?)?.toDouble(),
        pbPct: (json["pbPct"] as num?)?.toDouble(),
        peg: (json["peg"] as num?)?.toDouble(),
        spread: (json["spread"] as num?)?.toDouble(),
        klass: json["klass"] as String? ?? "",
        revY: (json["revY"] as num?)?.toDouble(),
        profitY: (json["profitY"] as num?)?.toDouble(),
        note: json["note"] as String? ?? "",
      );
}

class MailDigest {
  const MailDigest({
    required this.picks,
    this.etfRows = const [],
    this.earlyRows = const [],
    this.valueRows = const [],
    this.subject = "",
    this.sentAt,
    this.messageId,
  });

  final List<MailPick> picks;
  final List<EtfBoardRow> etfRows;
  final List<EarlyThemeRow> earlyRows;
  final List<ValueStockRow> valueRows;
  final String subject;
  final DateTime? sentAt;
  final String? messageId;
}

bool looksLikeStockserverMail(String subject) {
  final text = subject.trim();
  if (text.isEmpty) return false;
  if (ignoredSubjects.any(text.startsWith)) return false;
  if (text == "每日推荐" || text.startsWith("每日推荐")) return true;
  if (stockserverBadges.any(text.startsWith)) return true;
  if (text.startsWith("每日报告")) return true;
  if (text.startsWith("A形态提醒")) return true;
  if (text.startsWith("A形态")) return true;
  if (text.contains("金叉")) return true;
  if (text.contains("形态扫描")) return true;
  return false;
}

List<MailPick> parseStockserverMail({
  required String subject,
  required String body,
  DateTime? sentAt,
  String? messageId,
}) {
  return parseMailDigest(
    subject: subject,
    body: body,
    sentAt: sentAt,
    messageId: messageId,
  ).picks;
}

MailDigest parseMailDigest({
  required String subject,
  required String body,
  DateTime? sentAt,
  String? messageId,
}) {
  final title = subject.trim();
  if (!looksLikeStockserverMail(title)) {
    return MailDigest(picks: const [], subject: title, sentAt: sentAt, messageId: messageId);
  }

  final plain = _plain(body);
  final picks = _parsePicksBlock(
    plain,
    subject: title,
    sentAt: sentAt,
    messageId: messageId,
  );
  final etfs = _parseEtfBlock(plain);
  final early = _parseEarlyBlock(plain);
  final values = _parseValueBlock(plain);

  if (picks.isEmpty && etfs.isEmpty && early.isEmpty && values.isEmpty) {
    return MailDigest(
      picks: _parseLegacyProse(
        title: title,
        plain: plain,
        sentAt: sentAt,
        messageId: messageId,
      ),
      subject: title,
      sentAt: sentAt,
      messageId: messageId,
    );
  }

  return MailDigest(
    picks: picks,
    etfRows: etfs,
    earlyRows: early,
    valueRows: values,
    subject: title,
    sentAt: sentAt,
    messageId: messageId,
  );
}

List<MailPick> _parsePicksBlock(
  String plain, {
  required String subject,
  DateTime? sentAt,
  String? messageId,
}) {
  final block = _picksBlockPattern.firstMatch(plain);
  if (block == null) return const [];

  final picks = <String, MailPick>{};
  String? badge;
  for (final raw in block.group(1)!.split(RegExp(r"\r?\n"))) {
    final line = raw.trim();
    if (line.isEmpty) continue;
    if (line.startsWith("date:") || line.startsWith("month:")) continue;
    if (line.startsWith("fields:")) continue;

    final section = _picksSectionPattern.firstMatch(line);
    if (section != null) {
      badge = section.group(1);
      continue;
    }

    final row = _picksLinePattern.firstMatch(line);
    if (row == null || badge == null) continue;
    final code = row.group(1)!;
    final name = row.group(2)!.trim();
    if (!_isAshare(code) || name.isEmpty) continue;

    final existing = picks[code];
    if (existing == null || mailBadgePriority(badge) > mailBadgePriority(existing.badge)) {
      picks[code] = MailPick(
        code: code,
        name: name,
        badge: badge,
        subject: subject,
        snippet: "$badge · $code|$name",
        sentAt: sentAt,
        messageId: messageId,
        tags: [badge],
      );
    }
  }
  return picks.values.toList();
}

List<EtfBoardRow> _parseEtfBlock(String plain) {
  final block = _etfBlockPattern.firstMatch(plain);
  if (block == null) return const [];
  final rows = <EtfBoardRow>[];
  for (final raw in block.group(1)!.split(RegExp(r"\r?\n"))) {
    final line = raw.trim();
    if (line.isEmpty || !line.contains("|")) continue;
    if (!line.startsWith("BK") && !line.startsWith("ETF")) continue;
    final parts = line.split("|");
    if (parts.length < 7) continue;
    rows.add(
      EtfBoardRow(
        board: parts[0],
        name: parts[1],
        group: parts[2],
        etf: parts[3],
        priceState: parts[4],
        earnState: parts[5],
        signal: parts[6],
        pe: _d(parts, 7),
        ret4w: _d(parts, 8),
        ret13w: _d(parts, 9),
        ret26w: _d(parts, 10),
      ),
    );
  }
  return rows;
}

List<EarlyThemeRow> _parseEarlyBlock(String plain) {
  final block = _earlyBlockPattern.firstMatch(plain);
  if (block == null) return const [];
  final rows = <EarlyThemeRow>[];
  for (final raw in block.group(1)!.split(RegExp(r"\r?\n"))) {
    final line = raw.trim();
    if (line.isEmpty || !line.contains("|")) continue;
    if (line.startsWith("fields:") ||
        line.startsWith("date:") ||
        line.startsWith("theme_summary:") ||
        line.startsWith("legend:") ||
        line.startsWith("stages:") ||
        line.startsWith("signals:") ||
        line.startsWith("rows:") ||
        line.startsWith("missing:") ||
        line.startsWith("unit:") ||
        line.startsWith("price_") ||
        line.startsWith("annual_") ||
        line.startsWith("latest_") ||
        line.startsWith("earnings_") ||
        line.startsWith("income_")) {
      continue;
    }
    final parts = line.split("|");
    if (parts.length < 7) continue;
    final code = parts[2].trim();
    if (!_isAshare(code)) continue;
    rows.add(
      EarlyThemeRow(
        theme: parts[0],
        role: parts[1],
        code: code,
        name: parts[3],
        stage: parts[4],
        signal: parts[5],
        priceState: parts[6],
        revLatest: _d(parts, 10),
        incomeYi: _d(parts, 11),
        ret4w: _d(parts, 12),
        ret13w: _d(parts, 13),
        note: parts.length > 16 ? parts.sublist(16).join("|") : "",
      ),
    );
  }
  return rows;
}

List<ValueStockRow> _parseValueBlock(String plain) {
  final block = _valueBlockPattern.firstMatch(plain);
  if (block == null) return const [];
  final rows = <ValueStockRow>[];
  for (final raw in block.group(1)!.split(RegExp(r"\r?\n"))) {
    final line = raw.trim();
    if (line.isEmpty || !line.contains("|")) continue;
    if (line.startsWith("fields:") ||
        line.startsWith("date:") ||
        line.startsWith("price_") ||
        line.startsWith("annual_") ||
        line.startsWith("universe:") ||
        line.startsWith("eligible:") ||
        line.startsWith("rows:") ||
        line.startsWith("buy_") ||
        line.startsWith("bond_") ||
        line.startsWith("pe_") ||
        line.startsWith("peg:") ||
        line.startsWith("spread:") ||
        line.startsWith("rank_") ||
        line.startsWith("class_") ||
        line.startsWith("growth_") ||
        line.startsWith("unit:") ||
        line.startsWith("legend:")) {
      continue;
    }
    final parts = line.split("|");
    if (parts.length < 13) continue;
    final rank = int.tryParse(parts[0].trim());
    final code = parts[1].trim();
    if (rank == null || !_isAshare(code)) continue;
    rows.add(
      ValueStockRow(
        rank: rank,
        code: code,
        name: parts[2].trim(),
        industry: parts[3].trim(),
        years: int.tryParse(parts[4].trim()) ?? 0,
        floor: _d(parts, 5),
        pe: _d(parts, 6),
        pePct: _d(parts, 7),
        pb: _d(parts, 8),
        pbPct: _d(parts, 9),
        peg: _d(parts, 10),
        spread: _d(parts, 11),
        klass: parts[12].trim(),
        revY: _d(parts, 13),
        profitY: _d(parts, 14),
        note: parts.length > 15 ? parts.sublist(15).join("|") : "",
      ),
    );
  }
  rows.sort((a, b) => a.rank.compareTo(b.rank));
  return rows;
}

List<MailPick> _parseLegacyProse({
  required String title,
  required String plain,
  DateTime? sentAt,
  String? messageId,
}) {
  final combined = "$title\n$plain";
  final subjectBadge = stockserverBadges.cast<String?>().firstWhere(
    (item) => title.startsWith(item!),
    orElse: () => null,
  );

  final picks = <String, MailPick>{};
  for (final match in _stockPattern.allMatches(combined)) {
    final code = match.group(2)!;
    if (!_isAshare(code)) continue;
    final name = match.group(1)!.trim();
    final badge = _badgeNear(combined, match.start, match.end) ??
        subjectBadge ??
        _badgeFromSubject(title) ??
        "先观察";
    final existing = picks[code];
    if (existing == null || mailBadgePriority(badge) > mailBadgePriority(existing.badge)) {
      picks[code] = MailPick(
        code: code,
        name: name,
        badge: badge,
        subject: title,
        snippet: _snippet(plain, code),
        sentAt: sentAt,
        messageId: messageId,
        tags: [badge],
      );
    }
  }
  return picks.values.toList();
}

String? _badgeNear(String text, int start, int end) {
  final before = text.substring(0, start);
  final markers = <({int index, String badge})>[];
  for (final match in _sectionMarkerPattern.allMatches(before)) {
    markers.add((index: match.start, badge: match.group(1)!));
  }
  for (final phrase in const [
    (text: "三个条件都齐了", badge: "可以买一半"),
    (text: "分位不够", badge: "先别买"),
    (text: "月线已经抬头", badge: "即将金叉"),
    (text: "还没金叉", badge: "即将金叉"),
  ]) {
    var from = 0;
    while (true) {
      final index = before.indexOf(phrase.text, from);
      if (index < 0) break;
      markers.add((index: index, badge: phrase.badge));
      from = index + phrase.text.length;
    }
  }
  if (markers.isEmpty) {
    final around = text.substring(
      start - 40 < 0 ? 0 : start - 40,
      end + 40 > text.length ? text.length : end + 40,
    );
    if (around.contains("三个条件都齐了")) return "可以买一半";
    return null;
  }
  markers.sort((a, b) => a.index.compareTo(b.index));
  return markers.last.badge;
}

String? _badgeFromSubject(String title) {
  if (title.startsWith("即将金叉") || title.contains("已经抬头")) return "即将金叉";
  if (title.startsWith("近3个月金叉") || title.startsWith("近三个月金叉")) return "先观察";
  if (title.startsWith("每日推荐") ||
      title.startsWith("每日报告") ||
      title.startsWith("A形态提醒")) {
    return "先观察";
  }
  return null;
}

int mailBadgePriority(String badge) {
  const order = {
    "信号共振": 100,
    "可以买一半": 90,
    "可以补仓": 80,
    "考虑卖出": 70,
    "到期卖出": 60,
    "主力大涨": 50,
    "高增前夜": 48,
    "纯右侧": 45,
    "短线右侧": 42,
    "即将金叉": 40,
    "本月刚金叉": 35,
    "先观察": 30,
    "待开盘确认": 25,
    "先别买": 20,
  };
  return order[badge] ?? 0;
}

int etfSignalPriority(String signal) {
  const order = {
    "共振定投": 90,
    "价格先行": 70,
    "等价格企稳": 55,
    "观察": 30,
    "过热": 15,
    "走弱": 5,
  };
  return order[signal] ?? 0;
}

int earlySignalPriority(String signal) {
  const order = {
    "增速已起": 90,
    "拐点可跟踪": 80,
    "仍在前夜": 70,
    "价格先行": 60,
    "继续观察": 30,
    "已离开前夜": 20,
    "收入仍弱": 10,
  };
  return order[signal] ?? 0;
}

/// 主题大致映射到行业 ETF 板块名，方便做共振。
List<String> themeIndustryHints(String theme) {
  switch (theme) {
    case "光组件":
      return ["通信设备", "光学光电子", "半导体", "芯片"];
    case "高频材料":
      return ["元件", "半导体", "芯片"];
    case "封装材料":
      return ["半导体", "芯片", "元件"];
    case "功率器件":
      return ["半导体", "芯片"];
    case "内存接口":
      return ["半导体", "芯片"];
    case "机器人执行":
      return ["自动化设备", "工程机械"];
    default:
      return const [];
  }
}

bool _isAshare(String code) {
  return RegExp(r"^(6|0|3|8|4|9)\d{5}$").hasMatch(code);
}

double? _d(List<String> parts, int index) {
  if (index >= parts.length) return null;
  final text = parts[index].trim();
  if (text.isEmpty) return null;
  return double.tryParse(text);
}

String _plain(String raw) {
  return raw
      .replaceAll(RegExp(r"<br\s*/?>", caseSensitive: false), "\n")
      .replaceAll(RegExp(r"</p>", caseSensitive: false), "\n")
      .replaceAll(RegExp(r"<[^>]+>"), " ")
      .replaceAll("&nbsp;", " ")
      .replaceAll("&amp;", "&")
      .replaceAll("&lt;", "<")
      .replaceAll("&gt;", ">")
      .replaceAll(RegExp(r"[ \t]+"), " ");
}

String _snippet(String plain, String code) {
  final index = plain.indexOf(code);
  if (index < 0) return plain.trim().split("\n").take(3).join(" ");
  final start = index - 24 < 0 ? 0 : index - 24;
  final end = index + 48 > plain.length ? plain.length : index + 48;
  return plain.substring(start, end).replaceAll("\n", " ").trim();
}
