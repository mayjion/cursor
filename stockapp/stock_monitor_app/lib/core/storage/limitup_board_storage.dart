import 'dart:convert';

import 'package:hive_flutter/hive_flutter.dart';

import '../limitup/limitup_config.dart';

const _boxName = 'limitup_board_cache';
const _payloadKey = 'payload';
const _jobKey = 'job';

class LocalJobStatus {
  const LocalJobStatus({
    this.running = false,
    this.task = '',
    this.message = '',
    this.error = '',
    this.startedAt,
  });

  final bool running;
  final String task;
  final String message;
  final String error;
  final String? startedAt;

  LocalJobStatus copyWith({
    bool? running,
    String? task,
    String? message,
    String? error,
    String? startedAt,
  }) {
    return LocalJobStatus(
      running: running ?? this.running,
      task: task ?? this.task,
      message: message ?? this.message,
      error: error ?? this.error,
      startedAt: startedAt ?? this.startedAt,
    );
  }

  Map<String, dynamic> toJson() => {
        'running': running,
        'task': task,
        'message': message,
        'error': error,
        'started_at': startedAt,
      };

  factory LocalJobStatus.fromJson(Map<String, dynamic>? json) {
    if (json == null) return const LocalJobStatus();
    return LocalJobStatus(
      running: json['running'] == true,
      task: '${json['task'] ?? ''}',
      message: '${json['message'] ?? ''}',
      error: '${json['error'] ?? ''}',
      startedAt: json['started_at']?.toString(),
    );
  }
}

class LimitupBoardStorage {
  static Box<String>? _box;

  static Future<void> ensureOpen() async {
    _box ??= await Hive.openBox<String>(_boxName);
  }

  static Future<void> savePayload(Map<String, dynamic> payload) async {
    await ensureOpen();
    await _box!.put(_payloadKey, jsonEncode(payload));
  }

  static Future<Map<String, dynamic>?> loadPayload() async {
    await ensureOpen();
    final raw = _box!.get(_payloadKey);
    if (raw == null) return null;
    try {
      return Map<String, dynamic>.from(jsonDecode(raw) as Map);
    } catch (_) {
      return null;
    }
  }

  static Future<Map<String, dynamic>> loadOrEmpty() async {
    return await loadPayload() ?? limitupConfig.emptyPayload();
  }

  static Future<void> saveJob(LocalJobStatus status) async {
    await ensureOpen();
    await _box!.put(_jobKey, jsonEncode(status.toJson()));
  }

  static Future<LocalJobStatus> loadJob() async {
    await ensureOpen();
    final raw = _box!.get(_jobKey);
    if (raw == null) return const LocalJobStatus();
    try {
      return LocalJobStatus.fromJson(
        Map<String, dynamic>.from(jsonDecode(raw) as Map),
      );
    } catch (_) {
      return const LocalJobStatus();
    }
  }
}
