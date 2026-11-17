import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../state/app_controller.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";
import "../company/company_screen.dart";

class Suggestion {
  const Suggestion(this.code, this.name, this.quoteId);
  final String code;
  final String name;
  final String quoteId;
}

const suggestions = [
  Suggestion("600519", "贵州茅台", "1.600519"),
  Suggestion("300750", "宁德时代", "0.300750"),
  Suggestion("000333", "美的集团", "0.000333"),
  Suggestion("600036", "招商银行", "1.600036"),
];

class MonitorScreen extends ConsumerWidget {
  const MonitorScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(appControllerProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text("析绩"),
        actions: [
          IconButton(
            tooltip: "扫描拐点",
            onPressed: state.watch.isEmpty || state.scanning
                ? null
                : () => ref.read(appControllerProvider.notifier).scan(),
            icon: state.scanning
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.radar),
          ),
        ],
      ),
      body: PageFrame(
        child: state.watch.isEmpty
            ? _Empty(ready: state.ready)
            : RefreshIndicator(
                onRefresh: () =>
                    ref.read(appControllerProvider.notifier).scan(),
                child: ListView.separated(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                  itemCount: state.watch.length + 1,
                  separatorBuilder: (_, index) => const SizedBox(height: 12),
                  itemBuilder: (context, index) {
                    if (index == 0) {
                      return const Text(
                        "监测最近三年的定期报告和主营构成，标出利润、毛利率和业务分支的转折。",
                        style: TextStyle(color: AppColors.inkSoft, height: 1.4),
                      );
                    }
                    final company = state.watch[index - 1];
                    return _WatchCard(
                      company: company,
                      snapshot: state.snapshots[company.code],
                      loading: state.loading.contains(company.code),
                    );
                  },
                ),
              ),
      ),
    );
  }
}

class _Empty extends ConsumerWidget {
  const _Empty({required this.ready});

  final bool ready;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!ready) return const Center(child: CircularProgressIndicator());
    return ListView(
      padding: const EdgeInsets.all(20),
      children: const [
        Text(
          "先加入要跟踪的公司",
          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
        ),
        SizedBox(height: 8),
        Text(
          "加入后会拉取近三年业绩公告、财务指标和产品/地区收入，并在出现拐点时提醒。",
          style: TextStyle(color: AppColors.inkSoft, height: 1.45),
        ),
        SizedBox(height: 16),
        _SuggestionList(),
      ],
    );
  }
}

class _SuggestionList extends ConsumerWidget {
  const _SuggestionList();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final item in suggestions)
          ActionChip(
            label: Text("${item.name}  ${item.code}"),
            onPressed: () => ref
                .read(appControllerProvider.notifier)
                .addCompany(
                  code: item.code,
                  name: item.name,
                  quoteId: item.quoteId,
                ),
          ),
      ],
    );
  }
}

class _WatchCard extends StatelessWidget {
  const _WatchCard({
    required this.company,
    required this.snapshot,
    required this.loading,
  });

  final WatchCompany company;
  final CompanySnapshot? snapshot;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    final latest = snapshot == null || snapshot!.periods.isEmpty
        ? null
        : snapshot!.periods.first;
    final latestTurns =
        snapshot?.inflections.where((item) => item.isLatest).take(2).toList() ??
        const [];
    return SoftCard(
      padding: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: () {
          Navigator.of(context).push(
            MaterialPageRoute(
              builder: (_) => CompanyScreen(code: company.code),
            ),
          );
        },
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      snapshot?.name ?? company.name,
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  if (snapshot != null) StanceChip(snapshot!.outlook.stance),
                  if (loading) ...[
                    const SizedBox(width: 8),
                    const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                  ],
                ],
              ),
              const SizedBox(height: 4),
              Text(
                "${company.code}  ${snapshot?.profile?.industry ?? ""}",
                style: const TextStyle(color: AppColors.inkSoft),
              ),
              if (latest != null) ...[
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: _Pair(
                        "营收",
                        formatYi(latest.revenue),
                        latest.revenueYoy,
                      ),
                    ),
                    Expanded(
                      child: _Pair(
                        "归母净利",
                        formatYi(latest.netProfit),
                        latest.profitYoy,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  latest.reportName,
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.inkSoft,
                  ),
                ),
              ] else if (!loading) ...[
                const SizedBox(height: 12),
                const Text("还没有拉到财务数据，下拉或点右上角重新扫描。"),
              ],
              if (latestTurns.isNotEmpty) ...[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final item in latestTurns)
                      Chip(
                        visualDensity: VisualDensity.compact,
                        label: Text(item.title),
                        avatar: Icon(
                          item.direction == InflectionDirection.up
                              ? Icons.trending_up
                              : Icons.trending_down,
                          size: 16,
                          color: directionColor(
                            item.direction == InflectionDirection.up,
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _Pair extends StatelessWidget {
  const _Pair(this.label, this.value, this.yoy);

  final String label;
  final String value;
  final double? yoy;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: const TextStyle(fontSize: 12, color: AppColors.inkSoft),
        ),
        Text(value, style: const TextStyle(fontWeight: FontWeight.w800)),
        YoyText(yoy),
      ],
    );
  }
}
