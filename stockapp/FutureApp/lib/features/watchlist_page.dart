import "package:flutter/material.dart";

import "../analysis/framework.dart";
import "../analysis/watch_plan.dart";
import "../storage/app_store.dart";
import "progress_banner.dart";
import "report_page.dart";

typedef OpenCode = Future<AnalysisReport> Function(
  String code, {
  String? name,
  String? badge,
});

typedef WatchAction = Future<void> Function(SavedPick item);

class WatchlistPage extends StatelessWidget {
  const WatchlistPage({
    super.key,
    required this.items,
    required this.busy,
    required this.status,
    this.progressCurrent,
    this.progressTotal,
    required this.onRefresh,
    required this.onOpen,
    required this.onRemove,
    required this.onSetBuyPrice,
  });

  final List<SavedPick> items;
  final bool busy;
  final String? status;
  final int? progressCurrent;
  final int? progressTotal;
  final VoidCallback onRefresh;
  final OpenCode onOpen;
  final WatchAction onRemove;
  final Future<void> Function(SavedPick item, double price) onSetBuyPrice;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("自选观察")),
      body: Column(
        children: [
          ProgressBanner(
            busy: busy,
            message: status,
            current: progressCurrent,
            total: progressTotal,
          ),
          Expanded(
            child: items.isEmpty
                ? const Center(
                    child: Padding(
                      padding: EdgeInsets.all(24),
                      child: Text(
                        "还没有自选。在推荐列表或报告页点「加入自选」后，这里会持续跟踪收益率，并提示短线进场、止盈和止损位。",
                        textAlign: TextAlign.center,
                      ),
                    ),
                  )
                : ListView.separated(
                    itemCount: items.length,
                    separatorBuilder: (context, index) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final item = items[index];
                      final plan = item.watch;
                      return _WatchTile(
                        item: item,
                        plan: plan,
                        onOpen: () async {
                          final report = item.report ??
                              await onOpen(
                                item.pick.code,
                                name: item.pick.name,
                                badge: item.pick.badge,
                              );
                          if (!context.mounted) return;
                          await Navigator.of(context).push(
                            MaterialPageRoute(
                              builder: (_) => ReportPage(report: report),
                            ),
                          );
                        },
                        onRemove: () => onRemove(item),
                        onSetBuyPrice: (price) => onSetBuyPrice(item, price),
                      );
                    },
                  ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: busy ? null : onRefresh,
        icon: busy
            ? const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Icon(Icons.refresh),
        label: const Text("刷新自选"),
      ),
    );
  }
}

class _WatchTile extends StatelessWidget {
  const _WatchTile({
    required this.item,
    required this.plan,
    required this.onOpen,
    required this.onRemove,
    required this.onSetBuyPrice,
  });

  final SavedPick item;
  final WatchPlan? plan;
  final VoidCallback onOpen;
  final VoidCallback onRemove;
  final Future<void> Function(double price) onSetBuyPrice;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final tone = plan?.actionTone ?? LayerStatus.unknown;
    final toneColor = switch (tone) {
      LayerStatus.pass => Colors.green.shade700,
      LayerStatus.warn => Colors.orange.shade800,
      LayerStatus.fail => Colors.red.shade700,
      LayerStatus.unknown => scheme.outline,
    };
    return InkWell(
      onTap: onOpen,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    "${item.pick.name} ${item.pick.code}",
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                Text(item.pick.badge, style: Theme.of(context).textTheme.bodySmall),
                IconButton(
                  tooltip: "移出自选",
                  onPressed: onRemove,
                  icon: const Icon(Icons.star),
                  color: Colors.amber.shade700,
                ),
              ],
            ),
            if (plan == null)
              const Text("还没拉到行情，点刷新自选。")
            else ...[
              Text(
                "${plan!.pnlLabel} · 现价 ${plan!.lastPrice.toStringAsFixed(2)}",
                style: TextStyle(
                  color: plan!.pnlPct >= 0 ? Colors.red.shade700 : Colors.green.shade700,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                plan!.action,
                style: TextStyle(color: toneColor, fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 6),
              Text(
                "进场 ${plan!.entryHint.toStringAsFixed(2)} · 止盈 ${plan!.takeProfit.toStringAsFixed(2)} · 止损 ${plan!.stopLoss.toStringAsFixed(2)}",
              ),
              const SizedBox(height: 4),
              Text(
                "${plan!.shortTitle} · ${plan!.entryNote}",
                style: Theme.of(context).textTheme.bodySmall,
              ),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: () async {
                    final price = await _askBuyPrice(context, plan!.buyPrice ?? plan!.lastPrice);
                    if (price == null) return;
                    await onSetBuyPrice(price);
                  },
                  child: Text(plan!.buyPrice == null ? "登记买入价" : "改买入价 ${plan!.buyPrice!.toStringAsFixed(2)}"),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

Future<double?> _askBuyPrice(BuildContext context, double initial) async {
  final controller = TextEditingController(text: initial.toStringAsFixed(2));
  final result = await showDialog<double>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text("登记买入价"),
      content: TextField(
        controller: controller,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        decoration: const InputDecoration(labelText: "成交价（元）"),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text("取消")),
        FilledButton(
          onPressed: () {
            final value = double.tryParse(controller.text.trim());
            Navigator.pop(context, value);
          },
          child: const Text("保存"),
        ),
      ],
    ),
  );
  controller.dispose();
  return result;
}
