import 'dart:io';
import 'package:enough_mail/enough_mail.dart';

// Minimal inline to avoid flutter deps - call eastmoney via http
import 'package:http/http.dart' as http;
import 'dart:convert';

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
  final ids = result.matchingSequence!.toList()..sort();
  final fetched = await client.fetchMessages(MessageSequence.fromIds([ids.last]), '(BODY.PEEK[])');
  final plain = fetched.messages.first.decodeTextPlainPart() ?? '';
  await client.logout();
  final codes = RegExp(r'^(\d{6})\|', multiLine: true).allMatches(plain).map((m) => m.group(1)!).toSet().toList();
  stdout.writeln('codes=${codes.length}');
  final httpClient = http.Client();
  var pass = 0;
  final kept = <String>[];
  for (final code in codes) {
    final sec = code.startsWith('6') ? '1' : '0';
    final kUri = Uri.parse('https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=$sec.$code&klt=101&fqt=1&beg=0&end=20500101&lmt=60&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61');
    final fUri = Uri.parse('https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?lmt=30&klt=101&secid=$sec.$code&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65&ut=b2884a393a59ad64002292a3e90d46a5');
    try {
      final k = jsonDecode((await httpClient.get(kUri, headers: {'Referer':'https://quote.eastmoney.com/','User-Agent':'Mozilla/5.0'})).body);
      final f = jsonDecode((await httpClient.get(fUri, headers: {'Referer':'https://data.eastmoney.com/','User-Agent':'Mozilla/5.0'})).body);
      final klines = (((k['data'] ?? {})['klines']) as List?) ?? [];
      final flows = (((f['data'] ?? {})['klines']) as List?) ?? [];
      if (klines.length < 25 || flows.length < 5) continue;
      final closes = [for (final line in klines) double.parse(line.toString().split(',')[2])];
      final vols = [for (final line in klines) double.parse(line.toString().split(',')[5])];
      double maxGain = -999;
      for (var i = closes.length - 10; i < closes.length; i++) {
        if (i < 1) continue;
        final g = (closes[i] - closes[i-1]) / closes[i-1] * 100;
        if (g > maxGain) maxGain = g;
      }
      final ret20 = (closes.last - closes[closes.length - 21]) / closes[closes.length - 21] * 100;
      final ma5 = closes.sublist(closes.length-5).reduce((a,b)=>a+b)/5;
      final ma20 = closes.sublist(closes.length-20).reduce((a,b)=>a+b)/20;
      var main5 = 0.0, super5 = 0.0;
      for (final line in flows.reversed.take(5)) {
        final p = line.toString().split(',');
        main5 += double.parse(p[1]);
        super5 += double.parse(p[5]);
      }
      final ok = maxGain >= 4 && main5 > 0 && super5 > 0 && ret20 >= 0 && closes.last > ma20;
      if (ok) {
        pass++;
        kept.add('$code max=${maxGain.toStringAsFixed(1)} ret20=${ret20.toStringAsFixed(1)} main5=${(main5/1e8).toStringAsFixed(2)}亿');
      }
    } catch (_) {}
    await Future<void>.delayed(const Duration(milliseconds: 80));
  }
  httpClient.close();
  stdout.writeln('pass=$pass');
  for (final line in kept.take(25)) stdout.writeln(line);
}
