import "dart:async";

import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../../format.dart";
import "../../models/models.dart";
import "../../state/app_controller.dart";
import "../../theme/app_theme.dart";
import "../../widgets/finance_widgets.dart";
import "../monitor/monitor_screen.dart";

class SearchScreen extends ConsumerStatefulWidget {
  const SearchScreen({super.key});

  @override
  ConsumerState<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends ConsumerState<SearchScreen> {
  final _controller = TextEditingController();
  Timer? _debounce;
  var _loading = false;
  var _error = "";
  List<SearchHit> _hits = const [];

  @override
  void dispose() {
    _debounce?.cancel();
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final watching = ref
        .watch(appControllerProvider)
        .watch
        .map((item) => item.code)
        .toSet();
    return Scaffold(
      appBar: AppBar(title: const Text("添加公司")),
      body: PageFrame(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          children: [
            TextField(
              controller: _controller,
              decoration: const InputDecoration(
                hintText: "输入代码或名称，如 茅台 / 600519",
                prefixIcon: Icon(Icons.search),
                filled: true,
                fillColor: AppColors.card,
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.all(Radius.circular(14)),
                  borderSide: BorderSide(color: AppColors.line),
                ),
              ),
              onChanged: _schedule,
              onSubmitted: _search,
            ),
            if (_loading)
              const Padding(
                padding: EdgeInsets.only(top: 16),
                child: LinearProgressIndicator(minHeight: 2),
              ),
            if (_error.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(
                  _error,
                  style: const TextStyle(color: AppColors.up),
                ),
              ),
            if (_hits.isEmpty && _controller.text.trim().isEmpty) ...[
              const SizedBox(height: 18),
              const Text(
                "可以直接加入这些公司",
                style: TextStyle(fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final item in suggestions)
                    ActionChip(
                      label: Text(item.name),
                      onPressed: watching.contains(item.code)
                          ? null
                          : () => _add(item.code, item.name, item.quoteId),
                    ),
                ],
              ),
            ],
            const SizedBox(height: 12),
            for (final hit in _hits)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: SoftCard(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 10,
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              hit.name,
                              style: const TextStyle(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            Text(
                              "${hit.code}  ${hit.market}",
                              style: const TextStyle(
                                color: AppColors.inkSoft,
                                fontSize: 12,
                              ),
                            ),
                          ],
                        ),
                      ),
                      watching.contains(hit.code)
                          ? const Text(
                              "已监测",
                              style: TextStyle(color: AppColors.inkSoft),
                            )
                          : FilledButton(
                              onPressed: () =>
                                  _add(hit.code, hit.name, hit.quoteId),
                              child: const Text("监测"),
                            ),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  void _schedule(String text) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 280), () => _search(text));
  }

  Future<void> _search(String text) async {
    final keyword = text.trim();
    if (RegExp(r"^\d{6}$").hasMatch(keyword)) {
      setState(() {
        _hits = [
          SearchHit(
            code: keyword,
            name: keyword,
            quoteId: guessQuoteId(keyword),
            market: exchangePrefix(keyword),
          ),
        ];
        _error = "";
      });
    }
    if (keyword.isEmpty) {
      setState(() {
        _hits = const [];
        _error = "";
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = "";
    });
    try {
      final hits = await ref
          .read(appControllerProvider.notifier)
          .search(keyword);
      if (!mounted) return;
      setState(() {
        _hits = hits.isEmpty && RegExp(r"^\d{6}$").hasMatch(keyword)
            ? [
                SearchHit(
                  code: keyword,
                  name: keyword,
                  quoteId: guessQuoteId(keyword),
                  market: exchangePrefix(keyword),
                ),
              ]
            : hits;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = "搜索暂时不可用";
      });
    }
  }

  Future<void> _add(String code, String name, String? quoteId) async {
    await ref
        .read(appControllerProvider.notifier)
        .addCompany(code: code, name: name, quoteId: quoteId);
  }
}
