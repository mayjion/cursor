import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/eastmoney_client.dart';
import '../../core/api/watchlist_repository.dart';
import '../../core/models/watch_stock.dart';
import '../../core/providers/etf_providers.dart';
import '../../core/providers/stock_providers.dart';
import '../../core/settings/app_strings.dart';
import '../../core/storage/watchlist_storage.dart';

class AddStockSheet extends ConsumerStatefulWidget {
  const AddStockSheet({super.key});

  @override
  ConsumerState<AddStockSheet> createState() => _AddStockSheetState();
}

class _AddStockSheetState extends ConsumerState<AddStockSheet> {
  final _controller = TextEditingController();
  String? _previewName;
  String? _indexName;
  AssetType _assetType = AssetType.stock;
  String? _error;
  bool _lookingUp = false;
  bool _saving = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  bool _isValidCode(String code) =>
      code.length == 6 && int.tryParse(code) != null;

  Future<void> _lookup() async {
    final code = _controller.text.trim();
    if (!_isValidCode(code)) {
      setState(() {
        _error = ref.read(appStringsProvider).isZh
            ? '请输入6位数字代码'
            : 'Enter 6-digit code';
        _previewName = null;
      });
      return;
    }
    setState(() {
      _lookingUp = true;
      _error = null;
    });
    try {
      final client = ref.read(eastmoneyClientProvider);
      final type = AssetType.fromCode(code);
      if (type == AssetType.etf) {
        final info = await client.fetchEtfInfo(code);
        if (info != null) {
          if (!mounted) return;
          setState(() {
            _previewName = info.name;
            _indexName = info.indexName;
            _assetType = AssetType.etf;
            _lookingUp = false;
          });
          return;
        }
      }
      final quote = await client.fetchStockQuote(code);
      if (!mounted) return;
      setState(() {
        _previewName = quote.name;
        _indexName = '';
        _assetType = type;
        _lookingUp = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is EastmoneyException
            ? e.message
            : (ref.read(appStringsProvider).isZh ? '查询名称失败' : 'Name lookup failed');
        _lookingUp = false;
      });
    }
  }

  Future<void> _add() async {
    final code = _controller.text.trim();
    if (!_isValidCode(code)) {
      setState(() {
        _error = ref.read(appStringsProvider).isZh
            ? '请输入6位数字代码'
            : 'Enter 6-digit code';
      });
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final existing = await WatchlistStorage.getByCode(code);
      if (existing != null) {
        if (mounted) {
          setState(() {
            _error = ref.read(appStringsProvider).alreadyInWatchlist;
            _saving = false;
          });
        }
        return;
      }
      final assetType =
          _previewName == null ? AssetType.fromCode(code) : _assetType;
      await WatchlistRepository.save(
        ref,
        code: code,
        name: _previewName ?? code,
        market: EastmoneyClient.marketFromCodeOrDefault(code),
        assetType: assetType,
        indexName: _indexName ?? '',
      );
      ref.invalidate(watchlistPayloadProvider);
      ref.invalidate(watchlistProvider);
      ref.invalidate(watchlistItemsProvider);
      ref.invalidate(etfWatchlistProvider);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = ref.read(appStringsProvider).isZh
              ? '加入自选失败，请重试'
              : 'Failed to add, please retry';
          _saving = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final strings = ref.watch(appStringsProvider);
    final busy = _lookingUp || _saving;
    return Padding(
      padding: EdgeInsets.only(
        left: 24,
        right: 24,
        top: 24,
        bottom: MediaQuery.paddingOf(context).bottom + 24,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            strings.addStock,
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          Text(
            strings.isZh
                ? '输入6位代码即可加入，名称可稍后自动补全'
                : 'Enter a 6-digit code to add. Name can be filled later.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _controller,
            decoration: InputDecoration(
              labelText: strings.stockCode,
              hintText: strings.etfCodeHint,
              border: const OutlineInputBorder(),
              suffixIcon: _lookingUp
                  ? const Padding(
                      padding: EdgeInsets.all(12),
                      child: SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                    )
                  : IconButton(
                      icon: const Icon(Icons.search),
                      onPressed: busy ? null : _lookup,
                    ),
            ),
            keyboardType: TextInputType.number,
            maxLength: 6,
            onSubmitted: (_) => _lookup(),
          ),
          if (_previewName != null) ...[
            const SizedBox(height: 8),
            Row(
              children: [
                const Icon(Icons.check_circle, color: Colors.green, size: 20),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '$_previewName${_assetType == AssetType.etf ? ' · ETF' : ''}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
              ],
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: 8),
            Text(_error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ],
          const SizedBox(height: 20),
          FilledButton(
            onPressed: _saving ? null : _add,
            child: _saving
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : Text(strings.addStock),
          ),
        ],
      ),
    );
  }
}
