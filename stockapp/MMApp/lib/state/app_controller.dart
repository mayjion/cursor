import "dart:async";

import "package:flutter_riverpod/flutter_riverpod.dart";

import "../data/company_repository.dart";
import "../models/models.dart";
import "../notifications/alert_notifier.dart";
import "../storage/local_store.dart";

const snapshotTtl = Duration(hours: 6);

final storeProvider = Provider<LocalStore>((ref) => LocalStore());

final repositoryProvider = Provider<CompanyRepository>(
  (ref) => CompanyRepository(),
);

final alertNotifierProvider = Provider<AlertNotifier>(
  (ref) => AlertNotifier.instance,
);

final appControllerProvider = StateNotifierProvider<AppController, AppState>((
  ref,
) {
  return AppController(
    ref.watch(repositoryProvider),
    ref.watch(storeProvider),
    ref.watch(alertNotifierProvider),
  );
});

class AppState {
  const AppState({
    this.watch = const [],
    this.snapshots = const {},
    this.loading = const {},
    this.scanning = false,
    this.ready = false,
    this.notifyEnabled = true,
    this.pushed = const {},
    this.message,
  });

  final List<WatchCompany> watch;
  final Map<String, CompanySnapshot> snapshots;
  final Set<String> loading;
  final bool scanning;
  final bool ready;
  final bool notifyEnabled;
  final Set<String> pushed;
  final String? message;

  int get unseenCount {
    var count = 0;
    for (final snapshot in snapshots.values) {
      for (final item in snapshot.inflections) {
        if (item.isLatest && !pushed.contains(item.id)) count++;
      }
    }
    return count;
  }

  AppState copyWith({
    List<WatchCompany>? watch,
    Map<String, CompanySnapshot>? snapshots,
    Set<String>? loading,
    bool? scanning,
    bool? ready,
    bool? notifyEnabled,
    Set<String>? pushed,
    Object? message = _keep,
  }) {
    return AppState(
      watch: watch ?? this.watch,
      snapshots: snapshots ?? this.snapshots,
      loading: loading ?? this.loading,
      scanning: scanning ?? this.scanning,
      ready: ready ?? this.ready,
      notifyEnabled: notifyEnabled ?? this.notifyEnabled,
      pushed: pushed ?? this.pushed,
      message: identical(message, _keep) ? this.message : message as String?,
    );
  }
}

const _keep = Object();

class AppController extends StateNotifier<AppState> {
  AppController(this._repository, this._store, this._alerts)
    : super(const AppState());

  final CompanyRepository _repository;
  final LocalStore _store;
  final AlertNotifier _alerts;
  Timer? _timer;
  var _started = false;

  Future<void> init() async {
    if (_started) return;
    _started = true;
    try {
      final watch = await _store.loadWatch();
      final pushed = await _store.loadPushed();
      final notifyEnabled = await _store.loadNotifyEnabled();
      final snapshots = <String, CompanySnapshot>{};
      for (final company in watch) {
        final cached = await _store.readSnapshot(company.code);
        if (cached != null) snapshots[company.code] = cached;
      }
      if (!mounted) return;
      state = state.copyWith(
        watch: watch,
        snapshots: snapshots,
        pushed: pushed,
        notifyEnabled: notifyEnabled,
        ready: true,
      );
      await refreshAll(force: false);
      await _pushNew();
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(ready: true, message: "本地监测列表读取失败");
    }
    _timer ??= Timer.periodic(const Duration(hours: 4), (_) async {
      await refreshAll(force: false);
      await _pushNew();
    });
  }

  Future<void> refreshAll({required bool force}) async {
    for (final company in List<WatchCompany>.of(state.watch)) {
      final cached = state.snapshots[company.code];
      final fresh =
          cached != null &&
          DateTime.now().difference(cached.fetchedAt) < snapshotTtl;
      if (!force && fresh) continue;
      await refreshOne(company.code);
      await Future<void>.delayed(const Duration(milliseconds: 160));
    }
  }

  Future<void> refreshOne(String code) async {
    final company = _find(code);
    if (company == null) return;
    state = state.copyWith(loading: {...state.loading, code});
    try {
      final snapshot = await _repository.load(company);
      if (!mounted) return;
      final snapshots = {...state.snapshots, code: snapshot};
      var watch = state.watch;
      if (snapshot.name.isNotEmpty && snapshot.name != company.name) {
        watch = [
          for (final item in watch)
            if (item.code == code) item.copyWith(name: snapshot.name) else item,
        ];
        await _store.saveWatch(watch);
      }
      await _store.writeSnapshot(snapshot);
      if (!mounted) return;
      state = state.copyWith(watch: watch, snapshots: snapshots);
    } catch (_) {
      if (!mounted) return;
      if (state.snapshots[code] == null) {
        state = state.copyWith(message: "${company.name} 的公开财务数据没有取到");
      }
    } finally {
      if (mounted) {
        final loading = {...state.loading}..remove(code);
        state = state.copyWith(loading: loading);
      }
    }
  }

  Future<void> scan() async {
    if (state.scanning) return;
    state = state.copyWith(scanning: true, message: null);
    await refreshAll(force: true);
    final count = await _pushNew();
    await _store.saveLastScan(DateTime.now());
    if (!mounted) return;
    state = state.copyWith(
      scanning: false,
      message: count == 0 ? "暂无新的业绩拐点" : "发现 $count 条新拐点",
    );
  }

  Future<void> addCompany({
    required String code,
    required String name,
    String? quoteId,
  }) async {
    if (state.watch.any((item) => item.code == code)) {
      state = state.copyWith(message: "$name 已在监测列表");
      return;
    }
    final company = WatchCompany(
      code: code,
      name: name,
      quoteId: quoteId,
      addedAt: DateTime.now(),
    );
    final watch = [company, ...state.watch];
    state = state.copyWith(watch: watch, message: "开始监测 $name");
    await _store.saveWatch(watch);
    await refreshOne(code);
    await _pushNew();
  }

  Future<void> removeCompany(String code) async {
    final watch = state.watch.where((item) => item.code != code).toList();
    final snapshots = {...state.snapshots}..remove(code);
    state = state.copyWith(watch: watch, snapshots: snapshots);
    await _store.saveWatch(watch);
    await _store.deleteSnapshot(code);
  }

  Future<void> setNotifyEnabled(bool enabled) async {
    state = state.copyWith(notifyEnabled: enabled);
    await _store.saveNotifyEnabled(enabled);
  }

  Future<void> markSeen() async {
    final ids = {...state.pushed};
    for (final snapshot in state.snapshots.values) {
      for (final item in snapshot.inflections) {
        if (item.isLatest) ids.add(item.id);
      }
    }
    if (ids.length == state.pushed.length) return;
    await _store.savePushed(ids);
    if (!mounted) return;
    state = state.copyWith(pushed: ids);
  }

  void clearMessage() {
    if (state.message == null) return;
    state = state.copyWith(message: null);
  }

  Future<List<SearchHit>> search(String keyword) => _repository.search(keyword);

  Future<int> _pushNew() async {
    final pending = <Inflection>[];
    for (final snapshot in state.snapshots.values) {
      for (final item in snapshot.inflections) {
        if (item.isLatest && !state.pushed.contains(item.id)) pending.add(item);
      }
    }
    if (pending.isEmpty) return 0;
    if (state.notifyEnabled) {
      final head = pending.take(4);
      for (final item in head) {
        await _alerts.show(
          id: item.id.hashCode & 0x7fffffff,
          title: "${item.name} · ${item.title}",
          body: item.detail,
        );
      }
      if (pending.length > 4) {
        await _alerts.show(
          id: 1001,
          title: "还有 ${pending.length - 4} 条业绩拐点",
          body: "打开析绩查看业务拆解和完整说明。",
        );
      }
    }
    final pushed = {...state.pushed, for (final item in pending) item.id};
    await _store.savePushed(pushed);
    if (!mounted) return pending.length;
    state = state.copyWith(pushed: pushed);
    return pending.length;
  }

  WatchCompany? _find(String code) {
    for (final company in state.watch) {
      if (company.code == code) return company;
    }
    return null;
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}
