import 'package:flutter_test/flutter_test.dart';
import 'package:stock_monitor_app/core/api/quote_sources.dart';

void main() {
  group('QuoteSources symbols', () {
    test('maps SH / SZ / ETF', () {
      expect(QuoteSources.marketOf('600519'), 'sh');
      expect(QuoteSources.marketOf('000001'), 'sz');
      expect(QuoteSources.sinaSymbol('600519'), 'sh600519');
      expect(QuoteSources.tencentSymbol('000001'), 'sz000001');
      expect(QuoteSources.neteaseSymbol('600519'), '0600519');
      expect(QuoteSources.neteaseSymbol('000001'), '1000001');
      expect(QuoteSources.sinaSymbol('510300'), 'sh510300');
      expect(QuoteSources.sinaSymbol('159915'), 'sz159915');
    });
  });

  group('QuoteSources parsers', () {
    test('parses netease jsonp', () {
      const body =
          '_ntes_quote_callback({"0600519":{"code":"0600519","name":"贵州茅台","price":1480.5,"yestclose":1470}});';
      final q = QuoteSources.parseNetease(body, '600519');
      expect(q, isNotNull);
      expect(q!.name, '贵州茅台');
      expect(q.price, 1480.5);
      expect(q.prevClose, 1470);
      expect(q.changePercent, closeTo(0.714, 0.01));
    });

    test('parses tencent quote', () {
      const body =
          'v_sh600519="1~贵州茅台~600519~1480.11~1470.00~1471.00~100~200~300";';
      final q = QuoteSources.parseTencent(body, '600519');
      expect(q, isNotNull);
      expect(q!.name, '贵州茅台');
      expect(q.price, 1480.11);
      expect(q.prevClose, 1470);
    });

    test('parses sina quote when name is CJK', () {
      const body =
          'var hq_str_sh600519="贵州茅台,1471.00,1470.00,1480.11,1488.00,1460.00,100,200,300";';
      final q = QuoteSources.parseSina(body, '600519');
      expect(q, isNotNull);
      expect(q!.name, '贵州茅台');
      expect(q.price, 1480.11);
      expect(q.prevClose, 1470);
    });

    test('sina garbled name falls back to code', () {
      const body =
          'var hq_str_sz000001="????,11.50,11.40,11.60,11.70,11.30";';
      final q = QuoteSources.parseSina(body, '000001');
      expect(q, isNotNull);
      expect(q!.name, '000001');
      expect(q.price, 11.60);
    });
  });
}
