import "package:flutter/material.dart";

class ProgressBanner extends StatelessWidget {
  const ProgressBanner({
    super.key,
    required this.busy,
    required this.message,
    this.current,
    this.total,
    this.lastCheck,
  });

  final bool busy;
  final String? message;
  final int? current;
  final int? total;
  final DateTime? lastCheck;

  @override
  Widget build(BuildContext context) {
    if (!busy && (message == null || message!.isEmpty)) {
      return const SizedBox.shrink();
    }
    final scheme = Theme.of(context).colorScheme;
    final hasFraction = busy && current != null && total != null && total! > 0;
    final value = hasFraction ? (current!.clamp(0, total!) / total!) : null;

    return Material(
      color: busy ? scheme.primaryContainer : scheme.surfaceContainerHighest,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (busy) ...[
                  SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.2,
                      color: scheme.onPrimaryContainer,
                    ),
                  ),
                  const SizedBox(width: 10),
                ],
                Expanded(
                  child: Text(
                    message ?? "处理中…",
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: busy ? scheme.onPrimaryContainer : null,
                      fontWeight: busy ? FontWeight.w600 : FontWeight.w500,
                      height: 1.35,
                    ),
                  ),
                ),
                if (hasFraction)
                  Text(
                    "$current/$total",
                    style: Theme.of(context).textTheme.labelLarge?.copyWith(
                      color: scheme.onPrimaryContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
              ],
            ),
            if (busy) ...[
              const SizedBox(height: 10),
              ClipRRect(
                borderRadius: BorderRadius.circular(99),
                child: LinearProgressIndicator(
                  value: value,
                  minHeight: 6,
                  backgroundColor: scheme.onPrimaryContainer.withValues(alpha: 0.15),
                  color: scheme.primary,
                ),
              ),
              if (!hasFraction) ...[
                const SizedBox(height: 6),
                Text(
                  "邮箱读取和分析可能需要一两分钟，请稍候",
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: scheme.onPrimaryContainer.withValues(alpha: 0.8),
                  ),
                ),
              ],
            ] else if (lastCheck != null) ...[
              const SizedBox(height: 4),
              Text(
                "上次检查：$lastCheck",
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
