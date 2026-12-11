import "package:flutter/material.dart";
import "package:flutter_foreground_task/flutter_foreground_task.dart";
import "package:google_fonts/google_fonts.dart";

import "analysis/framework.dart";
import "background/resident.dart";
import "data/eastmoney.dart";
import "features/recommend_page.dart";
import "features/report_page.dart";
import "features/value_page.dart";
import "features/watchlist_page.dart";
import "jobs/sync_job.dart";
import "storage/app_store.dart";

ThemeData _buildTheme(Brightness brightness) {
  const seed = Color(0xFF1F6B4F);
  final base = ColorScheme.fromSeed(
    seedColor: seed,
    brightness: brightness,
  );
  final scheme = base.copyWith(
    primary: brightness == Brightness.light
        ? const Color(0xFF1B5E49)
        : const Color(0xFF7BC4A4),
    tertiary: brightness == Brightness.light
        ? const Color(0xFF2F6FAD)
        : const Color(0xFF8EB7E0),
    surface: brightness == Brightness.light
        ? const Color(0xFFF3F7F5)
        : const Color(0xFF101816),
  );
  final textTheme = GoogleFonts.notoSansScTextTheme(
    ThemeData(brightness: brightness).textTheme,
  ).copyWith(
    headlineSmall: GoogleFonts.notoSerifSc(
      fontWeight: FontWeight.w700,
      letterSpacing: -0.3,
    ),
    titleLarge: GoogleFonts.notoSerifSc(fontWeight: FontWeight.w700),
    titleMedium: GoogleFonts.notoSerifSc(fontWeight: FontWeight.w600),
  );
  return ThemeData(
    colorScheme: scheme,
    useMaterial3: true,
    textTheme: textTheme,
    scaffoldBackgroundColor: scheme.surface,
    appBarTheme: AppBarTheme(
      backgroundColor: scheme.surface,
      foregroundColor: scheme.onSurface,
      elevation: 0,
      scrolledUnderElevation: 0.5,
      titleTextStyle: GoogleFonts.notoSerifSc(
        color: scheme.onSurface,
        fontSize: 20,
        fontWeight: FontWeight.w700,
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: scheme.surface,
      indicatorColor: scheme.primary.withValues(alpha: 0.14),
      labelTextStyle: WidgetStatePropertyAll(
        GoogleFonts.notoSansSc(fontSize: 12, fontWeight: FontWeight.w600),
      ),
    ),
    floatingActionButtonTheme: FloatingActionButtonThemeData(
      backgroundColor: scheme.primary,
      foregroundColor: scheme.onPrimary,
    ),
  );
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  FlutterForegroundTask.initCommunicationPort();
  prepareResident();
  final model = AppModel(await AppStore.open());
  runApp(FutureRoot(model: model));
}

class AppModel extends ChangeNotifier {
  AppModel(this.store);

  final AppStore store;
  bool busy = false;
  String? status;
  int? progressCurrent;
  int? progressTotal;

  void _setProgress(String stage, {int? current, int? total}) {
    status = stage;
    progressCurrent = current;
    progressTotal = total;
    notifyListeners();
  }

  Future<void> checkMail() async {
    await _run(() async {
      _setProgress("正在连接邮箱，请稍候…");
      status = await syncMailbox(
        store,
        onProgress: (stage, {current, total}) {
          _setProgress(stage, current: current, total: total);
        },
      );
      progressCurrent = null;
      progressTotal = null;
    });
  }

  Future<void> refreshWatches() async {
    await _run(() async {
      _setProgress("正在刷新自选…");
      status = await refreshWatchlist(
        store,
        onProgress: (stage, {current, total}) {
          _setProgress(stage, current: current, total: total);
        },
      );
      progressCurrent = null;
      progressTotal = null;
    });
  }

  Future<AnalysisReport> openCode(String code, {String? name, String? badge}) async {
    late AnalysisReport report;
    await _run(() async {
      _setProgress("正在分析 ${name ?? code}…");
      report = await analyzeOne(
        store,
        code,
        name: name,
        badge: badge,
        onProgress: (stage, {current, total}) {
          _setProgress(stage, current: current, total: total);
        },
      );
      status = report.failed ? report.error : "${report.name} 的框架报告已更新";
      progressCurrent = null;
      progressTotal = null;
    });
    return report;
  }

  Future<void> toggleWatch({
    required String code,
    required String name,
    required String badge,
  }) async {
    await _run(() async {
      if (store.isWatched(code)) {
        store.removeWatch(code);
        await store.save();
        status = "$name 已移出自选";
        return;
      }
      final plan = await addToWatchlist(
        store,
        code: code,
        name: name,
        badge: badge,
      );
      status = "$name 已加入自选 · ${plan.action}";
    });
  }

  Future<void> setBuyPrice(String code, double price) async {
    await _run(() async {
      final index = store.picks.indexWhere((item) => item.pick.code == code);
      if (index < 0) {
        status = "先加入自选再登记买入价";
        return;
      }
      final item = store.picks[index];
      final plan = await addToWatchlist(
        store,
        code: code,
        name: item.pick.name,
        badge: item.pick.badge,
        buyPrice: price,
      );
      status = "${item.pick.name} 买入价 ${price.toStringAsFixed(2)} · ${plan.pnlLabel}";
    });
  }

  Future<void> toggleResident(bool enabled) async {
    store.settings = store.settings.copyWith(resident: enabled);
    await store.save();
    await setResident(enabled);
    status = enabled ? "常驻已打开，大约每 15 分钟看一次邮箱" : "常驻已关闭";
    notifyListeners();
  }

  Future<void> saveSettings(MailSettings settings) async {
    store.settings = settings;
    await store.save();
    notifyListeners();
  }

  Future<void> reloadFromDisk() async {
    await store.load();
    notifyListeners();
  }

  Future<void> _run(Future<void> Function() action) async {
    busy = true;
    notifyListeners();
    try {
      await action();
    } catch (error) {
      store.lastError = "$error";
      status = "$error";
      progressCurrent = null;
      progressTotal = null;
      await store.save();
    } finally {
      busy = false;
      progressCurrent = null;
      progressTotal = null;
      notifyListeners();
    }
  }
}

class FutureRoot extends StatefulWidget {
  const FutureRoot({super.key, required this.model});

  final AppModel model;

  @override
  State<FutureRoot> createState() => _FutureRootState();
}

class _FutureRootState extends State<FutureRoot> {
  @override
  void initState() {
    super.initState();
    FlutterForegroundTask.addTaskDataCallback((data) {
      widget.model.reloadFromDisk();
    });
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.model,
      builder: (context, _) {
        return MaterialApp(
          title: "基本面分析",
          theme: _buildTheme(Brightness.light),
          darkTheme: _buildTheme(Brightness.dark),
          home: HomePage(model: widget.model),
        );
      },
    );
  }
}

class HomePage extends StatefulWidget {
  const HomePage({super.key, required this.model});

  final AppModel model;

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final pages = [
      RecommendPage(
        store: widget.model.store,
        busy: widget.model.busy,
        status: widget.model.status,
        progressCurrent: widget.model.progressCurrent,
        progressTotal: widget.model.progressTotal,
        onOpen: widget.model.openCode,
        onToggleWatch: ({required code, required name, required badge}) =>
            widget.model.toggleWatch(code: code, name: name, badge: badge),
        onReload: widget.model.reloadFromDisk,
      ),
      ValuePage(
        store: widget.model.store,
        busy: widget.model.busy,
        onOpen: widget.model.openCode,
        onToggleWatch: ({required code, required name, required badge}) =>
            widget.model.toggleWatch(code: code, name: name, badge: badge),
        onReload: widget.model.reloadFromDisk,
      ),
      WatchlistPage(
        items: widget.model.store.watchItems,
        busy: widget.model.busy,
        status: widget.model.status,
        progressCurrent: widget.model.progressCurrent,
        progressTotal: widget.model.progressTotal,
        onRefresh: widget.model.refreshWatches,
        onOpen: widget.model.openCode,
        onRemove: (item) => widget.model.toggleWatch(
          code: item.pick.code,
          name: item.pick.name,
          badge: item.pick.badge,
        ),
        onSetBuyPrice: (item, price) => widget.model.setBuyPrice(item.pick.code, price),
      ),
      _Search(model: widget.model),
      _Settings(model: widget.model),
    ];
    return Scaffold(
      body: pages[_tab],
      floatingActionButton: _tab == 0 || _tab == 1
          ? FloatingActionButton.extended(
              onPressed: widget.model.busy ? null : widget.model.checkMail,
              icon: widget.model.busy
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.refresh),
              label: const Text("检查邮箱"),
            )
          : null,
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (index) => setState(() => _tab = index),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.mail_outline), label: "推荐"),
          NavigationDestination(icon: Icon(Icons.savings_outlined), label: "价值"),
          NavigationDestination(icon: Icon(Icons.star_outline), label: "自选"),
          NavigationDestination(icon: Icon(Icons.search), label: "搜索"),
          NavigationDestination(icon: Icon(Icons.settings_outlined), label: "设置"),
        ],
      ),
    );
  }
}

class _Search extends StatefulWidget {
  const _Search({required this.model});

  final AppModel model;

  @override
  State<_Search> createState() => _SearchState();
}

class _SearchState extends State<_Search> {
  final _client = MarketClient();
  final _input = TextEditingController();
  List<SearchHit> _hits = const [];
  String? _error;

  @override
  void dispose() {
    _client.close();
    _input.dispose();
    super.dispose();
  }

  Future<void> _search(String text) async {
    if (text.trim().length < 2 && !RegExp(r"^\d{6}$").hasMatch(text.trim())) {
      setState(() => _hits = const []);
      return;
    }
    try {
      final hits = await _client.search(text.trim());
      if (!mounted) return;
      setState(() {
        _hits = hits;
        _error = null;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = "$error");
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("按代码或名称分析")),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: TextField(
              controller: _input,
              decoration: const InputDecoration(hintText: "例如 600519 或 茅台", border: OutlineInputBorder()),
              onSubmitted: _search,
              onChanged: _search,
            ),
          ),
          if (_error != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Text(_error!)),
          Expanded(
            child: ListView(
              children: [
                for (final hit in _hits)
                  ListTile(
                    title: Text("${hit.name} ${hit.code}"),
                    subtitle: const Text("生成四层框架报告"),
                    onTap: () async {
                      final report = await widget.model.openCode(hit.code, name: hit.name, badge: "手动分析");
                      if (!context.mounted) return;
                      await Navigator.of(context).push(MaterialPageRoute(builder: (_) => ReportPage(report: report)));
                    },
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Settings extends StatefulWidget {
  const _Settings({required this.model});

  final AppModel model;

  @override
  State<_Settings> createState() => _SettingsState();
}

class _SettingsState extends State<_Settings> {
  late final TextEditingController _host;
  late final TextEditingController _user;
  late final TextEditingController _password;

  @override
  void initState() {
    super.initState();
    final settings = widget.model.store.settings;
    _host = TextEditingController(text: settings.host);
    _user = TextEditingController(text: settings.username);
    _password = TextEditingController(text: settings.password);
  }

  @override
  void dispose() {
    _host.dispose();
    _user.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final model = widget.model;
    final settings = model.store.settings;
    return Scaffold(
      appBar: AppBar(title: const Text("邮箱和常驻")),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text("用收件邮箱读取主题为「每日推荐」的最近一封邮件。授权码只保存在这台手机里。"),
          const SizedBox(height: 12),
          TextField(controller: _host, decoration: const InputDecoration(labelText: "IMAP 服务器")),
          TextField(controller: _user, decoration: const InputDecoration(labelText: "邮箱账号")),
          TextField(controller: _password, obscureText: true, decoration: const InputDecoration(labelText: "授权码")),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: model.busy
                ? null
                : () async {
                    await model.saveSettings(
                      settings.copyWith(host: _host.text.trim(), username: _user.text.trim(), password: _password.text.trim()),
                    );
                    await model.checkMail();
                  },
            child: const Text("保存并检查一次"),
          ),
          SwitchListTile(
            title: const Text("常驻后台"),
            subtitle: const Text("安卓会以前台服务大约每 15 分钟读一次邮箱并自动分析。iOS 系统不允许真正常驻，打开后只能在系统允许的短时间内运行。"),
            value: settings.resident,
            onChanged: model.busy
                ? null
                : (value) async {
                    await model.saveSettings(
                      settings.copyWith(host: _host.text.trim(), username: _user.text.trim(), password: _password.text.trim(), resident: value),
                    );
                    try {
                      await model.toggleResident(value);
                    } catch (error) {
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text("$error")));
                    }
                  },
          ),
          if (model.status != null) Text(model.status!),
          if (model.store.lastCheck != null) Text("上次检查：${model.store.lastCheck}"),
          const SizedBox(height: 24),
          Text(disclaimer, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 8),
          Text(passIsNotBuy, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
