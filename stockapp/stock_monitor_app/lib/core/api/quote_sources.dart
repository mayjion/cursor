import 'dart:convert';

/// 行情备用源：网易 / 腾讯 / 新浪（东财不可用时）。
class SimpleQuote {
  const SimpleQuote({
    required this.name,
    this.price,
    this.prevClose,
  });

  final String name;
  final double? price;
  final double? prevClose;

  double? get changePercent {
    final p = price;
    final prev = prevClose;
    if (p == null || prev == null || prev == 0) return null;
    return (p / prev - 1) * 100;
  }
}

class QuoteSources {
  static String marketOf(String code) {
    final c = code.trim().padLeft(6, '0');
    if (c.startsWith('51') ||
        c.startsWith('56') ||
        c.startsWith('58') ||
        c.startsWith('6')) {
      return 'sh';
    }
    return 'sz';
  }

  static String sinaSymbol(String code) {
    final c = code.trim().padLeft(6, '0');
    return '${marketOf(c)}$c';
  }

  static String tencentSymbol(String code) => sinaSymbol(code);

  /// 沪市 0+代码，深市 1+代码。
  static String neteaseSymbol(String code) {
    final c = code.trim().padLeft(6, '0');
    return marketOf(c) == 'sh' ? '0$c' : '1$c';
  }

  static bool hasCjk(String text) =>
      RegExp(r'[\u4e00-\u9fff]').hasMatch(text);

  static SimpleQuote? parseNetease(String body, String code) {
    final start = body.indexOf('{');
    final end = body.lastIndexOf('}');
    if (start < 0 || end <= start) return null;
    Map<String, dynamic>? decoded;
    try {
      final raw = jsonDecode(body.substring(start, end + 1));
      if (raw is Map) decoded = Map<String, dynamic>.from(raw);
    } catch (_) {
      return null;
    }
    if (decoded == null) return null;
    Map<String, dynamic>? row;
    for (final value in decoded.values) {
      if (value is Map) {
        row = Map<String, dynamic>.from(value);
        break;
      }
    }
    if (row == null) return null;
    final name = '${row['name'] ?? ''}'.trim();
    final price = _toDouble(row['price']);
    final prev = _toDouble(row['yestclose'] ?? row['yestClose']);
    if ((name.isEmpty || name == code) && price == null) return null;
    return SimpleQuote(
      name: name.isNotEmpty ? name : code,
      price: price,
      prevClose: prev,
    );
  }

  static SimpleQuote? parseTencent(String body, String code) {
    final quoteStart = body.indexOf('="');
    if (quoteStart < 0) return null;
    var payload = body.substring(quoteStart + 2);
    final end = payload.indexOf('"');
    if (end >= 0) payload = payload.substring(0, end);
    if (payload.isEmpty) return null;
    final parts = payload.split('~');
    if (parts.length < 5) return null;
    final name = parts[1].trim();
    final price = _toDouble(parts[3]);
    final prev = _toDouble(parts[4]);
    if (price == null && prev == null && name.isEmpty) return null;
    return SimpleQuote(
      name: hasCjk(name) ? name : code,
      price: price,
      prevClose: prev,
    );
  }

  static SimpleQuote? parseSina(String body, String code) {
    final quoteStart = body.indexOf('="');
    if (quoteStart < 0) return null;
    var payload = body.substring(quoteStart + 2);
    final end = payload.lastIndexOf('"');
    if (end >= 0) payload = payload.substring(0, end);
    if (payload.isEmpty) return null;
    final parts = payload.split(',');
    if (parts.length < 4) return null;
    final name = parts[0].trim();
    final open = _toDouble(parts.length > 1 ? parts[1] : null);
    final prev = _toDouble(parts[2]);
    final price = _toDouble(parts[3]) ?? open;
    if (price == null && prev == null && name.isEmpty) return null;
    return SimpleQuote(
      name: hasCjk(name) ? name : code,
      price: price,
      prevClose: prev,
    );
  }

  static double? _toDouble(dynamic v) {
    if (v == null) return null;
    if (v is num) return v.toDouble();
    return double.tryParse(v.toString());
  }
}
