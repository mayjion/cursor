import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/engine/local_limitup_job.dart';
import '../../core/limitup/limitup_config.dart';
import '../../core/providers/server_providers.dart';
import '../../core/settings/app_settings.dart';

class LimitupBoardScreen extends ConsumerStatefulWidget {
  const LimitupBoardScreen({super.key});

  @override
  ConsumerState<LimitupBoardScreen> createState() => _LimitupBoardScreenState();
}

class _LimitupBoardScreenState extends ConsumerState<LimitupBoardScreen> {
  bool _starting = false;

  Future<void> _runLocal() async {
    if (_starting) return;
    final job = ref.read(localJobStatusProvider);
    if (job.running) return;
    setState(() => _starting = true);
    await ref.read(localJobStatusProvider.notifier).refresh();
    try {
      await LocalLimitupJob.run(useForeground: true, notifyOnComplete: true);
      if (!mounted) return;
      ref.invalidate(limitupBoardProvider);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    } finally {
      await ref.read(localJobStatusProvider.notifier).refresh();
      if (mounted) setState(() => _starting = false);
    }
  }

  Future<void> _refresh() async {
    final settings = ref.read(appSettingsProvider);
    if (settings.localAutonomous) {
      await _runLocal();
      return;
    }
    ref.invalidate(limitupBoardProvider);
    await ref.read(limitupBoardProvider.future);
  }

  @override
  Widget build(BuildContext context) {
    final settings = ref.watch(appSettingsProvider);
    final conn = ref.watch(serverConnectionProvider);
    final asyncBoard = ref.watch(limitupBoardProvider);
    final job = ref.watch(localJobStatusProvider);
    final scheme = Theme.of(context).colorScheme;
    final local = settings.localAutonomous;
    final jobBusy = _starting || job.running;
    final canRefresh = local || conn.connected;

    return Scaffold(
      appBar: AppBar(
        title: const Text('涨停观察榜'),
        actions: [
          IconButton(
            icon: jobBusy
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.refresh),
            tooltip: local ? '后台重新筛选' : '刷新缓存',
            onPressed: !canRefresh || jobBusy ? null : _refresh,
          ),
        ],
      ),
      body: Column(
        children: [
          if (local && jobBusy)
            Material(
              color: scheme.secondaryContainer,
              child: ListTile(
                dense: true,
                leading: const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                title: const Text('后台筛选中，完成后才更新列表'),
                subtitle: Text(
                  job.message.isEmpty ? '正在拉取涨停候选…' : job.message,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ),
          if (local && !jobBusy && job.error.isNotEmpty)
            Material(
              color: scheme.errorContainer,
              child: ListTile(
                dense: true,
                title: const Text('上次筛选失败'),
                subtitle: Text(job.error, maxLines: 2),
              ),
            ),
          Expanded(
            child: !local && !conn.connected
                ? const Center(child: Text('请先在设置中连接 stockserver，或打开手机端自主运行'))
                : asyncBoard.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (e, _) => Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text('$e', textAlign: TextAlign.center),
                            const SizedBox(height: 12),
                            FilledButton(
                              onPressed: _refresh,
                              child: const Text('重试'),
                            ),
                          ],
                        ),
                      ),
                    ),
                    data: (payload) => _BoardBody(
                      payload: payload ??
                          (local ? limitupConfig.emptyPayload() : null),
                      local: local,
                      onRefresh: canRefresh && !jobBusy ? _refresh : null,
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

class _BoardBody extends StatelessWidget {
  const _BoardBody({
    required this.payload,
    required this.local,
    this.onRefresh,
  });

  final Map<String, dynamic>? payload;
  final bool local;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    if (payload == null) {
      return const Center(child: Text('暂无数据'));
    }
    final scheme = Theme.of(context).colorScheme;
    final focus = _rows(payload!['focus']);
    final watch = _rows(payload!['watch']);
    final cfg = payload!['cfg'] is Map
        ? Map<String, dynamic>.from(payload!['cfg'] as Map)
        : <String, dynamic>{};
    final updated = '${payload!['updated_at'] ?? ''}';
    final target = ((cfg['target_ret'] as num?)?.toDouble() ?? 0.05) * 100;
    final floor = ((cfg['floor_ret'] as num?)?.toDouble() ??
            (cfg['target_ret'] as num?)?.toDouble() ??
            0.05) *
        100;
    final stop = ((cfg['stop_loss_ret'] as num?)?.toDouble() ?? -0.05) * 100;
    final holdDays = cfg['max_hold_days'] ?? 7;
    final entryLabel = '${cfg['entry_label'] ?? '低开买开盘，否则挂收盘价×0.98'}';
    final playbook = '${payload!['playbook'] ?? cfg['playbook'] ?? ''}';
    final volBand = cfg['focus_require_vol_band'] == true;
    final vmin = (cfg['focus_vol_min'] as num?)?.toDouble() ?? 1.2;
    final vmax = (cfg['focus_vol_max'] as num?)?.toDouble() ?? 1.8;
    final empty = focus.isEmpty && watch.isEmpty;

    final list = ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${local ? '手机端自主运行' : '服务端'} · 方案乙′ · $entryLabel',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                const SizedBox(height: 6),
                Text(
                  '止盈≥${target.toStringAsFixed(0)}%'
                  '${(floor - target).abs() < 0.01 ? '' : '（底线${floor.toStringAsFixed(0)}%）'}'
                  ' · 止损${stop.toStringAsFixed(0)}%'
                  ' · 最长$holdDays日'
                  ' · 不触及备用挂单价则空仓',
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
                const SizedBox(height: 6),
                Text(
                  '市值>${cfg['min_market_cap_yi'] ?? 100}亿 · '
                  '观察池主力/市值≥${_pct(cfg['watch_flow_to_mcap'], 0.5)} · '
                  '重点池≥${_pct(cfg['focus_flow_to_mcap'], 0.8)}'
                  '${volBand ? ' 且放量${vmin.toStringAsFixed(1)}~${vmax.toStringAsFixed(1)}' : ''}'
                  '${updated.isEmpty ? '\n尚未筛选，点右上角刷新后在后台运行' : '\n更新 $updated'}',
                  style: Theme.of(context)
                      .textTheme
                      .bodySmall
                      ?.copyWith(color: scheme.onSurfaceVariant),
                ),
                if (playbook.trim().isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Text(
                    playbook.trim(),
                    style: Theme.of(context)
                        .textTheme
                        .bodySmall
                        ?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        _sectionTitle(context, '重点池', focus.length),
        if (focus.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(empty && local ? '暂无结果。点刷新后后台筛选，完成才更新。' : '暂无重点池标的'),
          )
        else
          ...focus.map((r) => _tile(context, r, focusPool: true, local: local)),
        const SizedBox(height: 16),
        _sectionTitle(context, '观察池', watch.length),
        if (watch.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Text('暂无观察池标的'),
          )
        else
          ...watch.map((r) => _tile(context, r, focusPool: false, local: local)),
      ],
    );

    if (onRefresh == null) return list;
    return RefreshIndicator(onRefresh: onRefresh!, child: list);
  }

  static String _pct(dynamic v, double fallback) {
    final n = (v as num?)?.toDouble() ?? (fallback / 100);
    return '${(n * 100).toStringAsFixed(1)}%';
  }

  static List<Map<String, dynamic>> _rows(dynamic raw) {
    if (raw is! List) return const [];
    return raw
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  static Widget _sectionTitle(BuildContext context, String title, int n) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8, top: 4),
      child: Text(
        '$title（$n）',
        style: Theme.of(context).textTheme.titleMedium,
      ),
    );
  }

  static Widget _tile(
    BuildContext context,
    Map<String, dynamic> row, {
    required bool focusPool,
    required bool local,
  }) {
    final code = '${row['code'] ?? ''}'.padLeft(6, '0');
    final name = '${row['name'] ?? code}';
    final chg = (row['signal_chg'] as num?)?.toDouble();
    final flow = (row['flow_to_mcap'] as num?)?.toDouble();
    final vol = (row['vol_ma_ratio'] as num?)?.toDouble();
    final score = (row['score'] as num?)?.toDouble();
    final date = '${row['signal_date'] ?? ''}';
    final closePx = (row['signal_close'] as num?)?.toDouble();
    final limitPx = (row['limit_price'] as num?)?.toDouble();
    final hint = '${row['entry_hint'] ?? ''}';

    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: ListTile(
        leading: CircleAvatar(
          backgroundColor: focusPool
              ? Theme.of(context).colorScheme.primaryContainer
              : Theme.of(context).colorScheme.surfaceContainerHighest,
          child: Text(
            focusPool ? '重' : '观',
            style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
          ),
        ),
        title: Text('$name  $code'),
        subtitle: Text(
          [
            if (date.isNotEmpty) date,
            if (chg != null) '涨停 ${chg.toStringAsFixed(1)}%',
            if (closePx != null) '收 ${closePx.toStringAsFixed(2)}',
            if (limitPx != null) '备用挂 ${limitPx.toStringAsFixed(2)}',
            if (flow != null) '主力/市值 ${(flow * 100).toStringAsFixed(2)}%',
            if (vol != null) '放量 ${vol.toStringAsFixed(2)}',
            if (score != null) '分 ${score.toStringAsFixed(0)}',
            if (hint.isNotEmpty) hint,
          ].join(' · '),
        ),
        isThreeLine: hint.isNotEmpty,
        trailing: const Icon(Icons.chevron_right),
        onTap: () => context.push(
          local ? '/stock/$code' : '/stock/$code/analysis',
        ),
      ),
    );
  }
}
