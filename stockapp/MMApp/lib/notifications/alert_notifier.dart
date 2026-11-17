import "package:flutter_local_notifications/flutter_local_notifications.dart";

class AlertNotifier {
  AlertNotifier._();

  static final instance = AlertNotifier._();

  final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  var ready = false;

  Future<void> init() async {
    const settings = InitializationSettings(
      android: AndroidInitializationSettings("@mipmap/ic_launcher"),
      linux: LinuxInitializationSettings(defaultActionName: "打开"),
    );
    try {
      await _plugin.initialize(settings);
      await _plugin
          .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin
          >()
          ?.requestNotificationsPermission();
      ready = true;
    } catch (_) {
      ready = false;
    }
  }

  Future<bool> show({
    required int id,
    required String title,
    required String body,
  }) async {
    if (!ready) return false;
    try {
      await _plugin.show(
        id,
        title,
        body,
        const NotificationDetails(
          android: AndroidNotificationDetails(
            "inflection",
            "业绩拐点",
            channelDescription: "监测公司最新财报出现的业绩拐点",
            importance: Importance.high,
            priority: Priority.high,
          ),
          linux: LinuxNotificationDetails(),
        ),
      );
      return true;
    } catch (_) {
      return false;
    }
  }
}
