import 'dart:io';
import 'package:enough_mail/enough_mail.dart';

// Inline parser bits to avoid flutter deps
final _picksBlockPattern = RegExp(
  r"STOCKAPP_PICKS\s+v1\s*([\s\S]*?)\s*END_STOCKAPP_PICKS",
  caseSensitive: false,
);
final _picksLinePattern = RegExp(r"^(\d{6})\|(.+)$");
final _picksSectionPattern = RegExp(
  r"^(可以买一半|可以补仓|考虑卖出|到期卖出|先别买|即将金叉|先观察|纯右侧|短线右侧|本月刚金叉|待开盘确认)\s*:\s*\d+\s*$",
);

Future<void> main() async {
  final client = ImapClient(isLogEnabled: false);
  final username = Platform.environment['MAIL_USER'] ?? '';
  final password = Platform.environment['MAIL_AUTH'] ?? '';
  if (username.isEmpty || password.isEmpty) {
    stderr.writeln('请设置环境变量 MAIL_USER 和 MAIL_AUTH');
    exitCode = 1;
    return;
  }
  await client.connectToServer('imap.qq.com', 993, isSecure: true);
  await client.login(username, password);
  await client.selectInbox();
  final result = await client.searchMessages(searchCriteria: 'SUBJECT "每日推荐"');
  final ids = result.matchingSequence?.toList() ?? <int>[];
  stdout.writeln('ids=$ids');
  // pick highest id as latest among 每日推荐 (seq grows)
  final candidates = <Map<String, Object>>[];
  for (final id in ids) {
    final fetched = await client.fetchMessages(
      MessageSequence.fromIds([id]),
      '(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT)])',
    );
    final m = fetched.messages.first;
    candidates.add({'id': id, 'uid': m.uid ?? id, 'when': m.internalDate ?? '', 'subj': m.decodeSubject() ?? ''});
  }
  candidates.sort((a, b) => (b['uid'] as int).compareTo(a['uid'] as int));
  final latest = candidates.first;
  stdout.writeln('latest=$latest');
  final fetched = await client.fetchMessages(
    MessageSequence.fromIds([latest['id'] as int]),
    '(BODY.PEEK[])',
  );
  final plain = fetched.messages.first.decodeTextPlainPart() ?? '';
  final block = _picksBlockPattern.firstMatch(plain);
  var badge = '';
  final picks = <String, String>{};
  if (block != null) {
    for (final raw in block.group(1)!.split(RegExp(r'\r?\n'))) {
      final line = raw.trim();
      if (line.isEmpty || line.startsWith('date:') || line.startsWith('month:')) continue;
      final section = _picksSectionPattern.firstMatch(line);
      if (section != null) { badge = section.group(1)!; continue; }
      final row = _picksLinePattern.firstMatch(line);
      if (row != null && badge.isNotEmpty) picks[row.group(1)!] = badge;
    }
  }
  final counts = <String, int>{};
  for (final b in picks.values) {
    counts.update(b, (v) => v + 1, ifAbsent: () => 1);
  }
  stdout.writeln('parsed=${picks.length} counts=$counts');
  await client.logout();
}
