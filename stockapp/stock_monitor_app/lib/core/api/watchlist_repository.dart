import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/stockserver_client.dart';
import '../models/watch_stock.dart';
import '../providers/server_providers.dart';
import '../settings/app_settings.dart';
import '../storage/watchlist_storage.dart';

class WatchlistServerException implements Exception {
  WatchlistServerException(this.message);
  final String message;
  @override
  String toString() => message;
}

bool _useServer(Ref ref) => ref.read(appSettingsProvider).useServerMode;

bool _useServerWidget(WidgetRef ref) =>
    ref.read(appSettingsProvider).useServerMode;

bool _useLocal(Ref ref) => !_useServer(ref);

bool _useLocalWidget(WidgetRef ref) => !_useServerWidget(ref);

StockServerClient requireStockServerClient(Ref ref) {
  final conn = ref.read(serverConnectionProvider);
  final client = ref.read(stockServerClientProvider);
  if (client == null || !conn.connected) {
    throw WatchlistServerException('请先在设置中连接 stockserver，或打开「手机端自主运行」');
  }
  return client;
}

StockServerClient requireStockServerClientFromWidget(WidgetRef ref) {
  final conn = ref.read(serverConnectionProvider);
  final client = ref.read(stockServerClientProvider);
  if (client == null || !conn.connected) {
    throw WatchlistServerException('请先在设置中连接 stockserver，或打开「手机端自主运行」');
  }
  return client;
}

WatchlistPayload _localPayload(List<WatchStock> items) {
  return WatchlistPayload(
    items: items,
    stats: WatchlistStorage.statsOf(items),
    updatedAt: DateTime.now().toIso8601String(),
  );
}

/// 自选：本地自主运行用 Hive；服务器模式读 stockserver。
class WatchlistRepository {
  static Future<WatchlistPayload> fetch(Ref ref, {bool refresh = true}) async {
    if (_useLocal(ref)) {
      final items = await WatchlistStorage.list();
      return _localPayload(items);
    }
    try {
      final client = requireStockServerClient(ref);
      final raw = await client.watchlist(refresh: refresh);
      final payload = WatchlistPayload.fromJson(raw);
      await WatchlistStorage.saveMany(payload.items);
      WatchlistStorage.setCache(payload.items);
      return payload;
    } catch (_) {
      final items = await WatchlistStorage.list();
      return _localPayload(items);
    }
  }

  static Future<WatchlistPayload> fetchWidget(
    WidgetRef ref, {
    bool refresh = true,
  }) async {
    if (_useLocalWidget(ref)) {
      final items = await WatchlistStorage.list();
      return _localPayload(items);
    }
    try {
      final client = requireStockServerClientFromWidget(ref);
      final raw = await client.watchlist(refresh: refresh);
      final payload = WatchlistPayload.fromJson(raw);
      await WatchlistStorage.saveMany(payload.items);
      WatchlistStorage.setCache(payload.items);
      return payload;
    } catch (_) {
      final items = await WatchlistStorage.list();
      return _localPayload(items);
    }
  }

  static Future<List<WatchStock>> list(Ref ref) async {
    return (await fetch(ref)).items;
  }

  static Future<WatchStock?> getByCode(Ref ref, String code) async {
    final c = code.padLeft(6, '0');
    final items = await list(ref);
    for (final s in items) {
      if (s.code == c) return s;
    }
    return null;
  }

  static Future<WatchStock?> getByCodeWidget(WidgetRef ref, String code) async {
    final c = code.padLeft(6, '0');
    try {
      final payload = await fetchWidget(ref);
      for (final s in payload.items) {
        if (s.code == c) return s;
      }
    } catch (_) {
      return WatchlistStorage.getByCode(c);
    }
    return WatchlistStorage.getByCode(c);
  }

  static Future<WatchStock> save(
    WidgetRef ref, {
    required String code,
    required String name,
    required String market,
    AssetType assetType = AssetType.stock,
    String indexName = '',
  }) async {
    final stock = WatchStock(
      id: code.padLeft(6, '0'),
      code: code.padLeft(6, '0'),
      name: name,
      market: market.toLowerCase(),
      addedAt: DateTime.now(),
      assetType: assetType,
      indexName: indexName,
    );
    await WatchlistStorage.save(stock);
    if (!_useServerWidget(ref)) return stock;
    try {
      final client = requireStockServerClientFromWidget(ref);
      final raw = await client.addWatchlist(
        code: code,
        name: name,
        market: market,
        assetType: assetType.name,
        indexName: indexName,
      );
      final item = raw['item'];
      if (item is Map) {
        final parsed = WatchStock.fromJson(Map<String, dynamic>.from(item));
        await WatchlistStorage.save(parsed);
        return parsed;
      }
    } catch (_) {
      // 本机已写入，服务端同步失败不阻断加入自选。
    }
    return stock;
  }

  static Future<int> saveMany(
    WidgetRef ref,
    Iterable<WatchStock> stocks,
  ) async {
    await WatchlistStorage.saveMany(stocks);
    if (!_useServerWidget(ref)) return stocks.length;
    try {
      final client = requireStockServerClientFromWidget(ref);
      final items = [
        for (final s in stocks)
          {
            'code': s.code,
            'name': s.name,
            'market': s.market,
            'asset_type': s.assetType.name,
            'index_name': s.indexName,
          },
      ];
      final raw = await client.addWatchlistBatch(items);
      return (raw['created'] as num?)?.toInt() ?? stocks.length;
    } catch (_) {
      return stocks.length;
    }
  }

  static Future<void> delete(WidgetRef ref, String codeOrId) async {
    if (_useLocalWidget(ref)) {
      await WatchlistStorage.delete(codeOrId);
      return;
    }
    final client = requireStockServerClientFromWidget(ref);
    await client.removeWatchlist(codeOrId);
    await WatchlistStorage.delete(codeOrId);
  }

  static Future<void> deleteMany(WidgetRef ref, Iterable<String> codes) async {
    if (_useLocalWidget(ref)) {
      await WatchlistStorage.deleteMany(codes);
      return;
    }
    final client = requireStockServerClientFromWidget(ref);
    await client.removeWatchlistBatch(codes.toList());
    await WatchlistStorage.deleteMany(codes);
  }
}
