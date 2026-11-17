import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../state/app_controller.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";
import "../company/company_screen.dart";

class AlertsScreen extends ConsumerStatefulWidget {
  const AlertsScreen({super.key});

  @override
  ConsumerState<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends ConsumerState<AlertsScreen> {
  String _filter = "all";

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(appControllerProvider.notifier).markSeen();
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(appControllerProvider);
    final items = [
      for (final snapshot in state.snapshots.values) ...snapshot.inflections,
    ]..sort((a, b) => b.reportDate.compareTo(a.reportDate));
    final shown = items.where((item) {
      if (_filter == "up") return item.direction == InflectionDirection.up;
      if (_filter == "down") return item.direction == InflectionDirection.down;
      return true;
    }).toList();
    return Scaffold(
      appBar: AppBar(title: const Text("拐点")),
      body: PageFrame(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    "红为向上转折，绿为向下转折。打开本页后，当前最新拐点记为已读。",
                    style: TextStyle(color: AppColors.inkSoft, height: 1.4),
                  ),
                ),
                const SizedBox(width: 8),
                const Text("系统通知"),
                Switch(
                  value: state.notifyEnabled,
                  onChanged: (value) => ref
                      .read(appControllerProvider.notifier)
                      .setNotifyEnabled(value),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: [
                ChoiceChip(
                  label: const Text("全部"),
                  selected: _filter == "all",
                  onSelected: (_) => setState(() => _filter = "all"),
                ),
                ChoiceChip(
                  label: const Text("向上"),
                  selected: _filter == "up",
                  onSelected: (_) => setState(() => _filter = "up"),
                ),
                ChoiceChip(
                  label: const Text("向下"),
                  selected: _filter == "down",
                  onSelected: (_) => setState(() => _filter = "down"),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (shown.isEmpty)
              const SoftCard(child: Text("还没有拐点。添加公司并刷新后，近三年的业绩转折会汇总在这里。"))
            else
              for (final item in shown.take(80))
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: _AlertTile(
                    item: item,
                    fresh: item.isLatest && !state.pushed.contains(item.id),
                  ),
                ),
          ],
        ),
      ),
    );
  }
}

class _AlertTile extends StatelessWidget {
  const _AlertTile({required this.item, required this.fresh});

  final Inflection item;
  final bool fresh;

  @override
  Widget build(BuildContext context) {
    final up = item.direction == InflectionDirection.up;
    return SoftCard(
      padding: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: () {
          Navigator.of(context).push(
            MaterialPageRoute(builder: (_) => CompanyScreen(code: item.code)),
          );
        },
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                up ? Icons.trending_up : Icons.trending_down,
                color: directionColor(up),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "${item.name} · ${item.title}",
                      style: const TextStyle(fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 4),
                    Text(item.detail, style: const TextStyle(height: 1.4)),
                    const SizedBox(height: 4),
                    Text(
                      "${item.kind.label} · ${formatDay(item.reportDate)}",
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.inkSoft,
                      ),
                    ),
                  ],
                ),
              ),
              if (fresh)
                const Padding(
                  padding: EdgeInsets.only(left: 6, top: 4),
                  child: Icon(Icons.circle, size: 8, color: AppColors.up),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
