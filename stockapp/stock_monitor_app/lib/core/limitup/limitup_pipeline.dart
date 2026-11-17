import 'limitup_collectors.dart';
import 'limitup_config.dart';
import 'limitup_rules.dart';

typedef LimitupProgress = void Function(int done, int total, String message);

class LimitupPipeline {
  LimitupPipeline({LimitupCollectors? collectors})
      : _collectors = collectors ?? LimitupCollectors(),
        _owns = collectors == null;

  final LimitupCollectors _collectors;
  final bool _owns;

  void close() {
    if (_owns) _collectors.close();
  }

  Future<Map<String, dynamic>> run({
    LimitupConfig cfg = limitupConfig,
    LimitupProgress? onProgress,
  }) async {
    onProgress?.call(0, 1, '拉取涨停候选…');
    final candidates = await _collectors.fetchCandidates(cfg: cfg);
    final focus = <Map<String, dynamic>>[];
    final watch = <Map<String, dynamic>>[];
    final rejected = <Map<String, dynamic>>[];
    final failReasons = <String, int>{};
    final gap = Duration(milliseconds: cfg.requestGapMs);
    final total = candidates.length;

    for (var i = 0; i < candidates.length; i++) {
      final cand = candidates[i];
      onProgress?.call(
        i,
        total,
        '筛选 ${cand.code} ${cand.name}（${i + 1}/$total）',
      );
      try {
        final bars = await _collectors.fetchBars(cand.code, limit: 40);
        await Future<void>.delayed(gap);
        final flows = await _collectors.fetchFlows(cand.code, limit: 30);
        await Future<void>.delayed(gap);

        int? sigIdx;
        for (var j = bars.length - 1; j >= 0 && j > bars.length - 6; j--) {
          final chg = (bars[j]['change_pct'] as num?)?.toDouble() ?? 0;
          if (isLimitUp(chg, cand.code)) {
            sigIdx = j;
            break;
          }
        }
        if (sigIdx == null) {
          rejected.add({
            'code': cand.code,
            'name': cand.name,
            'market_cap_yi': cand.marketCapYi,
            'reason': '近端K线无涨停',
            'signal_chg': cand.changePct,
          });
          failReasons['近端K线无涨停'] = (failReasons['近端K线无涨停'] ?? 0) + 1;
          continue;
        }

        final ev = evaluateLimitupBar(
          code: cand.code,
          name: cand.name,
          marketCapYi: cand.marketCapYi ?? 0,
          bars: bars,
          flows: flows,
          cfg: cfg,
          signalIndex: sigIdx,
        );
        final row = {
          ...ev.toJson(),
          'price': cand.price,
          'source': cand.source,
        };
        if (ev.ok && ev.pool == 'focus') {
          focus.add(row);
        } else if (ev.ok && ev.pool == 'watch') {
          watch.add(row);
        } else {
          rejected.add({
            'code': cand.code,
            'name': cand.name,
            'market_cap_yi': cand.marketCapYi,
            'reason': ev.reason,
            'signal_chg': ev.signalChg,
            'flow_to_mcap': ev.flowToMcap,
            'vol_ma_ratio': ev.volMaRatio,
          });
          failReasons[ev.reason] = (failReasons[ev.reason] ?? 0) + 1;
        }
      } catch (e) {
        rejected.add({
          'code': cand.code,
          'name': cand.name,
          'market_cap_yi': cand.marketCapYi,
          'reason': 'fetch_error:$e',
        });
        failReasons['fetch_error'] = (failReasons['fetch_error'] ?? 0) + 1;
      }
      if ((i + 1) % 20 == 0) {
        await Future<void>.delayed(const Duration(milliseconds: 300));
      }
    }

    focus.sort(
      (a, b) => ((b['score'] as num?)?.toDouble() ?? 0)
          .compareTo((a['score'] as num?)?.toDouble() ?? 0),
    );
    watch.sort(
      (a, b) => ((b['score'] as num?)?.toDouble() ?? 0)
          .compareTo((a['score'] as num?)?.toDouble() ?? 0),
    );

    final now = DateTime.now();
    final updated =
        '${now.year.toString().padLeft(4, '0')}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}T'
        '${now.hour.toString().padLeft(2, '0')}:${now.minute.toString().padLeft(2, '0')}:${now.second.toString().padLeft(2, '0')}';

    return {
      'updated_at': updated,
      'cfg': cfg.toPublicMap(),
      'stats': {
        'candidates': candidates.length,
        'focus_n': focus.length,
        'watch_n': watch.length,
        'rejected_n': rejected.length,
        'fail_reasons': failReasons,
      },
      'focus': focus,
      'watch': watch,
      'rejected': rejected.take(80).toList(),
      'disclosure': cfg.disclosure,
      'playbook': cfg.playbook,
      'data_policy': 'public_only',
      'disclaimer': cfg.disclaimer,
      'empty': focus.isEmpty && watch.isEmpty,
      'source': 'local',
    };
  }
}
