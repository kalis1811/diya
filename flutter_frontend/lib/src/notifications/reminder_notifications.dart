import 'dart:io';

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/data/latest.dart' as tz_data;
import 'package:timezone/timezone.dart' as tz;

/// Windows Toast scheduler for saved Diya reminders.
/// Scheduled toasts are owned by Windows, so they can appear while the
/// Flutter window is closed.
class ReminderNotifications {
  ReminderNotifications._();

  static final ReminderNotifications instance = ReminderNotifications._();

  final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  final Map<String, String> _scheduled = {};
  bool _ready = false;

  Future<void> initialize() async {
    if (!Platform.isWindows || _ready) return;
    tz_data.initializeTimeZones();
    await _plugin.initialize(
      settings: const InitializationSettings(
        windows: WindowsInitializationSettings(
          appName: 'Diya',
          appUserModelId: 'com.kalis1811.diya',
          guid: 'a1a70625-98ad-4b6f-aece-e86814f3c8a0',
        ),
      ),
    );
    _ready = true;
  }

  Future<void> schedule({
    required String taskId,
    required String title,
    required DateTime remindAt,
  }) async {
    if (!Platform.isWindows) return;
    await initialize();
    final due = remindAt.toLocal();
    if (!due.isAfter(DateTime.now())) return;
    await _plugin.zonedSchedule(
      id: _stableId(taskId),
      title: 'Diya reminder',
      body: title,
      scheduledDate: tz.TZDateTime.from(due, tz.local),
      notificationDetails: const NotificationDetails(
        windows: WindowsNotificationDetails(),
      ),
      androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
      payload: taskId,
    );
  }

  Future<void> cancel(String taskId) async {
    if (!Platform.isWindows) return;
    await initialize();
    await _plugin.cancel(id: _stableId(taskId));
    _scheduled.remove(taskId);
  }

  Future<void> synchronize(List<Map<String, dynamic>> tasks) async {
    if (!Platform.isWindows) return;
    await initialize();
    final desired = <String, String>{};
    for (final task in tasks) {
      if (const ['completed', 'failed', 'cancelled'].contains(task['status'])) {
        continue;
      }
      final id = task['task_id']?.toString();
      final timestamp = task['remind_at']?.toString();
      if (id == null || timestamp == null) continue;
      final due = DateTime.parse(timestamp);
      if (!due.isAfter(DateTime.now())) continue;
      desired[id] = timestamp;
      if (_scheduled[id] == timestamp) continue;
      await schedule(
        taskId: id,
        title: task['objective']?.toString() ?? 'You have a reminder',
        remindAt: due,
      );
      _scheduled[id] = timestamp;
    }
    for (final removedId in _scheduled.keys.toList()) {
      if (!desired.containsKey(removedId)) await cancel(removedId);
    }
  }

  int _stableId(String value) {
    var hash = 0x811c9dc5;
    for (final unit in value.codeUnits) {
      hash = ((hash ^ unit) * 0x01000193) & 0x7fffffff;
    }
    return hash;
  }
}
