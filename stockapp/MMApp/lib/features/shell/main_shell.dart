import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../../state/app_controller.dart";
import "../alerts/alerts_screen.dart";
import "../monitor/monitor_screen.dart";
import "../search/search_screen.dart";

class MainShell extends ConsumerStatefulWidget {
  const MainShell({super.key});

  @override
  ConsumerState<MainShell> createState() => _MainShellState();
}

class _MainShellState extends ConsumerState<MainShell> {
  var _index = 0;

  @override
  Widget build(BuildContext context) {
    final unseen = ref.watch(
      appControllerProvider.select((state) => state.unseenCount),
    );
    ref.listen(appControllerProvider, (previous, next) {
      final message = next.message;
      if (message == null || message == previous?.message) return;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!context.mounted) return;
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(message)));
        ref.read(appControllerProvider.notifier).clearMessage();
      });
    });
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: const [MonitorScreen(), AlertsScreen(), SearchScreen()],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (index) {
          setState(() => _index = index);
          if (index == 1) {
            ref.read(appControllerProvider.notifier).markSeen();
          }
        },
        destinations: [
          const NavigationDestination(
            icon: Icon(Icons.insights_outlined),
            selectedIcon: Icon(Icons.insights),
            label: "监测",
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: unseen > 0,
              label: Text("$unseen"),
              child: const Icon(Icons.notifications_outlined),
            ),
            selectedIcon: const Icon(Icons.notifications),
            label: "拐点",
          ),
          const NavigationDestination(
            icon: Icon(Icons.add_business_outlined),
            selectedIcon: Icon(Icons.add_business),
            label: "添加",
          ),
        ],
      ),
    );
  }
}
