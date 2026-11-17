/// 与 stockserver/config/limitup_board.yaml v3 对齐的手机端规则常量。
class LimitupConfig {
  const LimitupConfig();

  final double minMarketCapYi = 100;
  final bool excludeSt = true;
  final bool excludeBj = true;
  final int flowWindow = 10;
  final double minVolMaRatio = 1.1;
  final double maxVolMaRatio = 0;
  final int minUpDaysIn5 = 3;
  final bool rejectPulseFake = true;
  final double pulseSpike = 3.0;
  final bool requireFlowSumPositive = true;
  final double watchFlowToMcap = 0.005;
  final double focusFlowToMcap = 0.008;
  final bool focusRequireVolBand = true;
  final double focusVolMin = 1.2;
  final double focusVolMax = 1.8;
  final bool focusRequireFlowAccel = false;
  final String entryMode = 't1_low_open_else_pullback';
  final double entryPullbackDisc = -0.02;
  final String entryLabel = '低开买开盘，否则挂收盘价×0.98';
  final int forwardDays = 10;
  final int maxHoldDays = 7;
  final double targetRet = 0.05;
  final double floorRet = 0.05;
  final double stopLossRet = -0.05;
  final double researchRet = 0.10;
  final int ztPoolPagesize = 200;
  final int maxCandidates = 120;
  final int requestGapMs = 200;

  final String playbook =
      '方案乙′：涨停日收盘后入选。次日若低开则买开盘；'
      '若不低开，则限价挂在「涨停收盘价×0.98」，回撤触及才买，不触及不追高。'
      '止盈+5%、止损-5%（相对入场价）；最长持有约7个交易日，未达标则收盘离场。';

  final String disclosure =
      '硬条件：市值>100亿、非ST、非北交、信号日涨停、前10日主力累计>0、'
      '近5均量/前5均量≥1.1（剔脉冲假放量）。'
      '观察池：10日主力/市值≥0.5%；重点池：≥0.8% 且放量比∈[1.2,1.8]。'
      '入场（方案乙′）：低开买开盘，否则挂涨停收盘×0.98。'
      '卖出：止盈+5%、止损-5%、最长约7日。仅供个人研究，不构成投资建议。';

  final String disclaimer = '仅供个人研究，不构成投资建议。';

  Map<String, dynamic> toPublicMap() => {
        'min_market_cap_yi': minMarketCapYi,
        'watch_flow_to_mcap': watchFlowToMcap,
        'focus_flow_to_mcap': focusFlowToMcap,
        'focus_require_vol_band': focusRequireVolBand,
        'focus_vol_min': focusVolMin,
        'focus_vol_max': focusVolMax,
        'min_vol_ma_ratio': minVolMaRatio,
        'target_ret': targetRet,
        'floor_ret': floorRet,
        'stop_loss_ret': stopLossRet,
        'research_ret': researchRet,
        'entry_mode': entryMode,
        'entry_label': entryLabel,
        'entry_pullback_disc': entryPullbackDisc,
        'forward_days': forwardDays,
        'max_hold_days': maxHoldDays,
        'playbook': playbook,
      };

  Map<String, dynamic> emptyPayload() => {
        'updated_at': null,
        'cfg': toPublicMap(),
        'stats': const <String, dynamic>{},
        'focus': const <dynamic>[],
        'watch': const <dynamic>[],
        'rejected': const <dynamic>[],
        'disclosure': disclosure,
        'playbook': playbook,
        'data_policy': 'public_only',
        'disclaimer': disclaimer,
        'empty': true,
        'source': 'local',
      };
}

const limitupConfig = LimitupConfig();
