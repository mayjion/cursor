import "dart:convert";
import "dart:io";

import "package:path_provider/path_provider.dart";
import "package:shared_preferences/shared_preferences.dart";

import "../analysis/framework.dart";
import "../analysis/watch_plan.dart";
import "../mail/mail_parser.dart"
    show EarlyThemeRow, EtfBoardRow, MailPick, ValueStockRow, mailBadgePriority;

class MailSettings {
  static const defaultHost = "imap.qq.com";
  static const defaultPort = 993;
  static const defaultUsername = "";
  static const defaultPassword = "";

  const MailSettings({
    this.host = defaultHost,
    this.port = defaultPort,
    this.username = defaultUsername,
    this.password = defaultPassword,
    this.resident = false,
  });

  final String host;
  final int port;
  final String username;
  final String password;
  final bool resident;

  bool get ready => username.isNotEmpty && password.isNotEmpty && host.isNotEmpty;

  MailSettings copyWith({
    String? host,
    int? port,
    String? username,
    String? password,
    bool? resident,
  }) {
    return MailSettings(
      host: host ?? this.host,
      port: port ?? this.port,
      username: username ?? this.username,
      password: password ?? this.password,
      resident: resident ?? this.resident,
    );
  }

  Map<String, Object?> toJson() => {
    "host": host,
    "port": port,
    "username": username,
    "password": password,
    "resident": resident,
  };

  factory MailSettings.fromJson(Map<String, Object?> json) {
    final username = (json["username"] as String? ?? "").trim();
    final password = (json["password"] as String? ?? "").trim();
    final host = (json["host"] as String? ?? "").trim();
    return MailSettings(
      host: host.isEmpty ? defaultHost : host,
      port: (json["port"] as num?)?.toInt() ?? defaultPort,
      username: username.isEmpty ? defaultUsername : username,
      password: password.isEmpty ? defaultPassword : password,
      resident: json["resident"] as bool? ?? false,
    );
  }
}

class SavedPick {
  const SavedPick({
    required this.pick,
    this.report,
    this.watched = false,
    this.inLatestMail = true,
    this.watch,
  });

  final MailPick pick;
  final AnalysisReport? report;
  final bool watched;
  final bool inLatestMail;
  final WatchPlan? watch;

  SavedPick copyWith({
    AnalysisReport? report,
    bool? watched,
    bool? inLatestMail,
    WatchPlan? watch,
    bool clearWatch = false,
  }) => SavedPick(
    pick: pick,
    report: report ?? this.report,
    watched: watched ?? this.watched,
    inLatestMail: inLatestMail ?? this.inLatestMail,
    watch: clearWatch ? null : (watch ?? this.watch),
  );

  Map<String, Object?> toJson() => {
    "code": pick.code,
    "name": pick.name,
    "badge": pick.badge,
    "subject": pick.subject,
    "snippet": pick.snippet,
    "sentAt": pick.sentAt?.toIso8601String(),
    "messageId": pick.messageId,
    "theme": pick.theme,
    "earlyStage": pick.earlyStage,
    "earlySignal": pick.earlySignal,
    "industryName": pick.industryName,
    "industrySignal": pick.industrySignal,
    "tags": pick.tags,
    "resonance": pick.resonance,
    "watched": watched,
    "inLatestMail": inLatestMail,
    "watch": watch?.toJson(),
    "report": report?.toJson(),
  };

  factory SavedPick.fromJson(Map<String, Object?> json) {
    final report = json["report"];
    final watch = json["watch"];
    final watched = json["watched"] as bool? ?? false;
    return SavedPick(
      pick: MailPick(
        code: json["code"] as String? ?? "",
        name: json["name"] as String? ?? "",
        badge: json["badge"] as String? ?? "",
        subject: json["subject"] as String? ?? "",
        snippet: json["snippet"] as String? ?? "",
        sentAt: DateTime.tryParse(json["sentAt"] as String? ?? ""),
        messageId: json["messageId"] as String?,
        theme: json["theme"] as String?,
        earlyStage: json["earlyStage"] as String?,
        earlySignal: json["earlySignal"] as String?,
        industryName: json["industryName"] as String?,
        industrySignal: json["industrySignal"] as String?,
        tags: [
          for (final item in (json["tags"] as List? ?? const [])) item.toString(),
        ],
        resonance: json["resonance"] as bool? ?? false,
      ),
      watched: watched,
      inLatestMail: json["inLatestMail"] as bool? ?? !watched,
      watch: watch is Map
          ? WatchPlan.fromJson(watch.map((k, v) => MapEntry(k.toString(), v)))
          : null,
      report: report is Map
          ? AnalysisReport.fromJson(report.map((k, v) => MapEntry(k.toString(), v)))
          : null,
    );
  }
}

class AppStore {
  AppStore(this.file, this.prefs);

  final File file;
  final SharedPreferences prefs;
  MailSettings settings = const MailSettings();
  final List<SavedPick> picks = [];
  List<EtfBoardRow> etfRows = [];
  List<EarlyThemeRow> earlyRows = [];
  List<ValueStockRow> valueRows = [];
  String? lastError;
  DateTime? lastCheck;
  String? lastMailMessageId;
  String? lastMailSubject;

  List<SavedPick> get resonanceItems => [
        for (final item in mailItems)
          if (item.pick.resonance) item,
      ];

  List<SavedPick> get mailItems {
    final items = [
      for (final item in picks)
        if (item.inLatestMail) item,
    ]..sort(_byFundamentalDesc);
    return items;
  }

  List<SavedPick> get watchItems {
    final items = [
      for (final item in picks)
        if (item.watched) item,
    ]..sort(_byFundamentalDesc);
    return items;
  }

  /// 基本面越好越靠前；还没出报告的按邮件标签优先级排，失败报告垫底。
  static int _byFundamentalDesc(SavedPick a, SavedPick b) {
    final scoreA = _sortScore(a);
    final scoreB = _sortScore(b);
    final byScore = scoreB.compareTo(scoreA);
    if (byScore != 0) return byScore;
    final byBadge = mailBadgePriority(b.pick.badge).compareTo(mailBadgePriority(a.pick.badge));
    if (byBadge != 0) return byBadge;
    return a.pick.code.compareTo(b.pick.code);
  }

  static int _sortScore(SavedPick item) {
    final report = item.report;
    if (report == null) {
      // 未分析的票不要沉底，按标签给一个可见的中间分。
      return 50 + mailBadgePriority(item.pick.badge);
    }
    if (report.failed) return -1000;
    return 1000 + report.fundamentalScore;
  }

  void sortPicksByFundamental() {
    final mail = [
      for (final item in picks)
        if (item.inLatestMail) item,
    ]..sort(_byFundamentalDesc);
    final watchedOnly = [
      for (final item in picks)
        if (item.watched && !item.inLatestMail) item,
    ]..sort(_byFundamentalDesc);
    picks
      ..clear()
      ..addAll(mail)
      ..addAll(watchedOnly);
  }

  static Future<AppStore> open() async {
    final dir = await getApplicationDocumentsDirectory();
    final file = File("${dir.path}/future_app_state.json");
    final prefs = await SharedPreferences.getInstance();
    final store = AppStore(file, prefs);
    await store.load();
    if (!store.settings.ready) {
      store.settings = const MailSettings();
      await store.save();
    }
    return store;
  }

  Future<void> load() async {
    if (!await file.exists()) return;
    final decoded = jsonDecode(await file.readAsString());
    if (decoded is! Map) return;
    final map = decoded.map((key, value) => MapEntry(key.toString(), value));
    final rawSettings = map["settings"];
    if (rawSettings is Map) {
      settings = MailSettings.fromJson(
        rawSettings.map((key, value) => MapEntry(key.toString(), value)),
      );
    } else {
      settings = const MailSettings();
    }
    picks
      ..clear()
      ..addAll([
        for (final item in (map["picks"] as List? ?? const []))
          if (item is Map)
            SavedPick.fromJson(item.map((key, value) => MapEntry(key.toString(), value))),
      ]);
    lastError = map["lastError"] as String?;
    lastCheck = DateTime.tryParse(map["lastCheck"] as String? ?? "");
    lastMailMessageId = map["lastMailMessageId"] as String?;
    lastMailSubject = map["lastMailSubject"] as String?;
    etfRows = [
      for (final item in (map["etfRows"] as List? ?? const []))
        if (item is Map)
          EtfBoardRow.fromJson(item.map((key, value) => MapEntry(key.toString(), value))),
    ];
    earlyRows = [
      for (final item in (map["earlyRows"] as List? ?? const []))
        if (item is Map)
          EarlyThemeRow.fromJson(item.map((key, value) => MapEntry(key.toString(), value))),
    ];
    valueRows = [
      for (final item in (map["valueRows"] as List? ?? const []))
        if (item is Map)
          ValueStockRow.fromJson(item.map((key, value) => MapEntry(key.toString(), value))),
    ];
  }

  Future<void> save() async {
    await file.writeAsString(
      const JsonEncoder.withIndent("  ").convert({
        "settings": settings.toJson(),
        "picks": picks.map((item) => item.toJson()).toList(),
        "etfRows": etfRows.map((item) => item.toJson()).toList(),
        "earlyRows": earlyRows.map((item) => item.toJson()).toList(),
        "valueRows": valueRows.map((item) => item.toJson()).toList(),
        "lastError": lastError,
        "lastCheck": lastCheck?.toIso8601String(),
        "lastMailMessageId": lastMailMessageId,
        "lastMailSubject": lastMailSubject,
      }),
    );
    await prefs.setString("future_app_state_path", file.path);
  }

  /// 只保留最近一封推荐信里的票；自选会继续留下并持续跟踪。
  void replaceLatestMailPicks(
    List<MailPick> incoming, {
    List<EtfBoardRow> etfs = const [],
    List<EarlyThemeRow> early = const [],
    List<ValueStockRow> values = const [],
  }) {
    final oldByCode = <String, SavedPick>{
      for (final item in picks) item.pick.code: item,
    };
    final next = <SavedPick>[];
    final seen = <String>{};
    for (final pick in incoming) {
      if (!seen.add(pick.code)) continue;
      final old = oldByCode[pick.code];
      next.add(
        SavedPick(
          pick: pick,
          report: old?.report,
          watched: old?.watched ?? false,
          inLatestMail: true,
          watch: old?.watch,
        ),
      );
    }
    for (final item in picks) {
      if (item.watched && !seen.contains(item.pick.code)) {
        next.add(item.copyWith(inLatestMail: false));
      }
    }
    picks
      ..clear()
      ..addAll(next);
    etfRows = List<EtfBoardRow>.from(etfs);
    earlyRows = List<EarlyThemeRow>.from(early);
    valueRows = List<ValueStockRow>.from(values);
  }

  void saveReport(String code, AnalysisReport report) {
    final index = picks.indexWhere((item) => item.pick.code == code);
    if (index >= 0) {
      picks[index] = picks[index].copyWith(report: report);
      return;
    }
    picks.insert(
      0,
      SavedPick(
        pick: MailPick(
          code: code,
          name: report.name,
          badge: "手动分析",
          subject: "手动分析",
          snippet: "",
        ),
        report: report,
        watched: false,
        inLatestMail: false,
      ),
    );
  }

  void upsertWatch({
    required String code,
    required String name,
    required String badge,
    required WatchPlan plan,
    String subject = "自选",
  }) {
    final index = picks.indexWhere((item) => item.pick.code == code);
    if (index >= 0) {
      final old = picks[index];
      picks[index] = old.copyWith(
        watched: true,
        watch: plan,
      );
      return;
    }
    picks.insert(
      0,
      SavedPick(
        pick: MailPick(
          code: code,
          name: name,
          badge: badge,
          subject: subject,
          snippet: "",
        ),
        watched: true,
        inLatestMail: false,
        watch: plan,
      ),
    );
  }

  void updateWatchPlan(String code, WatchPlan plan) {
    final index = picks.indexWhere((item) => item.pick.code == code);
    if (index < 0) return;
    picks[index] = picks[index].copyWith(watched: true, watch: plan);
  }

  void removeWatch(String code) {
    final index = picks.indexWhere((item) => item.pick.code == code);
    if (index < 0) return;
    final old = picks[index];
    if (old.inLatestMail) {
      picks[index] = old.copyWith(watched: false, clearWatch: true);
      return;
    }
    picks.removeAt(index);
  }

  bool isWatched(String code) {
    final index = picks.indexWhere((item) => item.pick.code == code);
    return index >= 0 && picks[index].watched;
  }
}
