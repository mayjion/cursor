import "dart:async";
import "dart:io";
import "dart:ui";

import "package:flutter/widgets.dart";
import "package:flutter_foreground_task/flutter_foreground_task.dart";
import "package:shared_preferences/shared_preferences.dart";

import "../jobs/sync_job.dart";
import "../storage/app_store.dart";

const _statePathKey = "future_app_state_path";

void prepareResident() {
  FlutterForegroundTask.init(
    androidNotificationOptions: AndroidNotificationOptions(
      channelId: "future_app_mail",
      channelName: "邮箱跟踪",
      channelDescription: "常驻读取每日推荐邮件，并刷新自选收益率与短线提示",
      onlyAlertOnce: true,
    ),
    iosNotificationOptions: const IOSNotificationOptions(
      showNotification: true,
      playSound: false,
    ),
    foregroundTaskOptions: ForegroundTaskOptions(
      eventAction: ForegroundTaskEventAction.repeat(15 * 60 * 1000),
      autoRunOnBoot: true,
      autoRunOnMyPackageReplaced: true,
      allowWakeLock: true,
      allowWifiLock: true,
    ),
  );
}

Future<void> setResident(bool enabled) async {
  if (enabled) {
    if (await FlutterForegroundTask.isRunningService) {
      await FlutterForegroundTask.stopService();
    }
    await FlutterForegroundTask.requestNotificationPermission();
    if (Platform.isAndroid && !await FlutterForegroundTask.isIgnoringBatteryOptimizations) {
      await FlutterForegroundTask.requestIgnoreBatteryOptimization();
    }
    final result = await FlutterForegroundTask.startService(
      serviceTypes: const [ForegroundServiceTypes.dataSync],
      notificationTitle: "基本面跟踪开着",
      notificationText: "会定时读「每日推荐」并刷新自选",
      callback: residentCallback,
    );
    if (result is ServiceRequestFailure) {
      throw StateError("常驻任务没有启动：${result.error}");
    }
    return;
  }
  await FlutterForegroundTask.stopService();
}

@pragma("vm:entry-point")
void residentCallback() {
  WidgetsFlutterBinding.ensureInitialized();
  DartPluginRegistrant.ensureInitialized();
  FlutterForegroundTask.setTaskHandler(ResidentHandler());
}

class ResidentHandler extends TaskHandler {
  bool _running = false;

  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {
    await _tick();
  }

  @override
  void onRepeatEvent(DateTime timestamp) {
    unawaited(_tick());
  }

  Future<void> _tick() async {
    if (_running) return;
    _running = true;
    try {
      final prefs = await SharedPreferences.getInstance();
      final path = prefs.getString(_statePathKey);
      if (path == null) return;
      final store = AppStore(File(path), prefs);
      await store.load();
      if (!store.settings.resident || !store.settings.ready) return;
      final text = await syncMailbox(store);
      FlutterForegroundTask.updateService(
        notificationTitle: "基本面跟踪开着",
        notificationText: text,
      );
      FlutterForegroundTask.sendDataToMain(text);
    } catch (error) {
      FlutterForegroundTask.updateService(
        notificationTitle: "基本面跟踪开着",
        notificationText: "这一轮没有完成：$error",
      );
    } finally {
      _running = false;
    }
  }

  @override
  Future<void> onDestroy(DateTime timestamp, bool isTimeout) async {}
}
