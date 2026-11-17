import 'dart:convert';

import 'package:hive_flutter/hive_flutter.dart';

import '../models/watch_stock.dart';

/// 自选本地持久化（手机端自主运行）。服务端模式仍以 stockserver 为准。
class WatchlistStorage {
  static const _boxName = 'watchlist_local';
  static const _itemsKey = 'items';
  static Box? _box;
  static List<WatchStock> _cache = [];

  static void setCache(List<WatchStock> items) {
    _cache = List<WatchStock>.from(items);
  }

  static void clearCache() => _cache = [];

  static Future<void> ensureOpen() async {
    if (_box != null && _box!.isOpen) return;
    if (Hive.isBoxOpen(_boxName)) {
      try {
        _box = Hive.box<String>(_boxName);
      } catch (_) {
        _box = Hive.box(_boxName);
      }
      return;
    }
    try {
      _box = await Hive.openBox<String>(_boxName);
    } catch (_) {
      _box = await Hive.openBox(_boxName);
    }
  }

  static List<WatchStock> _sorted(List<WatchStock> items) {
    final list = List<WatchStock>.from(items);
    list.sort((a, b) => b.addedAt.compareTo(a.addedAt));
    return list;
  }

  static Future<List<WatchStock>> list() async {
    await ensureOpen();
    final raw = _box!.get(_itemsKey);
    if (raw == null) {
      return _sorted(_cache);
    }
    try {
      final decoded = jsonDecode(raw.toString());
      if (decoded is! List) return _sorted(_cache);
      final items = <WatchStock>[];
      for (final row in decoded) {
        if (row is Map) {
          items.add(WatchStock.fromJson(Map<String, dynamic>.from(row)));
        }
      }
      _cache = items;
      return _sorted(items);
    } catch (_) {
      return _sorted(_cache);
    }
  }

  static Future<WatchStock?> getByCode(String code) async {
    final c = code.padLeft(6, '0');
    final items = await list();
    for (final s in items) {
      if (s.code == c) return s;
    }
    return null;
  }

  static Future<void> _persist(List<WatchStock> items) async {
    await ensureOpen();
    _cache = List<WatchStock>.from(items);
    await _box!.put(
      _itemsKey,
      jsonEncode(items.map((e) => e.toJson()).toList()),
    );
  }

  static Future<void> save(WatchStock stock) async {
    final items = await list();
    final idx = items.indexWhere((s) => s.code == stock.code);
    if (idx >= 0) {
      items[idx] = stock;
    } else {
      items.add(stock);
    }
    await _persist(items);
  }

  static Future<void> saveMany(Iterable<WatchStock> stocks) async {
    final items = await list();
    final byCode = {for (final s in items) s.code: s};
    for (final s in stocks) {
      byCode[s.code] = s;
    }
    await _persist(byCode.values.toList());
  }

  static Future<void> delete(String idOrCode) async {
    final key = idOrCode.padLeft(6, '0');
    final items = await list();
    items.removeWhere((s) => s.id == idOrCode || s.code == key);
    await _persist(items);
  }

  static Future<void> deleteMany(Iterable<String> ids) async {
    final keys = ids.map((e) => e.padLeft(6, '0')).toSet();
    final items = await list();
    items.removeWhere((s) => keys.contains(s.id) || keys.contains(s.code));
    await _persist(items);
  }

  static WatchlistStats statsOf(List<WatchStock> items) {
    final priced = items.where((s) => s.returnPct != null).toList();
    if (priced.isEmpty) {
      return WatchlistStats(count: items.length);
    }
    final rets = priced.map((s) => s.returnPct!).toList()..sort();
    final avg = rets.reduce((a, b) => a + b) / rets.length;
    final med = rets[rets.length ~/ 2];
    final wins = priced.where((s) => (s.returnPct ?? 0) > 0).length;
    final loses = priced.where((s) => (s.returnPct ?? 0) < 0).length;
    WatchStock? best;
    WatchStock? worst;
    for (final s in priced) {
      if (best == null || (s.returnPct ?? 0) > (best.returnPct ?? 0)) best = s;
      if (worst == null || (s.returnPct ?? 0) < (worst.returnPct ?? 0)) {
        worst = s;
      }
    }
    return WatchlistStats(
      count: items.length,
      pricedCount: priced.length,
      avgReturnPct: avg,
      medianReturnPct: med,
      winCount: wins,
      loseCount: loses,
      winRate: priced.isEmpty ? null : wins / priced.length,
      bestCode: best?.code,
      bestName: best?.name,
      bestReturnPct: best?.returnPct,
      worstCode: worst?.code,
      worstName: worst?.name,
      worstReturnPct: worst?.returnPct,
    );
  }
}
