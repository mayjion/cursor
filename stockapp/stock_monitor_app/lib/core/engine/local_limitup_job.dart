import '../background/foreground_scan.dart';
import '../limitup/limitup_pipeline.dart';
import '../notifications/notification_service.dart';
import '../storage/limitup_board_storage.dart';

/// 手机端涨停观察榜任务：跑完才写入缓存，UI 只读缓存。
class LocalLimitupJob {
  LocalLimitupJob._();

  static Future<Map<String, dynamic>> run({
    bool useForeground = true,
    bool notifyOnComplete = false,
    void Function(String message)? onProgress,
  }) async {
    final started = DateTime.now().toIso8601String();
    await LimitupBoardStorage.saveJob(
      LocalJobStatus(
        running: true,
        task: 'limitup',
        message: '正在筛选涨停观察榜…',
        startedAt: started,
      ),
    );
    if (useForeground) {
      await ForegroundScanNotifier.start('正在筛选涨停观察榜…');
    }
    final pipeline = LimitupPipeline();
    try {
      final payload = await pipeline.run(
        onProgress: (done, total, msg) {
          onProgress?.call(msg);
          LimitupBoardStorage.saveJob(
            LocalJobStatus(
              running: true,
              task: 'limitup',
              message: msg,
              startedAt: started,
            ),
          );
          if (useForeground) {
            ForegroundScanNotifier.update(msg);
          }
        },
      );
      await LimitupBoardStorage.savePayload(payload);
      await LimitupBoardStorage.saveJob(const LocalJobStatus());
      if (notifyOnComplete) {
        final stats = payload['stats'];
        final focusN =
            stats is Map ? (stats['focus_n'] as num?)?.toInt() ?? 0 : 0;
        final watchN =
            stats is Map ? (stats['watch_n'] as num?)?.toInt() ?? 0 : 0;
        await NotificationService.instance.showLimitupBoardAlert(
          focus: focusN,
          watch: watchN,
        );
      }
      return payload;
    } catch (e) {
      await LimitupBoardStorage.saveJob(
        LocalJobStatus(
          running: false,
          task: 'limitup',
          error: '$e',
        ),
      );
      rethrow;
    } finally {
      pipeline.close();
      if (useForeground) {
        await ForegroundScanNotifier.stop();
      }
    }
  }
}
