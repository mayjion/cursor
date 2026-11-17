String formatYi(double? yuan, {int digits = 2}) {
  if (yuan == null) return "—";
  final yi = yuan / 1e8;
  return "${yi.toStringAsFixed(digits)}亿";
}

String formatCap(double? yuan) {
  if (yuan == null) return "—";
  if (yuan.abs() >= 1e12) {
    return "${(yuan / 1e12).toStringAsFixed(2)}万亿";
  }
  return "${(yuan / 1e8).toStringAsFixed(0)}亿";
}

String formatPct(double? value, {int digits = 1, bool signed = false}) {
  if (value == null) return "—";
  final text = value.toStringAsFixed(digits);
  if (signed && value > 0) return "+$text%";
  return "$text%";
}

String formatPrice(double? value) {
  if (value == null) return "—";
  return value.toStringAsFixed(2);
}

String formatDay(DateTime? date) {
  if (date == null) return "—";
  final m = date.month.toString().padLeft(2, "0");
  final d = date.day.toString().padLeft(2, "0");
  return "${date.year}-$m-$d";
}

String formatClock(DateTime? date) {
  if (date == null) return "—";
  final h = date.hour.toString().padLeft(2, "0");
  final m = date.minute.toString().padLeft(2, "0");
  return "${formatDay(date)} $h:$m";
}

/// 主营占比、分部毛利率：接口有时给 0.86，有时给 86。
double? ratioToPercent(double? value) {
  if (value == null) return null;
  if (value.abs() <= 1.5) return value * 100;
  return value;
}

double? asDouble(Object? value) {
  if (value == null) return null;
  if (value is num) return value.toDouble();
  if (value is String) {
    final text = value.trim();
    if (text.isEmpty || text == "-" || text == "--") return null;
    return double.tryParse(text);
  }
  return null;
}

DateTime? parseDay(Object? raw) {
  if (raw == null) return null;
  final text = raw.toString().trim();
  if (text.length < 10) return null;
  final parts = text.substring(0, 10).split("-");
  if (parts.length != 3) return null;
  final year = int.tryParse(parts[0]);
  final month = int.tryParse(parts[1]);
  final day = int.tryParse(parts[2]);
  if (year == null || month == null || day == null) return null;
  return DateTime(year, month, day);
}

String dayKey(DateTime date) {
  final m = date.month.toString().padLeft(2, "0");
  final d = date.day.toString().padLeft(2, "0");
  return "${date.year}-$m-$d";
}

bool sameDay(DateTime a, DateTime b) =>
    a.year == b.year && a.month == b.month && a.day == b.day;

String reportLabel(DateTime date, String reportType) {
  final yy = (date.year % 100).toString().padLeft(2, "0");
  switch (reportType) {
    case "一季报":
      return "$yy Q1";
    case "中报":
      return "$yy H1";
    case "三季报":
      return "$yy Q3";
    case "年报":
      return "$yy 年报";
    default:
      return "$yy/${date.month}";
  }
}

String periodTitle(DateTime date) {
  if (date.month == 3 && date.day == 31) return "${date.year}一季报";
  if (date.month == 6 && date.day == 30) return "${date.year}半年报";
  if (date.month == 9 && date.day == 30) return "${date.year}三季报";
  if (date.month == 12 && date.day == 31) return "${date.year}年报";
  return formatDay(date);
}

int? quarterOf(String reportType) {
  switch (reportType) {
    case "一季报":
      return 1;
    case "中报":
      return 2;
    case "三季报":
      return 3;
    case "年报":
      return 4;
    default:
      return null;
  }
}

String quarterName(int quarter) {
  switch (quarter) {
    case 1:
      return "一季度";
    case 2:
      return "二季度";
    case 3:
      return "三季度";
    case 4:
      return "四季度";
    default:
      return "Q$quarter";
  }
}

String exchangePrefix(String code) {
  if (code.startsWith("6") || code.startsWith("9")) return "SH";
  if (code.startsWith("8") || code.startsWith("4") || code.startsWith("92")) {
    return "BJ";
  }
  return "SZ";
}

String guessQuoteId(String code) {
  final market = code.startsWith("6") || code.startsWith("9") ? "1" : "0";
  return "$market.$code";
}

String clipText(String text, int max) {
  final compact = text.replaceAll(RegExp(r"\s+"), " ").trim();
  if (compact.length <= max) return compact;
  return "${compact.substring(0, max)}…";
}
