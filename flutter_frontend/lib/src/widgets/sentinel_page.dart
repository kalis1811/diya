import 'package:flutter/material.dart';

import '../../api_client.dart';
import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'error_note.dart';

/// Diya Sentinel dashboard: read-only monitoring status, owner decisions and
/// authorized-assessment controls. Every change is an explicit owner action.
class SentinelPage extends StatefulWidget {
  const SentinelPage({required this.api, this.onBack, super.key});

  final DiyaApiClient api;
  final VoidCallback? onBack;

  @override
  State<SentinelPage> createState() => _SentinelPageState();
}

class _SentinelPageState extends State<SentinelPage> {
  static const _levels = {
    'guardian': 'Guardian',
    'active_defense': 'Active defense',
    'incident_response': 'Incident response',
  };
  static const _levelHints = {
    'guardian': 'Detect and notify. No automated changes.',
    'active_defense': 'Propose fixes that wait for your approval.',
    'incident_response': 'Propose fixes and preserve evidence aggressively.',
  };
  static const _tools = ['nmap', 'semgrep', 'trivy', 'yara', 'zap'];
  static const _toolsNeedingRules = {'semgrep', 'yara'};
  static const _findingStatusActions = {
    'dismissed': 'Dismiss',
    'false_positive': 'False positive',
    'investigating': 'Mark investigating',
    'resolved': 'Mark resolved',
  };
  static const _findingStatusLabels = {
    'dismissed': 'Dismissed',
    'false_positive': 'False positive',
    'investigating': 'Investigating',
    'resolved': 'Resolved',
  };

  bool _loading = true;
  String? _error;
  String? _notice;
  Map<String, dynamic> _status = const {};
  List<Map<String, dynamic>> _notifications = const [];
  List<Map<String, dynamic>> _incidents = const [];
  List<Map<String, dynamic>> _findings = const [];
  List<Map<String, dynamic>> _actions = const [];
  List<Map<String, dynamic>> _assessments = const [];
  List<Map<String, dynamic>> _suggestions = const [];
  List<Map<String, dynamic>> _exceptions = const [];
  final Set<String> _busy = {};
  int _loadSeq = 0;
  String _tool = 'nmap';
  bool _authorized = false;
  final TextEditingController _target = TextEditingController(
    text: '127.0.0.1',
  );
  final TextEditingController _config = TextEditingController();

  bool get _stopped => _status['automation'] == 'stopped';
  bool get _enabled => _status['enabled'] == true;
  bool get _scanning => _status['scan_running'] == true;
  bool get _toolNeedsRules => _toolsNeedingRules.contains(_tool);
  String get _level => _status['protection_level']?.toString() ?? 'guardian';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _target.dispose();
    _config.dispose();
    super.dispose();
  }

  List<Map<String, dynamic>> _rows(Map<String, dynamic> payload, String key) =>
      (payload[key] as List? ?? [])
          .whereType<Map>()
          .map((row) => Map<String, dynamic>.from(row))
          .toList();

  Future<void> _load({bool quiet = false}) async {
    final seq = ++_loadSeq;
    if (!quiet) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    final requests = <Future<Map<String, dynamic>>>[
      widget.api.sentinelStatus(),
      widget.api.sentinelNotifications(),
      widget.api.sentinelIncidents(),
      widget.api.sentinelFindings(limit: 10),
      widget.api.sentinelActions(limit: 200),
      widget.api.sentinelAssessments(),
      widget.api.sentinelLearning(),
      widget.api.sentinelAllowlist(),
    ];
    final failures = <String>[];
    final results = await Future.wait([
      for (final request in requests)
        () async {
          try {
            return await request;
          } catch (error) {
            failures.add(error.toString());
            return null;
          }
        }(),
    ]);
    // A newer refresh superseded this one; drop its late results.
    if (!mounted || seq != _loadSeq) return;
    setState(() {
      final status = results[0];
      if (status != null) _status = status;
      if (results[1] != null) {
        _notifications = _rows(results[1]!, 'notifications');
      }
      if (results[2] != null) _incidents = _rows(results[2]!, 'incidents');
      if (results[3] != null) _findings = _rows(results[3]!, 'events');
      if (results[4] != null) _actions = _rows(results[4]!, 'actions');
      if (results[5] != null) _assessments = _rows(results[5]!, 'assessments');
      if (results[6] != null) _suggestions = _rows(results[6]!, 'suggestions');
      if (results[7] != null) {
        _exceptions = _rows(
          results[7]!,
          'entries',
        ).where((row) => row['kind'] == 'finding').toList();
      }
      _loading = false;
      _error = failures.isEmpty
          ? null
          : 'Some sections could not load. ${failures.first}';
    });
  }

  Future<void> _refresh() async {
    if (_busy.contains('refresh')) return;
    setState(() {
      _busy.add('refresh');
      _notice = null;
    });
    try {
      await _load(quiet: true);
    } finally {
      if (mounted) setState(() => _busy.remove('refresh'));
    }
  }

  Future<void> _run(
    String key,
    Future<Map<String, dynamic>> Function() action,
    String notice,
  ) async {
    if (_busy.contains(key)) return;
    setState(() {
      _busy.add(key);
      _error = null;
    });
    try {
      await action();
      if (!mounted) return;
      setState(() => _notice = notice);
      await _load(quiet: true);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _busy.remove(key));
    }
  }

  Future<void> _showReport() async {
    setState(() => _error = null);
    try {
      final result = await widget.api.sentinelReport();
      if (!mounted) return;
      final markdown = result['markdown']?.toString() ?? '';
      await showDialog<void>(
        context: context,
        builder: (context) {
          final available = MediaQuery.sizeOf(context).width - 96;
          return AlertDialog(
            title: const Text("Today's security report"),
            content: SizedBox(
              width: available < 560 ? available : 560,
              child: SingleChildScrollView(
                child: SelectableText(
                  markdown.isEmpty ? 'No report data yet.' : markdown,
                  style: const TextStyle(fontSize: 13, height: 1.5),
                ),
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('Close'),
              ),
            ],
          );
        },
      );
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    }
  }

  Color _severityColor(DiyaColors c, Object? severity) =>
      switch (severity?.toString().toUpperCase()) {
        'CRITICAL' || 'HIGH' => c.danger,
        'MEDIUM' => c.warning,
        'LOW' => c.teal,
        _ => c.faint,
      };

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return ColoredBox(
      color: c.canvas,
      child: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : SingleChildScrollView(
                padding: const EdgeInsets.all(DiyaSpacing.s5),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 1040),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        _header(c),
                        if (_error != null) ...[
                          const SizedBox(height: DiyaSpacing.s4),
                          ErrorNote(
                            message: _error!,
                            onDismiss: () => setState(() => _error = null),
                          ),
                        ],
                        if (_notice != null) ...[
                          const SizedBox(height: DiyaSpacing.s4),
                          NoticeNote(
                            message: _notice!,
                            onDismiss: () => setState(() => _notice = null),
                          ),
                        ],
                        if (_stopped) ...[
                          const SizedBox(height: DiyaSpacing.s4),
                          const NoticeNote(message: 'Automated responses stopped'),
                        ],
                        const SizedBox(height: DiyaSpacing.s5),
                        _stats(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _protection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _notificationsSection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _incidentsSection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _actionsSection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _findingsSection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _learningSection(c),
                        const SizedBox(height: DiyaSpacing.s5),
                        _assessmentSection(c),
                      ],
                    ),
                  ),
                ),
              ),
      ),
    );
  }

  Widget _header(DiyaColors c) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            if (widget.onBack != null)
              IconButton(
                onPressed: widget.onBack,
                tooltip: 'Back to chat',
                icon: const Icon(Icons.arrow_back_rounded),
              ),
            Icon(Icons.shield_outlined, color: c.accentBright, size: 26),
            const SizedBox(width: DiyaSpacing.s3),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Sentinel',
                    style: TextStyle(
                      color: c.text,
                      fontSize: 24,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    'Read-only monitoring. Nothing changes on this PC without your approval.',
                    style: TextStyle(color: c.muted, fontSize: 12.5),
                  ),
                ],
              ),
            ),
            const SizedBox(width: DiyaSpacing.s3),
            _statusChip(c),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s4),
        Wrap(
          spacing: DiyaSpacing.s2,
          runSpacing: DiyaSpacing.s2,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            FilledButton.icon(
              onPressed: _scanning || _busy.contains('scan') ? null : _runScan,
              icon: const Icon(Icons.radar_rounded, size: 18),
              label: Text(_scanning ? 'Scanning…' : 'Run scan'),
            ),
            OutlinedButton.icon(
              onPressed: _busy.contains('toggle') ? null : _toggleMonitoring,
              icon: Icon(
                _enabled
                    ? Icons.pause_circle_outline_rounded
                    : Icons.play_circle_outline_rounded,
                size: 18,
              ),
              label: Text(_enabled ? 'Pause monitoring' : 'Resume monitoring'),
            ),
            OutlinedButton.icon(
              onPressed: _showReport,
              icon: const Icon(Icons.description_outlined, size: 18),
              label: const Text('Daily report'),
            ),
            OutlinedButton.icon(
              onPressed: _busy.contains('refresh') ? null : _refresh,
              icon: const Icon(Icons.refresh_rounded, size: 18),
              label: const Text('Refresh'),
            ),
            if (_stopped)
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: c.teal,
                  foregroundColor: c.canvas,
                ),
                onPressed: _busy.contains('stop') ? null : _releaseStop,
                icon: const Icon(Icons.settings_backup_restore_rounded, size: 18),
                label: const Text('Release stop'),
              )
            else
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: c.danger,
                  foregroundColor: Colors.white,
                ),
                onPressed: _busy.contains('stop') ? null : _engageStop,
                icon: const Icon(Icons.pan_tool_rounded, size: 18),
                label: const Text('Emergency stop'),
              ),
          ],
        ),
      ],
    );
  }

  Widget _statusChip(DiyaColors c) {
    final color = _stopped
        ? c.danger
        : _enabled
        ? c.teal
        : c.warning;
    final label = _stopped
        ? 'Automation stopped'
        : _enabled
        ? 'Monitoring on'
        : 'Monitoring off';
    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: DiyaSpacing.s3,
        vertical: 8,
      ),
      decoration: BoxDecoration(
        color: color.withValues(alpha: .1),
        border: Border.all(color: color.withValues(alpha: .35)),
        borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusDot(color: color, glow: _enabled && !_stopped),
          const SizedBox(width: DiyaSpacing.s2),
          Text(
            label,
            style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600),
          ),
        ],
      ),
    );
  }

  Future<void> _runScan() => _run(
    'scan',
    widget.api.sentinelRunScan,
    'Scan finished. New findings appear below.',
  );

  Future<void> _toggleMonitoring() => _run(
    'toggle',
    _enabled ? widget.api.sentinelDisable : widget.api.sentinelEnable,
    _enabled ? 'Monitoring paused.' : 'Monitoring resumed.',
  );

  Future<void> _engageStop() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Engage emergency stop?'),
        content: const Text(
          'Automated responses stop immediately. Monitoring and read-only '
          'scans continue. You can release the stop from this page.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Stop automation'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    await _run(
      'stop',
      widget.api.sentinelEmergencyStop,
      'Emergency stop engaged. Automated responses are disabled.',
    );
  }

  Future<void> _releaseStop() => _run(
    'stop',
    widget.api.sentinelReleaseEmergencyStop,
    'Emergency stop released.',
  );

  Widget _stats(DiyaColors c) {
    final severity = (_status['events_by_severity'] as Map?) ?? const {};
    final tiles = <(String, String)>[
      ('Threats recorded', '${_status['threat_count'] ?? 0}'),
      ('Open incidents', '${_status['open_incidents'] ?? 0}'),
      ('Critical alerts', '${_status['critical_alerts'] ?? 0}'),
      ('Unread alerts', '${_status['unread_notifications'] ?? 0}'),
      ('High severity', '${severity['HIGH'] ?? 0}'),
      ('Retention', '${_status['retention_days'] ?? 0} days'),
    ];
    return Wrap(
      spacing: DiyaSpacing.s3,
      runSpacing: DiyaSpacing.s3,
      children: [
        for (final tile in tiles) _statCard(c, tile.$1, tile.$2),
        _statCard(
          c,
          'Last scan',
          _shortTime(_status['last_scan']),
          wide: true,
        ),
      ],
    );
  }

  Widget _statCard(DiyaColors c, String label, String value, {bool wide = false}) {
    return Container(
      width: wide ? 300 : 164,
      padding: const EdgeInsets.all(DiyaSpacing.s4),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(color: c.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          MonoLabel(label, maxLines: 1),
          const SizedBox(height: DiyaSpacing.s2),
          Text(
            value,
            style: TextStyle(
              color: c.text,
              fontSize: 18,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }

  String _shortTime(Object? stamp) {
    final text = switch (stamp) {
      Map() => stamp['scanned_at']?.toString() ?? '',
      null => '',
      _ => stamp.toString(),
    };
    if (text.isEmpty) return 'Never';
    final parsed = DateTime.tryParse(text);
    if (parsed == null) return text;
    final local = parsed.toLocal();
    String two(int value) => value.toString().padLeft(2, '0');
    return '${local.year}-${two(local.month)}-${two(local.day)} '
        '${two(local.hour)}:${two(local.minute)}';
  }

  Widget _protection(DiyaColors c) {
    return _card(
      c,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Protection level',
            style: TextStyle(
              color: c.text,
              fontSize: 15,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            _levelHints[_level] ?? '',
            style: TextStyle(color: c.muted, fontSize: 12.5),
          ),
          const SizedBox(height: DiyaSpacing.s3),
          Wrap(
            spacing: DiyaSpacing.s2,
            runSpacing: DiyaSpacing.s2,
            children: [
              for (final entry in _levels.entries)
                ChoiceChip(
                  label: Text(entry.value),
                  selected: _level == entry.key,
                  onSelected: _busy.contains('level') || _level == entry.key
                      ? null
                      : (_) => _setLevel(entry.key, entry.value),
                ),
            ],
          ),
          const SizedBox(height: DiyaSpacing.s2),
          Text(
            'Proposed actions always wait for you. Windows Defender and Firewall '
            'are never disabled and protected system processes are never modified.',
            style: TextStyle(color: c.faint, fontSize: 11.5, height: 1.4),
          ),
        ],
      ),
    );
  }

  Future<void> _setLevel(String level, String label) => _run(
    'level',
    () => widget.api.sentinelSetProtectionLevel(level),
    'Protection level set to $label.',
  );

  Widget _notificationsSection(DiyaColors c) {
    final unread = _notifications.where((row) => row['read'] != true).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(child: _sectionTitle(c, 'Notifications')),
            if (unread > 0)
              TextButton(
                onPressed: _busy.contains('read')
                    ? null
                    : () => _run(
                        'read',
                        widget.api.sentinelMarkNotificationsRead,
                        'Notifications marked read.',
                      ),
                child: const Text('Mark all read'),
              ),
          ],
        ),
        if (_notifications.isEmpty)
          _empty(c, 'No alerts yet. Sentinel will notify you when something looks off.')
        else
          for (final row in _notifications)
            _notificationTile(c, row),
      ],
    );
  }

  Widget _notificationTile(DiyaColors c, Map<String, dynamic> row) {
    final color = _severityColor(c, row['severity']);
    final unread = row['read'] != true;
    return Container(
      margin: const EdgeInsets.only(bottom: DiyaSpacing.s2),
      padding: const EdgeInsets.all(DiyaSpacing.s3),
      decoration: BoxDecoration(
        color: unread ? color.withValues(alpha: .06) : c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(
          color: unread ? color.withValues(alpha: .3) : c.hairline,
        ),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _badge(c, row['severity']),
          const SizedBox(width: DiyaSpacing.s3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  row['title']?.toString() ?? 'Alert',
                  style: TextStyle(
                    color: c.text,
                    fontSize: 13.5,
                    fontWeight: unread ? FontWeight.w700 : FontWeight.w500,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  row['message']?.toString() ?? '',
                  style: TextStyle(color: c.muted, fontSize: 12, height: 1.4),
                ),
                const SizedBox(height: 4),
                MonoLabel(_shortTime(row['created_at']), uppercase: false),
              ],
            ),
          ),
          if (unread)
            IconButton(
              tooltip: 'Mark read',
              onPressed: _busy.contains('read')
                  ? null
                  : () => _run(
                      'read',
                      () => widget.api.sentinelMarkNotificationsRead([
                        row['id'].toString(),
                      ]),
                      'Notification marked read.',
                    ),
              icon: const Icon(Icons.done_rounded, size: 16),
            ),
        ],
      ),
    );
  }

  Widget _incidentsSection(DiyaColors c) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _sectionTitle(c, 'Open incidents'),
        if (_incidents.isEmpty)
          _empty(c, 'No incidents. A finding becomes an incident only after deterministic rules confirm it.')
        else
          for (final row in _incidents) _incidentTile(c, row),
      ],
    );
  }

  Widget _incidentTile(DiyaColors c, Map<String, dynamic> row) {
    final color = _severityColor(c, row['severity']);
    return Container(
      margin: const EdgeInsets.only(bottom: DiyaSpacing.s2),
      padding: const EdgeInsets.all(DiyaSpacing.s3),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(color: c.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              _badge(c, row['severity']),
              const SizedBox(width: DiyaSpacing.s2),
              Expanded(
                child: Text(
                  row['title']?.toString() ?? 'Incident',
                  style: TextStyle(
                    color: c.text,
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              Text(
                row['status']?.toString() ?? 'open',
                style: TextStyle(color: color, fontSize: 11.5),
              ),
            ],
          ),
          if ((row['summary']?.toString() ?? '').isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              row['summary'].toString(),
              style: TextStyle(color: c.muted, fontSize: 12, height: 1.4),
            ),
          ],
          const SizedBox(height: 4),
          MonoLabel(_shortTime(row['created_at']), uppercase: false),
        ],
      ),
    );
  }

  List<Map<String, dynamic>> get _visibleActions => _actions.where((row) {
    final status = row['status']?.toString();
    if (status == 'proposed' || status == 'approved' || status == 'failed') {
      return true;
    }
    return status == 'executed' && row['kind'] == 'quarantine_file';
  }).toList();

  Widget _actionsSection(DiyaColors c) {
    final actions = _visibleActions;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _sectionTitle(c, 'Response actions'),
        if (_stopped)
          _empty(
            c,
            'Automation is stopped; Execute stays disabled until you release '
            'the stop.',
          ),
        if (actions.isEmpty)
          _empty(c, 'Nothing waiting. Fixes are proposed only for high-confidence findings.')
        else
          for (final row in actions) _actionTile(c, row),
      ],
    );
  }

  Widget _actionTile(DiyaColors c, Map<String, dynamic> row) {
    final id = row['id'].toString();
    final status = row['status']?.toString() ?? 'proposed';
    final kind = row['kind']?.toString() ?? 'action';
    final color = switch (status) {
      'proposed' => c.warning,
      'approved' => c.accent,
      'executed' => c.teal,
      'failed' => c.danger,
      _ => c.faint,
    };
    final busy = _busy.any((key) => key.endsWith(id));
    void decide(
      String verb,
      Future<Map<String, dynamic>> Function(String) call,
      String notice,
    ) {
      _run('$verb-$id', () => call(id), notice);
    }

    return Container(
      margin: const EdgeInsets.only(bottom: DiyaSpacing.s2),
      padding: const EdgeInsets.all(DiyaSpacing.s3),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(color: c.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  row['reason']?.toString() ?? kind,
                  style: TextStyle(
                    color: c.text,
                    fontSize: 13.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              _badgeText(status, color),
            ],
          ),
          const SizedBox(height: 4),
          MonoLabel('$kind · ${row['target']}', uppercase: false, size: 11),
          if ((row['error']?.toString() ?? '').isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              row['error'].toString(),
              style: TextStyle(color: c.danger, fontSize: 11.5),
            ),
          ],
          const SizedBox(height: DiyaSpacing.s2),
          Wrap(
            spacing: DiyaSpacing.s2,
            runSpacing: DiyaSpacing.s2,
            children: [
              if (status == 'proposed') ...[
                FilledButton(
                  onPressed: busy
                      ? null
                      : () => decide(
                          'approve',
                          widget.api.approveSentinelAction,
                          'Action approved. Execute it when you are ready.',
                        ),
                  child: const Text('Approve'),
                ),
                OutlinedButton(
                  onPressed: busy
                      ? null
                      : () => decide(
                          'deny',
                          widget.api.denySentinelAction,
                          'Action denied.',
                        ),
                  child: const Text('Deny'),
                ),
              ],
              if (status == 'approved') ...[
                FilledButton(
                  onPressed: busy || _stopped
                      ? null
                      : () => decide(
                          'execute',
                          widget.api.executeSentinelAction,
                          'Action executed.',
                        ),
                  child: const Text('Execute'),
                ),
                OutlinedButton(
                  onPressed: busy
                      ? null
                      : () => decide(
                          'deny',
                          widget.api.denySentinelAction,
                          'Action denied.',
                        ),
                  child: const Text('Deny'),
                ),
              ],
              if (kind == 'quarantine_file' && status == 'executed')
                OutlinedButton(
                  onPressed: busy
                      ? null
                      : () => decide(
                          'restore',
                          widget.api.restoreSentinelAction,
                          'File restored after hash verification.',
                        ),
                  child: const Text('Restore'),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _findingsSection(DiyaColors c) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _sectionTitle(c, 'Recent findings'),
        if (_findings.isEmpty)
          _empty(c, 'No findings recorded yet.')
        else
          for (final row in _findings) _findingRow(c, row),
      ],
    );
  }

  Widget _findingRow(DiyaColors c, Map<String, dynamic> row) {
    final confidence = (row['confidence'] as num?)?.toDouble();
    final status = row['status']?.toString() ?? '';
    final busy = _busy.contains('finding:${row['id']}');
    return Container(
      margin: const EdgeInsets.only(bottom: DiyaSpacing.s1),
      padding: const EdgeInsets.symmetric(
        horizontal: DiyaSpacing.s3,
        vertical: DiyaSpacing.s2 + 2,
      ),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        border: Border.all(color: c.hairline),
      ),
      child: Row(
        children: [
          _badge(c, row['severity']),
          const SizedBox(width: DiyaSpacing.s2),
          Expanded(
            child: Text(
              row['title']?.toString() ?? row['rule_id']?.toString() ?? 'Finding',
              style: TextStyle(color: c.text, fontSize: 12.5),
            ),
          ),
          if ((row['subject']?.toString() ?? '').isNotEmpty) ...[
            const SizedBox(width: DiyaSpacing.s3),
            Flexible(
              child: Text(
                row['subject'].toString(),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: c.faint,
                  fontSize: 11,
                  fontFamily: DiyaType.mono,
                ),
              ),
            ),
          ],
          if (confidence != null) ...[
            const SizedBox(width: DiyaSpacing.s3),
            Text(
              '${(confidence * 100).round()}%',
              style: TextStyle(color: c.muted, fontSize: 11),
            ),
          ],
          if (row['verified'] == true) ...[
            const SizedBox(width: DiyaSpacing.s2),
            Icon(Icons.verified_outlined, size: 14, color: c.teal),
          ],
          if (_findingStatusLabels.containsKey(status)) ...[
            const SizedBox(width: DiyaSpacing.s2),
            _badgeText(_findingStatusLabels[status]!, c.muted),
          ],
          const SizedBox(width: DiyaSpacing.s1),
          PopupMenuButton<String>(
            tooltip: 'Finding status',
            enabled: !busy && (row['id']?.toString() ?? '').isNotEmpty,
            padding: EdgeInsets.zero,
            onSelected: (value) => _setFindingStatus(row, value),
            itemBuilder: (context) => [
              for (final entry in _findingStatusActions.entries)
                PopupMenuItem(value: entry.key, child: Text(entry.value)),
            ],
            child: Icon(Icons.more_horiz_rounded, size: 18, color: c.muted),
          ),
        ],
      ),
    );
  }

  Future<void> _setFindingStatus(Map<String, dynamic> row, String status) =>
      _run(
        'finding:${row['id']}',
        () => widget.api.sentinelSetFindingStatus(
          row['id'].toString(),
          status,
        ),
        'Finding marked ${_findingStatusLabels[status]!.toLowerCase()}.',
      );

  Widget _learningSection(DiyaColors c) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _sectionTitle(c, 'Learning'),
        Text(
          'Dismiss the same finding three times and Sentinel proposes an exact '
          'exception. Nothing is suppressed until you allowlist it here.',
          style: TextStyle(color: c.faint, fontSize: 11.5, height: 1.4),
        ),
        const SizedBox(height: DiyaSpacing.s2),
        if (_suggestions.isEmpty)
          _empty(c, 'No suggestions yet.')
        else
          for (final row in _suggestions) _suggestionRow(c, row),
        if (_exceptions.isNotEmpty) ...[
          const SizedBox(height: DiyaSpacing.s2),
          MonoLabel('Exact exceptions', maxLines: 1),
          const SizedBox(height: DiyaSpacing.s1),
          for (final row in _exceptions) _exceptionRow(c, row),
        ],
      ],
    );
  }

  Widget _suggestionRow(DiyaColors c, Map<String, dynamic> row) {
    final key = row['dedupe_key']?.toString() ?? '';
    final busy = _busy.contains('learn:$key');
    return Container(
      margin: const EdgeInsets.only(bottom: DiyaSpacing.s1),
      padding: const EdgeInsets.all(DiyaSpacing.s3),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        border: Border.all(color: c.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.school_outlined, size: 16, color: c.accentBright),
              const SizedBox(width: DiyaSpacing.s2),
              Expanded(
                child: Text(
                  '${row['rule_id']} · dismissed '
                  '${row['dismissal_count'] ?? 0}×',
                  style: TextStyle(color: c.text, fontSize: 12.5),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            row['subject']?.toString() ?? '',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: c.faint,
              fontSize: 11,
              fontFamily: DiyaType.mono,
            ),
          ),
          const SizedBox(height: DiyaSpacing.s2),
          Wrap(
            spacing: DiyaSpacing.s2,
            runSpacing: DiyaSpacing.s2,
            children: [
              OutlinedButton(
                onPressed: busy || key.isEmpty
                    ? null
                    : () => _acceptSuggestion(row),
                child: const Text('Allowlist exact match'),
              ),
              TextButton(
                onPressed: busy || key.isEmpty
                    ? null
                    : () => _ignoreSuggestion(row),
                child: const Text('Ignore 30 days'),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _exceptionRow(DiyaColors c, Map<String, dynamic> row) {
    final value = row['value']?.toString() ?? '';
    final busy = _busy.contains('exception:$value');
    return Row(
      children: [
        Expanded(
          child: Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: c.muted,
              fontSize: 11,
              fontFamily: DiyaType.mono,
            ),
          ),
        ),
        TextButton(
          onPressed: busy || value.isEmpty ? null : () => _removeException(value),
          child: const Text('Remove'),
        ),
      ],
    );
  }

  Future<void> _acceptSuggestion(Map<String, dynamic> row) async {
    final key = row['dedupe_key']?.toString() ?? '';
    if (key.isEmpty) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Add exact exception?'),
        content: Text(
          'Future occurrences of ${row['rule_id']} for '
          '${row['subject']} will not be recorded. You can remove the '
          'exception from this page.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Add exception'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    await _run(
      'learn:$key',
      () => widget.api.sentinelAcceptSuggestion(key),
      'Exact exception added. Matching findings are no longer recorded.',
    );
  }

  Future<void> _ignoreSuggestion(Map<String, dynamic> row) {
    final key = row['dedupe_key']?.toString() ?? '';
    return _run(
      'learn:$key',
      () => widget.api.sentinelIgnoreSuggestion(key),
      'Suggestion ignored for 30 days.',
    );
  }

  Future<void> _removeException(String value) => _run(
    'exception:$value',
    () => widget.api.sentinelRemoveAllowlist('finding', value),
    'Exception removed. Detection is restored.',
  );

  Widget _assessmentSection(DiyaColors c) {
    return _card(
      c,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Authorized security testing',
            style: TextStyle(
              color: c.text,
              fontSize: 15,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            'Runs only against targets you own or are authorized to test. '
            'Defaults to localhost; public targets must be on the allowlist.',
            style: TextStyle(color: c.muted, fontSize: 12.5, height: 1.4),
          ),
          const SizedBox(height: DiyaSpacing.s3),
          Wrap(
            spacing: DiyaSpacing.s3,
            runSpacing: DiyaSpacing.s3,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              SizedBox(
                width: 180,
                child: DropdownButtonFormField<String>(
                  initialValue: _tool,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Tool'),
                  items: [
                    for (final tool in _tools)
                      DropdownMenuItem(
                        value: tool,
                        enabled: tool != 'zap',
                        child: Text(
                          tool == 'zap'
                              ? 'zap (needs a running instance)'
                              : tool,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: (value) =>
                      setState(() => _tool = value ?? _tool),
                ),
              ),
              SizedBox(
                width: 240,
                child: TextField(
                  controller: _target,
                  onChanged: (_) => setState(() {}),
                  decoration: const InputDecoration(labelText: 'Target'),
                ),
              ),
              if (_toolNeedsRules)
                SizedBox(
                  width: 240,
                  child: TextField(
                    controller: _config,
                    onChanged: (_) => setState(() {}),
                    decoration: const InputDecoration(
                      labelText: 'Rules path (required)',
                    ),
                  ),
                ),
              FilledButton(
                onPressed: _canRunAssessment ? _runAssessment : null,
                child: Text(
                  _busy.contains('assessment')
                      ? 'Running…'
                      : 'Run assessment',
                ),
              ),
            ],
          ),
          if (_toolNeedsRules) ...[
            const SizedBox(height: 4),
            Text(
              '$_tool needs a local rules file or folder. Rules are never '
              'downloaded automatically.',
              style: TextStyle(color: c.faint, fontSize: 11.5),
            ),
          ],
          Material(
            color: Colors.transparent,
            child: CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: _authorized,
              onChanged: (value) =>
                  setState(() => _authorized = value == true),
              title: Text(
                'I confirm I am authorized to test this target',
                style: TextStyle(color: c.muted, fontSize: 12.5),
              ),
            ),
          ),
          if (_assessments.isNotEmpty) ...[
            const SizedBox(height: DiyaSpacing.s2),
            for (final row in _assessments)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${row['tool']} · ${row['target']} · '
                      '${row['status']} · '
                      '${(row['findings'] as List? ?? []).length} finding(s)',
                      style: TextStyle(color: c.faint, fontSize: 11.5),
                    ),
                    if ((row['detail']?.toString() ?? '').isNotEmpty)
                      Text(
                        row['detail'].toString(),
                        style: TextStyle(
                          color: row['status'] == 'ok' ? c.muted : c.danger,
                          fontSize: 11.5,
                        ),
                      ),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }

  bool get _canRunAssessment =>
      _authorized &&
      !_busy.contains('assessment') &&
      _target.text.trim().isNotEmpty &&
      (!_toolNeedsRules || _config.text.trim().isNotEmpty);

  Future<void> _runAssessment() => _run(
    'assessment',
    () => widget.api.runSentinelAssessment(
      tool: _tool,
      target: _target.text.trim(),
      config: _toolNeedsRules ? _config.text.trim() : null,
      authorized: _authorized,
    ),
    'Assessment finished. Results are listed below.',
  );

  Widget _sectionTitle(DiyaColors c, String text) {
    return Padding(
      padding: const EdgeInsets.only(bottom: DiyaSpacing.s2),
      child: Text(
        text,
        style: TextStyle(
          color: c.text,
          fontSize: 15,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }

  Widget _card(DiyaColors c, {required Widget child}) {
    return Container(
      padding: const EdgeInsets.all(DiyaSpacing.s4),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(color: c.hairline),
      ),
      child: child,
    );
  }

  Widget _badge(DiyaColors c, Object? severity) {
    if (severity == null || severity.toString().trim().isEmpty) {
      return _badgeText('—', c.faint, width: 74);
    }
    return _badgeText(
      severity.toString().toUpperCase(),
      _severityColor(c, severity),
      width: 74,
    );
  }

  Widget _badgeText(String text, Color color, {double? width}) {
    return Container(
      width: width,
      alignment: width == null ? null : Alignment.center,
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: .12),
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        border: Border.all(color: color.withValues(alpha: .3)),
      ),
      child: Text(
        text,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          color: color,
          fontSize: 9.5,
          fontWeight: FontWeight.w700,
          letterSpacing: .4,
        ),
      ),
    );
  }

  Widget _empty(DiyaColors c, String text) => Padding(
    padding: const EdgeInsets.only(bottom: DiyaSpacing.s2),
    child: Text(text, style: TextStyle(color: c.faint, fontSize: 12.5)),
  );
}
