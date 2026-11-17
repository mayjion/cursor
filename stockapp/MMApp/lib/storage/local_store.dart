import "dart:convert";
import "dart:io";

import "package:path_provider/path_provider.dart";
import "package:shared_preferences/shared_preferences.dart";

import "../data/company_repository.dart";
import "../models/models.dart";

class LocalStore {
  static const _watchKey = "watchlist";
  static const _pushedKey = "pushed_ids";
  static const _notifyKey = "notify_enabled";
  static const _scanKey = "last_scan";

  Future<List<WatchCompany>> loadWatch() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_watchKey);
    if (raw == null || raw.isEmpty) return const [];
    final decoded = jsonDecode(raw);
    if (decoded is! List) return const [];
    return [
      for (final item in decoded)
        if (item is Map)
          WatchCompany.fromJson(item.map((k, v) => MapEntry("$k", v))),
    ];
  }

  Future<void> saveWatch(List<WatchCompany> companies) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      _watchKey,
      jsonEncode(companies.map((item) => item.toJson()).toList()),
    );
  }

  Future<Set<String>> loadPushed() async {
    final prefs = await SharedPreferences.getInstance();
    return (prefs.getStringList(_pushedKey) ?? const []).toSet();
  }

  Future<void> savePushed(Set<String> ids) async {
    final prefs = await SharedPreferences.getInstance();
    final list = ids.toList();
    final trimmed = list.length > 400 ? list.sublist(list.length - 400) : list;
    await prefs.setStringList(_pushedKey, trimmed);
  }

  Future<bool> loadNotifyEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_notifyKey) ?? true;
  }

  Future<void> saveNotifyEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_notifyKey, enabled);
  }

  Future<DateTime?> loadLastScan() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_scanKey);
    if (raw == null) return null;
    return DateTime.tryParse(raw);
  }

  Future<void> saveLastScan(DateTime time) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_scanKey, time.toIso8601String());
  }

  Future<CompanySnapshot?> readSnapshot(String code) async {
    final file = await _file(code);
    if (file == null || !await file.exists()) return null;
    try {
      final decoded = jsonDecode(await file.readAsString());
      if (decoded is! Map) return null;
      return hydrateSnapshot(
        CompanySnapshot.fromJson(decoded.map((k, v) => MapEntry("$k", v))),
      );
    } catch (_) {
      return null;
    }
  }

  Future<void> writeSnapshot(CompanySnapshot snapshot) async {
    final file = await _file(snapshot.code);
    if (file == null) return;
    await file.parent.create(recursive: true);
    await file.writeAsString(jsonEncode(snapshot.toJson()));
  }

  Future<void> deleteSnapshot(String code) async {
    final file = await _file(code);
    if (file != null && await file.exists()) {
      await file.delete();
    }
  }

  Future<File?> _file(String code) async {
    try {
      final root = await getApplicationSupportDirectory();
      return File("${root.path}/snapshots/$code.json");
    } catch (_) {
      return null;
    }
  }
}
