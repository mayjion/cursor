import "package:flutter/material.dart";

import "../format.dart";
import "../theme/app_theme.dart";

class PageFrame extends StatelessWidget {
  const PageFrame({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 980),
        child: child,
      ),
    );
  }
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key, this.trailing});

  final String text;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 22, bottom: 10),
      child: Row(
        children: [
          Container(
            width: 4,
            height: 16,
            margin: const EdgeInsets.only(right: 8),
            decoration: BoxDecoration(
              color: AppColors.teal,
              borderRadius: BorderRadius.circular(4),
            ),
          ),
          Expanded(
            child: Text(
              text,
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
            ),
          ),
          ?trailing,
        ],
      ),
    );
  }
}

class YoyText extends StatelessWidget {
  const YoyText(this.value, {super.key, this.style});

  final double? value;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    return Text(
      formatPct(value, signed: true),
      style: (style ?? const TextStyle(fontWeight: FontWeight.w700)).copyWith(
        color: yoyColor(value),
        fontFeatures: const [FontFeature.tabularFigures()],
      ),
    );
  }
}

class StanceChip extends StatelessWidget {
  const StanceChip(this.stance, {super.key});

  final String stance;

  @override
  Widget build(BuildContext context) {
    final color = stanceColor(stance);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(99),
      ),
      child: Text(
        stance,
        style: TextStyle(color: color, fontWeight: FontWeight.w800),
      ),
    );
  }
}

class SoftCard extends StatelessWidget {
  const SoftCard({super.key, required this.child, this.padding});

  final Widget child;
  final EdgeInsetsGeometry? padding;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: padding ?? const EdgeInsets.all(16),
        child: child,
      ),
    );
  }
}

class BulletList extends StatelessWidget {
  const BulletList(this.lines, {super.key});

  final List<String> lines;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final line in lines)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Padding(
                  padding: EdgeInsets.only(top: 7, right: 8),
                  child: Icon(Icons.circle, size: 6, color: AppColors.teal),
                ),
                Expanded(
                  child: Text(line, style: const TextStyle(height: 1.45)),
                ),
              ],
            ),
          ),
      ],
    );
  }
}
