import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "app.dart";
import "notifications/alert_notifier.dart";

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await AlertNotifier.instance.init();
  runApp(const ProviderScope(child: MmApp()));
}
