import "package:flutter/material.dart";
import "package:url_launcher/url_launcher.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";

class NoticeTimeline extends StatelessWidget {
  const NoticeTimeline({
    super.key,
    required this.notices,
    required this.forecasts,
  });

  final List<PerformanceNotice> notices;
  final List<ProfitForecast> forecasts;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionTitle("近三年业绩公告"),
        if (forecasts.isNotEmpty) ...[
          SoftCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "最新预告 · ${forecasts.first.predictType}",
                  style: const TextStyle(fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 6),
                Text(
                  "${formatDay(forecasts.first.noticeDate)} · ${periodTitle(forecasts.first.reportDate)}",
                  style: const TextStyle(
                    color: AppColors.inkSoft,
                    fontSize: 12,
                  ),
                ),
                if ((forecasts.first.summary ?? forecasts.first.reason) !=
                    null) ...[
                  const SizedBox(height: 8),
                  Text(
                    clipText(
                      forecasts.first.summary ?? forecasts.first.reason!,
                      220,
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
        if (notices.isEmpty)
          const SoftCard(child: Text("近三年没有筛到定期报告、业绩预告或业绩快报。"))
        else
          for (final notice in notices.take(24))
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: SoftCard(
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 12,
                ),
                child: InkWell(
                  onTap: notice.url == null
                      ? null
                      : () => _open(context, notice.url!),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      _Category(notice.category),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              notice.title,
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              formatDay(notice.date),
                              style: const TextStyle(
                                fontSize: 12,
                                color: AppColors.inkSoft,
                              ),
                            ),
                            if ((notice.summary ?? "").isNotEmpty) ...[
                              const SizedBox(height: 6),
                              Text(
                                notice.summary!,
                                style: const TextStyle(height: 1.4),
                              ),
                            ],
                          ],
                        ),
                      ),
                      if (notice.url != null)
                        const Icon(
                          Icons.open_in_new,
                          size: 16,
                          color: AppColors.inkSoft,
                        ),
                    ],
                  ),
                ),
              ),
            ),
      ],
    );
  }

  Future<void> _open(BuildContext context, String url) async {
    try {
      final ok = await launchUrl(
        Uri.parse(url),
        mode: LaunchMode.externalApplication,
      );
      if (!ok && context.mounted) {
        _toast(context);
      }
    } catch (_) {
      if (context.mounted) _toast(context);
    }
  }

  void _toast(BuildContext context) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text("无法打开公告链接")));
  }
}

class _Category extends StatelessWidget {
  const _Category(this.label);

  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 52,
      alignment: Alignment.center,
      padding: const EdgeInsets.symmetric(vertical: 6),
      decoration: BoxDecoration(
        color: AppColors.tealSoft,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        label,
        style: const TextStyle(
          color: AppColors.teal,
          fontSize: 12,
          fontWeight: FontWeight.w800,
        ),
      ),
    );
  }
}
