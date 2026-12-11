import "../analysis/elite_filter.dart";
import "../analysis/framework.dart";
import "../analysis/resonance.dart";
import "../analysis/short_term.dart";
import "../analysis/watch_plan.dart";
import "../data/eastmoney.dart";
import "../mail/imap_reader.dart";
import "../mail/mail_parser.dart" show MailPick, mailBadgePriority;
import "../storage/app_store.dart";

typedef ProgressFn = void Function(String stage, {int? current, int? total});

/// 只读最近一封推荐信，并对里面的票做基本面 + 短线分析，同时刷新自选。
Future<String> syncMailbox(
  AppStore store, {
  ProgressFn? onProgress,
}) async {
  void progress(String stage, {int? current, int? total}) {
    onProgress?.call(stage, current: current, total: total);
  }

  progress("正在连接邮箱…");
  final fetched = await ImapReader().fetchLatest(store.settings);
  if (fetched.matchedMails == 0) {
    store.replaceLatestMailPicks(const []);
    progress("没找到推荐信，正在刷新自选…");
    final watchText = await refreshWatchlist(store, onProgress: onProgress);
    store.lastCheck = DateTime.now();
    store.lastError = null;
    await store.save();
    return "没有找到主题「每日推荐」的邮件；$watchText";
  }

  final pool = <MailPick>[
    ...fetched.picks,
    for (final row in fetched.earlyRows)
      if (row.actionable && row.role != "对照")
        if (!fetched.picks.any((pick) => pick.code == row.code))
          MailPick(
            code: row.code,
            name: row.name,
            badge: "高增前夜",
            subject: fetched.subject ?? "每日推荐",
            snippet: "${row.theme}·${row.stage}",
            tags: [row.theme, row.stage],
            theme: row.theme,
            earlyStage: row.stage,
            earlySignal: row.signal,
          ),
  ];

  progress(
    "已读到「${fetched.subject ?? "每日推荐"}」："
    "短线 ${fetched.picks.length} / ETF ${fetched.etfRows.length} / 前夜 ${fetched.earlyRows.length} / 价值 ${fetched.valueRows.length}，开始共振筛选…",
    current: 0,
    total: pool.length,
  );

  final client = MarketClient();
  var analyzed = 0;
  final errors = <String>[];
  var elite = const <EliteVerdict>[];
  var selected = const <MailPick>[];
  try {
    elite = await _rankElite(
      client: client,
      picks: pool,
      onProgress: progress,
    );
    selected = buildResonancePicks(
      mailPicks: fetched.picks,
      earlyRows: fetched.earlyRows,
      etfRows: fetched.etfRows,
      elite: elite,
    );
    store.replaceLatestMailPicks(
      selected,
      etfs: highlightEtfs(fetched.etfRows),
      early: highlightEarly(fetched.earlyRows),
      values: fetched.valueRows,
    );

    final mailKey = selected.isEmpty
        ? fetched.subject
        : (selected.first.messageId ?? fetched.subject);
    final mailChanged = mailKey != null && mailKey != store.lastMailMessageId;
    store.lastMailMessageId = mailKey;
    store.lastMailSubject = fetched.subject;

    final resonanceCount = selected.where((item) => item.resonance).length;
    progress(
      "共振 $resonanceCount 只，合计推荐 ${selected.length} 只"
      "（邮件池 ${fetched.picks.length} + 前夜可跟踪）",
      current: 0,
      total: selected.length,
    );

    final ordered = List<SavedPick>.from(store.mailItems)
      ..sort((a, b) => mailBadgePriority(b.pick.badge).compareTo(mailBadgePriority(a.pick.badge)));
    final todo = [
      for (final item in ordered)
        if (item.pick.badge != "手动分析")
          if (mailChanged ||
              item.report == null ||
              item.report!.error != null ||
              DateTime.now().difference(item.report!.generatedAt).inHours >= 12)
            item,
    ];

    for (var i = 0; i < todo.length; i++) {
      final item = todo[i];
      progress(
        "正在分析 ${item.pick.name}（${item.pick.code}）",
        current: i + 1,
        total: todo.length,
      );
      try {
        final input = await client.load(
          item.pick.code,
          mailBadge: item.pick.badge,
          fallbackName: item.pick.name,
        );
        store.saveReport(item.pick.code, analyzeCompany(input));
        analyzed++;
      } on Object catch (error) {
        store.saveReport(
          item.pick.code,
          _failed(item.pick.code, item.pick.name, item.pick.badge, "$error"),
        );
        errors.add("${item.pick.code} $error");
      }
    }
  } finally {
    client.close();
  }

  progress("正在刷新自选行情…");
  final watchText = await refreshWatchlist(store, onProgress: onProgress);
  progress("正在按基本面排序…");
  store.sortPicksByFundamental();
  store.lastCheck = DateTime.now();
  store.lastError = errors.isEmpty ? null : errors.join("\n");
  await store.save();
  final subject = fetched.subject == null ? "" : "「${fetched.subject}」";
  final problem = errors.isEmpty ? "" : "，${errors.length} 只没有生成报告";
  final resonanceCount = selected.where((item) => item.resonance).length;
  return "已用最近一封$subject，信号共振 $resonanceCount 只、推荐 ${selected.length} 只"
      "（行业ETF ${store.etfRows.length}、前夜 ${store.earlyRows.length}、价值 ${store.valueRows.length}），"
      "分析 $analyzed 只$problem；$watchText";
}

Future<List<EliteVerdict>> _rankElite({
  required MarketClient client,
  required List<MailPick> picks,
  required void Function(String stage, {int? current, int? total}) onProgress,
}) async {
  final barsByCode = <String, List<DayBar>>{};
  final flowsByCode = <String, List<FlowDay>>{};
  for (var i = 0; i < picks.length; i++) {
    final pick = picks[i];
    onProgress(
      "优中选优 ${pick.name}（${pick.code}）",
      current: i + 1,
      total: picks.length,
    );
    try {
      barsByCode[pick.code] = await client.dailyBars(pick.code);
    } on Object {
      barsByCode[pick.code] = const [];
    }
    try {
      flowsByCode[pick.code] = await client.flowHistory(pick.code, limit: 30);
    } on Object {
      flowsByCode[pick.code] = const [];
    }
  }
  return selectElitePicks(
    picks: picks,
    barsByCode: barsByCode,
    flowsByCode: flowsByCode,
    blockNetByCode: const {},
  );
}

/// 刷新全部自选的现价、收益率和进场/止盈/止损提示。
Future<String> refreshWatchlist(
  AppStore store, {
  ProgressFn? onProgress,
}) async {
  final items = store.watchItems;
  if (items.isEmpty) return "自选为空";
  final client = MarketClient();
  var ok = 0;
  final alerts = <String>[];
  try {
    for (var i = 0; i < items.length; i++) {
      final item = items[i];
      onProgress?.call(
        "刷新自选 ${item.pick.name}",
        current: i + 1,
        total: items.length,
      );
      try {
        final bars = await client.dailyBars(item.pick.code);
        final old = item.watch;
        final ref = old?.refPrice ??
            (bars.isEmpty ? 0.0 : bars.last.close);
        final since = old?.since ?? DateTime.now();
        final plan = buildWatchPlan(
          bars: bars,
          since: since,
          refPrice: ref <= 0 && bars.isNotEmpty ? bars.last.close : ref,
          buyPrice: old?.buyPrice,
          mailBadge: item.pick.badge,
        );
        store.updateWatchPlan(item.pick.code, plan);
        ok++;
        if (plan.actionTone == LayerStatus.fail ||
            plan.action.contains("止盈") ||
            plan.action.contains("进场")) {
          alerts.add("${item.pick.name}:${plan.action}");
        }
      } on Object catch (error) {
        alerts.add("${item.pick.code} 刷新失败:$error");
      }
    }
  } finally {
    client.close();
  }
  await store.save();
  if (alerts.isEmpty) return "自选已刷新 $ok 只";
  final head = alerts.take(2).join("；");
  return "自选已刷新 $ok 只，$head";
}

Future<WatchPlan> addToWatchlist(
  AppStore store, {
  required String code,
  required String name,
  required String badge,
  double? buyPrice,
}) async {
  final client = MarketClient();
  try {
    final bars = await client.dailyBars(code);
    final existingIndex = store.picks.indexWhere((item) => item.pick.code == code);
    final existing = existingIndex >= 0 ? store.picks[existingIndex] : null;
    final old = existing?.watch;
    final ref = old?.refPrice ?? (bars.isEmpty ? 0.0 : bars.last.close);
    final plan = buildWatchPlan(
      bars: bars,
      since: old?.since ?? DateTime.now(),
      refPrice: ref <= 0 && bars.isNotEmpty ? bars.last.close : ref,
      buyPrice: buyPrice ?? old?.buyPrice,
      mailBadge: badge,
    );
    store.upsertWatch(
      code: code,
      name: name,
      badge: badge,
      plan: plan,
      subject: existing?.pick.subject ?? "自选",
    );
    await store.save();
    return plan;
  } finally {
    client.close();
  }
}

Future<AnalysisReport> analyzeOne(
  AppStore store,
  String code, {
  String? name,
  String? badge,
  ProgressFn? onProgress,
}) async {
  onProgress?.call("正在分析 ${name ?? code}…");
  final client = MarketClient();
  try {
    final input = await client.load(code, mailBadge: badge, fallbackName: name);
    final report = analyzeCompany(input);
    store.saveReport(code, report);
    await store.save();
    return report;
  } on Object catch (error) {
    final report = _failed(code, name ?? code, badge, "$error");
    store.saveReport(code, report);
    await store.save();
    return report;
  } finally {
    client.close();
  }
}

AnalysisReport _failed(String code, String name, String? badge, String reason) {
  return AnalysisReport(
    code: code,
    name: name,
    industry: "",
    reportPeriod: "—",
    generatedAt: DateTime.now(),
    completeness: 0,
    lifecycle: "数据不足",
    qualitative: LayerStatus.unknown,
    dupont: LayerStatus.unknown,
    landmine: LayerStatus.unknown,
    valuation: LayerStatus.unknown,
    summary: "报告没有生成",
    hardFails: const [],
    businessLines: const [],
    moat: "",
    controllerText: "",
    capitalText: "",
    businessModel: "",
    roeSeries: const [],
    longRoe: "",
    dupontConclusion: "",
    checks: const [],
    valuationLines: const [],
    uncertainty: "",
    valuationTag: "",
    cautions: const [],
    headline: "报告没有生成",
    fundamentalStory: reason,
    nextStep: "先检查网络或稍后再试。",
    shortTerm: const ShortTermView(
      status: LayerStatus.unknown,
      title: "短线未分析",
      verdict: "基本面都没出来，短线先不看。",
      lines: [],
      nextStep: "",
    ),
    mailBadge: badge,
    error: reason,
  );
}
