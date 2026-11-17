import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "features/shell/main_shell.dart";
import "state/app_controller.dart";
import "theme/app_theme.dart";

class MmApp extends ConsumerStatefulWidget {
  const MmApp({super.key});

  @override
  ConsumerState<MmApp> createState() => _MmAppState();
}

class _MmAppState extends ConsumerState<MmApp> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(appControllerProvider.notifier).init();
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: "析绩",
      debugShowCheckedModeBanner: false,
      theme: buildAppTheme(),
      home: const MainShell(),
    );
  }
}
