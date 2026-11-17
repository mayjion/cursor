import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/eastmoney_client.dart';
import '../api/watchlist_repository.dart';
import '../models/capital_flow_day.dart';
import '../models/position_signal_record.dart';
import '../models/watch_stock.dart';
import '../position/position_signal_engine.dart';
import '../providers/server_providers.dart';
import '../storage/flow_cache_storage.dart';
import '../storage/position_signal_storage.dart';
import '../settings/app_settings.dart';
import '../storage/watchlist_storage.dart';

final eastmoneyClientProvider = Provider<EastmoneyClient>((ref) {
  final client = EastmoneyClient();
  ref.onDispose(client.close);
  return client;
});

final positionSignalEngineProvider = Provider<PositionSignalEngine>((ref) {
  return PositionSignalEngine(
    client: ref.watch(eastmoneyClientProvider),
  );
});

final watchlistPayloadProvider = FutureProvider<WatchlistPayload>((ref) async {
  ref.watch(appSettingsProvider.select((s) => s.localAutonomous));
  ref.watch(serverConnectionProvider);
  ref.watch(stockServerClientProvider);
  final payload = await WatchlistRepository.fetch(ref, refresh: true);
  WatchlistStorage.setCache(payload.items);
  return payload;
});

final watchlistProvider = FutureProvider<List<WatchStock>>((ref) async {
  final payload = await ref.watch(watchlistPayloadProvider.future);
  return payload.items;
});

final watchlistStatsProvider = FutureProvider<WatchlistStats>((ref) async {
  final payload = await ref.watch(watchlistPayloadProvider.future);
  return payload.stats;
});

final positionSignalListProvider =
    FutureProvider<List<PositionSignalRecord>>((ref) async {
  return PositionSignalStorage.list();
});

final positionSignalSummaryProvider =
    FutureProvider<PositionSignalSummary>((ref) async {
  final engine = ref.read(positionSignalEngineProvider);
  return engine.computeSummary();
});

class WatchlistItemState {
  const WatchlistItemState({
    this.todayFlow,
    this.latestSignal,
    this.loading = false,
    this.error,
  });

  final CapitalFlowDay? todayFlow;
  final PositionSignalRecord? latestSignal;
  final bool loading;
  final String? error;
}

final watchlistItemsProvider =
    FutureProvider<Map<String, WatchlistItemState>>((ref) async {
  final stocks = await ref.watch(watchlistProvider.future);
  final client = ref.read(eastmoneyClientProvider);
  final map = <String, WatchlistItemState>{};
  for (final s in stocks) {
    if (s.assetType == AssetType.etf) {
      map[s.code] = const WatchlistItemState();
      continue;
    }
    final cached = await FlowCacheStorage.listForCode(s.code);
    CapitalFlowDay? today;
    if (cached.isNotEmpty) {
      today = cached.last;
    }
    if (today != null && today.closePrice == null) {
      try {
        final quote = await client.fetchStockQuote(s.code);
        final meta = quote.todayFlow;
        if (meta != null) {
          today = today.copyWith(
            closePrice: meta.closePrice,
            changePercent: meta.changePercent,
            mainNetRatio: today.mainNetRatio == 0
                ? meta.mainNetRatio
                : today.mainNetRatio,
          );
        }
      } catch (_) {}
    }
    final signals = await PositionSignalStorage.listForCode(s.code);
    map[s.code] = WatchlistItemState(
      todayFlow: today,
      latestSignal: signals.isNotEmpty ? signals.first : null,
    );
  }
  return map;
});

Future<void> refreshAllWatchlist(WidgetRef ref) async {
  final settings = ref.read(appSettingsProvider);
  final conn = ref.read(serverConnectionProvider);
  if (!settings.localAutonomous && !conn.connected) {
    throw WatchlistServerException('请先在设置中连接 stockserver，或打开手机端自主运行');
  }

  List<WatchStock> stocks;
  try {
    stocks = await ref.read(watchlistProvider.future);
  } catch (_) {
    final payload = await WatchlistRepository.fetchWidget(ref, refresh: true);
    stocks = payload.items;
  }

  final engine = ref.read(positionSignalEngineProvider);
  final equity = stocks.where((s) => s.assetType == AssetType.stock).toList();

  for (var i = 0; i < equity.length; i++) {
    final stock = equity[i];
    try {
      await engine.refreshStockFlows(
        stock.code,
        reversalNotifyEnabled: settings.reversalNotifyEnabled,
      );
    } catch (_) {}
    if (i < equity.length - 1) {
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
  }

  // 用 refresh 拉取最新自选，避免 invalidate 后 future 竞态导致“刷新失败”
  final payload = await ref.refresh(watchlistPayloadProvider.future);
  WatchlistStorage.setCache(payload.items);
  ref.invalidate(watchlistItemsProvider);
  ref.invalidate(positionSignalListProvider);
  ref.invalidate(positionSignalSummaryProvider);
}
