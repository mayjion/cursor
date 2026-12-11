import "package:enough_mail/enough_mail.dart";

import "mail_parser.dart";
import "../storage/app_store.dart";

class ImapFetchResult {
  const ImapFetchResult({
    required this.picks,
    required this.scanned,
    required this.matchedMails,
    this.subject,
    this.etfRows = const [],
    this.earlyRows = const [],
    this.valueRows = const [],
  });

  final List<MailPick> picks;
  final List<EtfBoardRow> etfRows;
  final List<EarlyThemeRow> earlyRows;
  final List<ValueStockRow> valueRows;
  final int scanned;
  final int matchedMails;
  final String? subject;
}

/// 推荐信固定主题。QQ 序号不按时间排，必须用 SUBJECT 搜索再取最新一封。
const recommendMailSubject = "每日推荐";

/// 过渡期仍认旧标题，避免改名当天读不到。
const _legacySubjects = [
  "每日报告",
  "A形态提醒",
  "可以买一半",
  "先观察",
  "即将金叉",
  "可以补仓",
  "考虑卖出",
  "到期卖出",
  "先别买",
  "近3个月金叉",
  "近三个月金叉",
];

class ImapReader {
  /// 只取主题为「每日推荐」的最近一封；没有的话再回退旧标题。
  Future<ImapFetchResult> fetchLatest(MailSettings settings) async {
    if (!settings.ready) {
      throw StateError("先在设置里填写邮箱账号和授权码");
    }
    final client = ImapClient(isLogEnabled: false);
    try {
      await client.connectToServer(
        settings.host,
        settings.port,
        isSecure: settings.port == 993,
      );
      await client.login(settings.username, settings.password);
      final box = await client.selectInbox();
      if (box.messagesExists <= 0) {
        return const ImapFetchResult(picks: [], scanned: 0, matchedMails: 0);
      }

      final primary = await _latestMatching(
        client,
        keywords: const [recommendMailSubject],
      );
      if (primary != null && primary.matchedMails > 0) {
        return primary;
      }

      return await _latestMatching(client, keywords: _legacySubjects) ??
          const ImapFetchResult(picks: [], scanned: 0, matchedMails: 0);
    } on ImapException catch (error) {
      throw StateError("邮箱登录或读取失败：$error");
    } finally {
      try {
        await client.logout();
      } catch (_) {}
    }
  }

  Future<ImapFetchResult?> _latestMatching(
    ImapClient client, {
    required List<String> keywords,
  }) async {
    final ids = <int>{};
    for (final keyword in keywords) {
      // QQ 邮箱对 CHARSET UTF-8 + SUBJECT 字面量搜索会乱匹配，必须用带引号的 SUBJECT。
      final result = await client.searchMessages(
        searchCriteria: subjectSearchCriteria(keyword),
      );
      final sequence = result.matchingSequence;
      if (sequence == null || sequence.isEmpty) continue;
      ids.addAll(sequence.toList());
    }
    if (ids.isEmpty) return null;

    final candidates = <_MailCandidate>[];
    for (final id in ids) {
      final fetched = await client.fetchMessages(
        MessageSequence.fromIds([id]),
        "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT)])",
      );
      if (fetched.messages.isEmpty) continue;
      final message = fetched.messages.first;
      final subject = message.decodeSubject() ?? "";
      if (!looksLikeStockserverMail(subject)) continue;
      candidates.add(
        _MailCandidate(
          id: id,
          uid: message.uid ?? id,
          subject: subject,
          when: parseImapInternalDate(message.internalDate) ??
              message.decodeDate() ??
              DateTime.fromMillisecondsSinceEpoch(0),
        ),
      );
    }
    if (candidates.isEmpty) {
      return ImapFetchResult(picks: const [], scanned: ids.length, matchedMails: 0);
    }

    // 先比 INTERNALDATE，再比 UID，避免日期解析失败时拿到旧信。
    candidates.sort((a, b) {
      final byTime = b.when.compareTo(a.when);
      if (byTime != 0) return byTime;
      return b.uid.compareTo(a.uid);
    });
    final latest = candidates.first;
    final fetched = await client.fetchMessages(
      MessageSequence.fromIds([latest.id]),
      "(BODY.PEEK[])",
    );
    if (fetched.messages.isEmpty) {
      return ImapFetchResult(picks: const [], scanned: ids.length, matchedMails: 0);
    }
    final message = fetched.messages.first;
    final subject = message.decodeSubject() ?? latest.subject;
    final plain = message.decodeTextPlainPart();
    final html = message.decodeTextHtmlPart();
    // 优先用带 STOCKAPP_PICKS 机器块的正文，避免旧 HTML 卡片把票截断。
    final body = _preferredBody(plain, html);
    final digest = parseMailDigest(
      subject: subject,
      body: body,
      sentAt: latest.when,
      messageId: message.decodeHeaderValue("message-id"),
    );
    final found = [...digest.picks]
      ..sort((a, b) => mailBadgePriority(b.badge).compareTo(mailBadgePriority(a.badge)));
    return ImapFetchResult(
      picks: found,
      etfRows: digest.etfRows,
      earlyRows: digest.earlyRows,
      valueRows: digest.valueRows,
      scanned: ids.length,
      matchedMails: 1,
      subject: subject,
    );
  }
}

class _MailCandidate {
  const _MailCandidate({
    required this.id,
    required this.uid,
    required this.subject,
    required this.when,
  });

  final int id;
  final int uid;
  final String subject;
  final DateTime when;
}

String _preferredBody(String? plain, String? html) {
  bool hasBlock(String? text) =>
      text != null && text.contains("STOCKAPP_PICKS");
  if (hasBlock(plain)) return plain!;
  if (hasBlock(html)) return html!;
  if (plain != null && plain.trim().isNotEmpty) return plain;
  return html ?? "";
}

/// QQ 邮箱用 `SEARCH CHARSET UTF-8 SUBJECT {n}` 会命中大量无关信；
/// `SEARCH SUBJECT "每日推荐"` 才能准确定位。
String subjectSearchCriteria(String subject) {
  final escaped = subject.replaceAll(r'\', r'\\').replaceAll('"', r'\"');
  return 'SUBJECT "$escaped"';
}

/// IMAP INTERNALDATE 形如 `23-Nov-2026 08:49:29 +0800`，和邮件 Date 头不一样。
DateTime? parseImapInternalDate(String? raw) {
  if (raw == null || raw.trim().isEmpty) return null;
  final text = raw.trim();
  // 优先走 enough_mail；它对 INTERNALDATE 的连字符格式常会失败。
  final viaCodec = DateCodec.decodeDate(text);
  if (viaCodec != null) return viaCodec;

  final match = RegExp(
    r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{2}):(\d{2}):(\d{2})\s*([+-]\d{4})?",
  ).firstMatch(text);
  if (match == null) return null;
  const months = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
  };
  final month = months[match.group(2)!.toLowerCase()];
  if (month == null) return null;
  final day = int.parse(match.group(1)!);
  final year = int.parse(match.group(3)!);
  final hour = int.parse(match.group(4)!);
  final minute = int.parse(match.group(5)!);
  final second = int.parse(match.group(6)!);
  final zone = match.group(7);
  var offset = Duration.zero;
  if (zone != null && zone.length == 5) {
    final sign = zone.startsWith("-") ? -1 : 1;
    final zh = int.parse(zone.substring(1, 3));
    final zm = int.parse(zone.substring(3, 5));
    offset = Duration(hours: sign * zh, minutes: sign * zm);
  }
  return DateTime.utc(year, month, day, hour, minute, second).subtract(offset);
}

