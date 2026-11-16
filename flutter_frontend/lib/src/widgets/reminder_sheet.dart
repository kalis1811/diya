import 'package:flutter/material.dart';

import 'dart:async';
import 'dart:convert';

import '../../api_client.dart';
import '../notifications/reminder_notifications.dart';
import '../theme/diya_tokens.dart';
import 'error_note.dart';
import 'sheet_scaffold.dart';

/// Create and manage reminders saved by Diya's caretaker API.
class ReminderSheet extends StatefulWidget {
  const ReminderSheet({required this.api, super.key});

  final DiyaApiClient api;

  @override
  State<ReminderSheet> createState() => _ReminderSheetState();
}

class _ReminderSheetState extends State<ReminderSheet> {
  final _objective = TextEditingController();
  List<Map<String, dynamic>> _tasks = [];
  bool _loading = true;
  bool _busy = false;
  Timer? _poller;
  DateTime _remindAt = DateTime.now().add(const Duration(hours: 1));
  String? _error;
  String? _taskStatus;

  @override
  void initState() {
    super.initState();
    _load();
    _poller = Timer.periodic(const Duration(seconds: 3), (_) {
      if (mounted) _load();
    });
  }

  @override
  void dispose() {
    _objective.dispose();
    _poller?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final response = await widget.api.get('/tasks');
      final tasks = (response['tasks'] as List? ?? [])
          .whereType<Map>()
          .map((task) => Map<String, dynamic>.from(task))
          .toList();
      await ReminderNotifications.instance.synchronize(
        tasks.where((task) => task['remind_at'] != null).toList(),
      );
      if (mounted) {
        setState(() {
          _tasks = tasks;
          _loading = false;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = '$error';
        });
      }
    }
  }

  List<Map<String, dynamic>> get _reminders =>
      _tasks.where((task) => task['remind_at'] != null).toList();

  List<Map<String, dynamic>> get _agentTasks => _tasks
      .where(
        (task) =>
            task['execution_plan'] is List &&
            (task['execution_plan'] as List).isNotEmpty,
      )
      .toList();

  Future<void> _planTask() async {
    final objective = _objective.text.trim();
    if (objective.isEmpty || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.post('/tasks/plan', {
        'objective': objective,
        'scope': 'Use read-only tools; ask before any other action.',
        'max_steps': 10,
      });
      _objective.clear();
      if (mounted) {
        setState(() => _taskStatus = 'Plan saved. Review it before running.');
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _runTask(Map<String, dynamic> task) async {
    final id = task['task_id']?.toString();
    if (id == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      var result = await widget.api.post(
        '/tasks/${Uri.encodeComponent(id)}/execute',
        {},
      );
      if (result['status'] == 'waiting_for_approval') {
        final requests = await widget.api.get(
          '/tasks/${Uri.encodeComponent(id)}/approvals',
        );
        for (final raw in requests['approvals'] as List? ?? []) {
          if (raw is! Map) continue;
          final approval = Map<String, dynamic>.from(raw);
          final args = approval['arguments'];
          if (!mounted) return;
          final accepted = await showDialog<bool>(
            context: context,
            builder: (context) => AlertDialog(
              title: const Text('Approve this task action?'),
              content: SingleChildScrollView(
                child: Text(
                  '${approval['description']}\n\nTool: ${approval['tool_name']}\n'
                  'Permission: ${approval['permission']}\nArguments: $args\n'
                  'Expected: ${approval['expected_output']}',
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('Decline'),
                ),
                FilledButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: const Text('Approve action'),
                ),
              ],
            ),
          );
          if (accepted != true) {
            throw const DiyaApiException(
              'Approval declined. The task remains paused.',
            );
          }
          await widget.api.post('/tasks/${Uri.encodeComponent(id)}/approve', {
            'step_id': approval['step_id'],
            'approval_digest': approval['approval_digest'],
          });
        }
        result = await widget.api.post(
          '/tasks/${Uri.encodeComponent(id)}/execute',
          {},
        );
      }
      final output = jsonEncode(result['results'] ?? const []).characters
          .take(1000)
          .toString();
      if (mounted) {
        setState(
          () => _taskStatus =
              'Task result: ${result['status']}. Tool output (untrusted data): $output',
        );
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _cancelTask(Map<String, dynamic> task) async {
    final id = task['task_id']?.toString();
    if (id == null) return;
    try {
      await widget.api.post('/tasks/${Uri.encodeComponent(id)}/cancel', {});
      if (mounted) setState(() => _taskStatus = 'Cancellation requested.');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    }
  }

  Future<void> _replanTask(Map<String, dynamic> task) async {
    final id = task['task_id']?.toString();
    if (id == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.post('/tasks/${Uri.encodeComponent(id)}/replan', {});
      if (mounted) {
        setState(
          () => _taskStatus = 'A safe replacement plan is ready for review.',
        );
      }
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _schedule(Map<String, dynamic> task) async {
    final id = task['task_id']?.toString();
    final timestamp = task['remind_at']?.toString();
    if (id == null ||
        timestamp == null ||
        const ['completed', 'failed', 'cancelled'].contains(task['status'])) {
      return;
    }
    await ReminderNotifications.instance.schedule(
      taskId: id,
      title: task['objective']?.toString() ?? 'You have a reminder',
      remindAt: DateTime.parse(timestamp),
    );
  }

  Future<void> _chooseTime() async {
    final now = DateTime.now();
    final day = await showDatePicker(
      context: context,
      initialDate: _remindAt.isBefore(now) ? now : _remindAt,
      firstDate: DateTime(now.year, now.month, now.day),
      lastDate: DateTime(now.year + 5),
    );
    if (day == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_remindAt),
    );
    if (time == null) return;
    final selected = DateTime(
      day.year,
      day.month,
      day.day,
      time.hour,
      time.minute,
    );
    if (!selected.isAfter(DateTime.now())) {
      setState(() => _error = 'Choose a time in the future.');
      return;
    }
    setState(() {
      _remindAt = selected;
      _error = null;
    });
  }

  Future<void> _add() async {
    final objective = _objective.text.trim();
    if (objective.isEmpty || _busy) return;
    if (!_remindAt.isAfter(DateTime.now())) {
      setState(() => _error = 'Choose a time in the future.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final task = await widget.api.post('/tasks', {
        'objective': objective,
        'scope': 'User-created reminder; no external action is authorized.',
        'remind_at': _remindAt.toUtc().toIso8601String(),
      });
      await _schedule(task);
      _objective.clear();
      if (mounted) await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _remove(Map<String, dynamic> task) async {
    final id = task['task_id']?.toString();
    if (id == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.delete('/tasks/${Uri.encodeComponent(id)}');
      await _load();
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _displayTime(String value) {
    final time = DateTime.parse(value).toLocal();
    final hour = time.hour % 12 == 0 ? 12 : time.hour % 12;
    final minute = time.minute.toString().padLeft(2, '0');
    final period = time.hour < 12 ? 'AM' : 'PM';
    return '${time.month}/${time.day}/${time.year} · $hour:$minute $period';
  }

  Widget _agentTile(Map<String, dynamic> task, Color accent) {
    final status = task['status']?.toString() ?? 'unknown';
    final steps = (task['execution_plan'] as List? ?? []).whereType<Map>();
    final canRun = const [
      'pending',
      'waiting_for_approval',
      'partially_completed',
    ].contains(status);
    final canReplan = const ['failed', 'partially_completed'].contains(status);
    final canCancel = const [
      'planning',
      'executing',
      'verifying',
    ].contains(status);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(DiyaSpacing.s3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              task['objective']?.toString() ?? 'Agent task',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            Text(
              'Status: $status · risk: ${task['plan_risk'] ?? 'unknown'} · complexity: ${task['plan_complexity'] ?? '-'}',
            ),
            ...steps.map((raw) {
              final step = Map<String, dynamic>.from(raw);
              final state =
                  (task['step_statuses'] as Map?)?[step['step_id']] ??
                  step['status'] ??
                  'pending';
              final proof =
                  ((task['step_verification'] as Map?)?[step['step_id']]
                          as Map?)?['evidence']
                      as List? ??
                  const [];
              return Padding(
                padding: const EdgeInsets.only(top: DiyaSpacing.s1),
                child: Text(
                  '• ${step['description'] ?? step['step_id']} — $state'
                  '${proof.isEmpty ? '' : ' · ${proof.join(', ')}'}',
                ),
              );
            }),
            ...((task['execution_log'] as List? ?? []).take(6).map((raw) {
              if (raw is! Map) return const SizedBox.shrink();
              final entry = Map<String, dynamic>.from(raw);
              return Text(
                'Log · ${entry['step_id'] ?? 'task'}: ${entry['state'] ?? 'event'} · '
                '${entry['duration_ms'] ?? 0} ms · ${entry['attempts'] ?? 0} attempt(s)'
                '${entry['error_type'] == null ? '' : ' · ${entry['error_type']}'}',
                style: Theme.of(context).textTheme.bodySmall,
              );
            })),
            const SizedBox(height: DiyaSpacing.s2),
            Wrap(
              spacing: DiyaSpacing.s2,
              children: [
                if (canRun)
                  OutlinedButton.icon(
                    onPressed: _busy ? null : () => _runTask(task),
                    icon: const Icon(Icons.play_arrow_rounded),
                    label: Text(
                      status == 'waiting_for_approval'
                          ? 'Review and continue'
                          : 'Run plan',
                    ),
                  ),
                if (canReplan)
                  OutlinedButton.icon(
                    onPressed: _busy ? null : () => _replanTask(task),
                    icon: const Icon(Icons.refresh_rounded),
                    label: const Text('Replan safely'),
                  ),
                if (canCancel)
                  OutlinedButton.icon(
                    onPressed: _busy ? null : () => _cancelTask(task),
                    icon: const Icon(Icons.stop_circle_outlined),
                    label: const Text('Cancel'),
                  ),
              ],
            ),
            if (task['verification_evidence'] is List &&
                (task['verification_evidence'] as List).isNotEmpty)
              Text(
                'Verified evidence: ${(task['verification_evidence'] as List).join(', ')}',
                style: TextStyle(color: accent),
              ),
          ],
        ),
      ),
    );
  }

  Widget _reminderTile(Map<String, dynamic> task, Color accent) {
    final active = !const [
      'completed',
      'failed',
      'cancelled',
    ].contains(task['status']);
    return ListTile(
      leading: Icon(
        active
            ? Icons.notifications_active_outlined
            : Icons.notifications_off_outlined,
        color: accent,
      ),
      title: Text(task['objective']?.toString() ?? 'Reminder'),
      subtitle: Text(
        '${_displayTime(task['remind_at'].toString())}${active ? '' : ' · ${task['status']}'}',
      ),
      trailing: IconButton(
        tooltip: 'Remove reminder',
        onPressed: _busy ? null : () => _remove(task),
        icon: const Icon(Icons.delete_outline_rounded),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = DiyaTokens.of(context);
    return DraggableScrollableSheet(
      initialChildSize: .78,
      minChildSize: .5,
      maxChildSize: .95,
      expand: false,
      builder: (context, scrollController) => SheetScaffold(
        title: 'Tasks and reminders',
        subtitle:
            'Windows can show scheduled alerts while this window is closed.',
        actions: [
          IconButton(
            tooltip: 'Refresh reminders',
            onPressed: _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
          IconButton(
            tooltip: 'Close reminders',
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.close_rounded),
          ),
        ],
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s5),
              child: Column(
                children: [
                  TextField(
                    controller: _objective,
                    maxLength: 1000,
                    decoration: const InputDecoration(
                      labelText: 'Describe an agent task or reminder',
                      hintText: 'Research three local solar installers',
                    ),
                    onSubmitted: (_) => _add(),
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: _chooseTime,
                          icon: const Icon(Icons.schedule_rounded),
                          label: Text(
                            _displayTime(_remindAt.toIso8601String()),
                          ),
                        ),
                      ),
                      const SizedBox(width: DiyaSpacing.s2),
                      FilledButton.icon(
                        onPressed: _busy ? null : _planTask,
                        icon: const Icon(Icons.auto_awesome_rounded),
                        label: const Text('Plan task'),
                      ),
                      const SizedBox(width: DiyaSpacing.s2),
                      IconButton.filledTonal(
                        tooltip: 'Save as reminder at this time',
                        onPressed: _busy ? null : _add,
                        icon: const Icon(Icons.notifications_active_outlined),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.all(DiyaSpacing.s3),
                child: ErrorNote(message: _error!),
              ),
            if (_taskStatus != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s3),
                child: Text(_taskStatus!, style: TextStyle(color: colors.teal)),
              ),
            const Divider(height: DiyaSpacing.s6),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _agentTasks.isEmpty && _reminders.isEmpty
                  ? Center(
                      child: Text(
                        'No agent tasks or reminders yet.',
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                    )
                  : ListView(
                      controller: scrollController,
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s2,
                        0,
                        DiyaSpacing.s2,
                        DiyaSpacing.s5,
                      ),
                      children: [
                        if (_agentTasks.isNotEmpty) ...[
                          Padding(
                            padding: const EdgeInsets.all(DiyaSpacing.s2),
                            child: Text(
                              'Agent plans',
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                          ),
                          ..._agentTasks.map(
                            (task) => _agentTile(task, colors.teal),
                          ),
                        ],
                        if (_reminders.isNotEmpty) ...[
                          const Divider(height: DiyaSpacing.s5),
                          Padding(
                            padding: const EdgeInsets.all(DiyaSpacing.s2),
                            child: Text(
                              'Reminders',
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                          ),
                          ..._reminders.map(
                            (task) => _reminderTile(task, colors.teal),
                          ),
                        ],
                      ],
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
