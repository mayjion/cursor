import "../mail/mail_parser.dart";
import "elite_filter.dart";

/// 把短线优中选优、行业 ETF、高增前夜整合成「信号共振」推荐。
List<MailPick> buildResonancePicks({
  required List<MailPick> mailPicks,
  required List<EarlyThemeRow> earlyRows,
  required List<EtfBoardRow> etfRows,
  required List<EliteVerdict> elite,
  int limit = elitePickLimit,
}) {
  final earlyByCode = <String, EarlyThemeRow>{};
  for (final row in earlyRows) {
    final old = earlyByCode[row.code];
    if (old == null || earlySignalPriority(row.signal) > earlySignalPriority(old.signal)) {
      earlyByCode[row.code] = row;
    }
  }

  final etfByName = <String, EtfBoardRow>{};
  for (final row in etfRows) {
    final old = etfByName[row.name];
    if (old == null || etfSignalPriority(row.signal) > etfSignalPriority(old.signal)) {
      etfByName[row.name] = row;
    }
  }

  final eliteByCode = {for (final item in elite) item.pick.code: item};
  final mailByCode = {for (final pick in mailPicks) pick.code: pick};

  // 候选：邮件票 + 可行动的高增前夜跟踪票
  final codes = <String>{
    ...mailByCode.keys,
    for (final row in earlyRows)
      if (row.actionable && row.role != "对照") row.code,
  };

  final scored = <({MailPick pick, double score, bool resonance})>[];
  for (final code in codes) {
    final mail = mailByCode[code];
    final early = earlyByCode[code];
    final eliteHit = eliteByCode[code];
    final name = mail?.name ?? early?.name ?? code;
    final baseBadge = mail?.badge ?? "高增前夜";

    final industry = _bestIndustry(early?.theme, etfByName);
    final tags = <String>[];
    final why = <String>[];
    var score = 0.0;
    var resonanceHits = 0;

    if (mail != null) {
      score += mailBadgePriority(mail.badge).toDouble();
      tags.add(mail.badge);
      why.add("邮件标签：${mail.badge}");
      resonanceHits++;
    }

    if (early != null && early.actionable) {
      score += earlySignalPriority(early.signal).toDouble();
      tags.add(early.stage);
      tags.add(early.theme);
      why.add("${early.theme}·${early.stage}（${early.signal}）");
      if (early.revLatest != null) {
        why.add("最新营收同比 ${early.revLatest!.toStringAsFixed(1)}%");
      }
      resonanceHits++;
    }

    if (industry != null && etfSignalPriority(industry.signal) >= 55) {
      score += etfSignalPriority(industry.signal).toDouble() * 0.6;
      tags.add("行业${industry.signal}");
      why.add(
        "相关行业「${industry.name}」ETF信号：${industry.signal}"
        "${industry.hasEtf ? "（${industry.etf}）" : ""}",
      );
      resonanceHits++;
    }

    if (eliteHit != null && eliteHit.passed) {
      score += 35 + eliteHit.score * 0.15;
      tags.add("短线过筛");
      why.addAll(eliteHit.reasons.take(2));
      resonanceHits++;
    } else if (eliteHit != null && !eliteHit.passed) {
      // 短线硬条件不过，仍可因行业/前夜留下，但大幅降权
      score -= 40;
      why.add("短线硬条件未齐：${eliteHit.reasons.take(1).join()}");
    }

    final isResonance = resonanceHits >= 2;
    if (isResonance) {
      score += 40;
      tags.insert(0, "信号共振");
    }

    // 至少要有一边像样的证据
    if (mail == null && (early == null || !early.actionable) && eliteHit?.passed != true) {
      continue;
    }
    // 纯邮件票若短线没过且没有前夜/行业，不进最终榜（避免又回到大杂烩）
    if (eliteHit?.passed != true && !isResonance && mail != null && early == null) {
      continue;
    }

    final badge = isResonance
        ? "信号共振"
        : (eliteHit?.passed == true ? baseBadge : (early != null ? "高增前夜" : baseBadge));

    scored.add((
      pick: MailPick(
        code: code,
        name: name,
        badge: badge,
        subject: mail?.subject ?? "每日推荐",
        snippet: why.take(3).join("；"),
        sentAt: mail?.sentAt,
        messageId: mail?.messageId,
        theme: early?.theme,
        earlyStage: early?.stage,
        earlySignal: early?.signal,
        industryName: industry?.name,
        industrySignal: industry?.signal,
        tags: tags.toSet().toList(),
        resonance: isResonance,
      ),
      score: score,
      resonance: isResonance,
    ));
  }

  scored.sort((a, b) {
    if (a.resonance != b.resonance) return a.resonance ? -1 : 1;
    final byScore = b.score.compareTo(a.score);
    if (byScore != 0) return byScore;
    return mailBadgePriority(b.pick.badge).compareTo(mailBadgePriority(a.pick.badge));
  });

  // 共振优先占位，再补齐到 limit
  final out = <MailPick>[];
  final seen = <String>{};
  for (final item in scored.where((e) => e.resonance)) {
    if (!seen.add(item.pick.code)) continue;
    out.add(item.pick);
    if (out.length >= limit) return out;
  }
  for (final item in scored) {
    if (!seen.add(item.pick.code)) continue;
    out.add(item.pick);
    if (out.length >= limit) break;
  }
  return out;
}

EtfBoardRow? _bestIndustry(String? theme, Map<String, EtfBoardRow> etfByName) {
  if (theme == null || theme.isEmpty) return null;
  EtfBoardRow? best;
  for (final hint in themeIndustryHints(theme)) {
    final row = etfByName[hint];
    if (row == null) continue;
    if (best == null || etfSignalPriority(row.signal) > etfSignalPriority(best.signal)) {
      best = row;
    }
  }
  return best;
}

List<EtfBoardRow> highlightEtfs(List<EtfBoardRow> rows, {int limit = 12}) {
  final interesting = [
    for (final row in rows)
      if (row.hasEtf && etfSignalPriority(row.signal) >= 55) row,
  ];
  interesting.sort((a, b) => etfSignalPriority(b.signal).compareTo(etfSignalPriority(a.signal)));
  if (interesting.length >= 4) return interesting.take(limit).toList();
  final fallback = [...rows]..sort(
      (a, b) => etfSignalPriority(b.signal).compareTo(etfSignalPriority(a.signal)),
    );
  return fallback.where((row) => row.hasEtf).take(limit).toList();
}

List<EarlyThemeRow> highlightEarly(List<EarlyThemeRow> rows, {int limit = 16}) {
  final actionable = [
    for (final row in rows)
      if (row.actionable && row.role != "对照") row,
  ];
  actionable.sort(
    (a, b) => earlySignalPriority(b.signal).compareTo(earlySignalPriority(a.signal)),
  );
  return actionable.take(limit).toList();
}
