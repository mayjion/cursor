import "package:flutter/material.dart";

class AppColors {
  static const paper = Color(0xFFF3EFE6);
  static const ink = Color(0xFF1B1914);
  static const inkSoft = Color(0xFF5E584E);
  static const card = Color(0xFFFFFCF7);
  static const line = Color(0xFFE3DACE);
  static const teal = Color(0xFF1E4D5C);
  static const tealSoft = Color(0xFFE6F1F3);
  static const up = Color(0xFFC44536);
  static const down = Color(0xFF1F7A4D);
  static const gold = Color(0xFF8A5A12);
  static const goldSoft = Color(0xFFF6E7CF);
}

ThemeData buildAppTheme() {
  final base = ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: AppColors.paper,
    colorScheme: const ColorScheme.light(
      primary: AppColors.teal,
      onPrimary: Colors.white,
      secondary: AppColors.gold,
      surface: AppColors.card,
      error: AppColors.up,
    ),
  );
  return base.copyWith(
    textTheme: base.textTheme.apply(
      bodyColor: AppColors.ink,
      displayColor: AppColors.ink,
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.paper,
      foregroundColor: AppColors.ink,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
    ),
    cardTheme: CardThemeData(
      color: AppColors.card,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(18),
        side: const BorderSide(color: AppColors.line),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: AppColors.card,
      indicatorColor: AppColors.tealSoft,
      labelTextStyle: WidgetStateProperty.all(
        const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
      ),
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: AppColors.ink,
    ),
    dividerTheme: const DividerThemeData(color: AppColors.line, space: 1),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: AppColors.teal,
        foregroundColor: Colors.white,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
  );
}

Color directionColor(bool up) => up ? AppColors.up : AppColors.down;

Color yoyColor(double? value) {
  if (value == null || value == 0) return AppColors.inkSoft;
  return value > 0 ? AppColors.up : AppColors.down;
}

Color stanceColor(String stance) {
  switch (stance) {
    case "改善":
      return AppColors.up;
    case "承压":
      return AppColors.down;
    default:
      return AppColors.gold;
  }
}
