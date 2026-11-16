import 'package:flutter/material.dart';

import '../../api_client.dart';
import '../theme/diya_tokens.dart';
import 'error_note.dart';

/// Owner dashboard: model, knowledge, memories, storage, voice status.
class AdminDialog extends StatefulWidget {
  const AdminDialog({required this.api, super.key});

  final DiyaApiClient api;

  @override
  State<AdminDialog> createState() => _AdminDialogState();
}

class _AdminDialogState extends State<AdminDialog> {
  Map<String, dynamic>? _data;
  List<Map<String, dynamic>> _softwareEvents = [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final results = await Future.wait([
        widget.api.get('/admin/overview'),
        widget.api.get('/admin/software-log?limit=20'),
      ]);
      if (mounted) {
        setState(() {
          _data = results[0];
          _softwareEvents = (results[1]['entries'] as List? ?? [])
              .whereType<Map>()
              .map((entry) => Map<String, dynamic>.from(entry))
              .toList();
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  Future<void> _recordUpdate() async {
    final controller = TextEditingController();
    final summary = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Record a software update'),
        content: TextField(
          controller: controller,
          autofocus: true,
          minLines: 3,
          maxLines: 6,
          maxLength: 1200,
          decoration: const InputDecoration(
            hintText: 'Describe what changed in Diya',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save update'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (summary == null || summary.isEmpty) return;
    try {
      await widget.api.post('/admin/software-log', {
        'category': 'update',
        'summary': summary,
      });
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.sizeOf(context).width;
    final learning = _data?['web_learning'] as Map?;
    final indexedBytes = (learning?['indexed_unique_text_bytes'] as num?)?.toInt() ?? 0;
    final thresholdBytes = (learning?['threshold_bytes'] as num?)?.toInt() ?? 250000000;
    final learningStatus = learning?['threshold_reached'] == true
        ? 'Review threshold reached; no training has started'
        : '${(indexedBytes / 1000000).toStringAsFixed(1)} / ${(thresholdBytes / 1000000).toStringAsFixed(0)} MB indexed';
    final Widget content;
    if (_data == null && _error == null) {
      content = const Padding(
        padding: EdgeInsets.all(DiyaSpacing.s5),
        child: Center(child: CircularProgressIndicator()),
      );
    } else if (_error != null) {
      content = Padding(
        padding: const EdgeInsets.all(DiyaSpacing.s5),
        child: ErrorNote(message: _error!),
      );
    } else {
      content = SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: Text(
                'Signed in as ${_data!['owner'] ?? 'owner'}',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ),
            const SizedBox(height: DiyaSpacing.s4),
            Wrap(
              spacing: DiyaSpacing.s2,
              runSpacing: DiyaSpacing.s2,
              children: [
                _StatusCard(label: 'Model', value: _data!['model']),
                _StatusCard(
                  label: 'Knowledge',
                  value: '${_data!['indexed_chunks'] ?? 0} pieces',
                ),
                _StatusCard(label: 'Web learning', value: learningStatus),
                _StatusCard(
                  label: 'Memories',
                  value: '${_data!['memories'] ?? 0} saved',
                ),
                _StatusCard(
                  label: 'Conversations',
                  value: '${_data!['conversations'] ?? 0}',
                ),
                _StatusCard(label: 'Storage', value: _data!['storage']),
                _StatusCard(
                  label: 'Voice output',
                  value: _data!['voice_output'],
                ),
                _StatusCard(label: 'Voice input', value: _data!['voice_input']),
              ],
            ),
            const SizedBox(height: DiyaSpacing.s5),
            Align(
              alignment: Alignment.centerLeft,
              child: Text(
                'Software activity log',
                style: Theme.of(context).textTheme.titleSmall,
              ),
            ),
            if (_softwareEvents.isEmpty)
              const Align(
                alignment: Alignment.centerLeft,
                child: Padding(
                  padding: EdgeInsets.symmetric(vertical: DiyaSpacing.s3),
                  child: Text('No activity has been recorded yet.'),
                ),
              )
            else
              ..._softwareEvents.take(8).map((entry) {
                final timestamp = entry['timestamp']?.toString() ?? '';
                return ListTile(
                  contentPadding: EdgeInsets.zero,
                  dense: true,
                  leading: const Icon(Icons.history, size: 18),
                  title: Text(
                    entry['summary']?.toString() ?? '',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  subtitle: Text(
                    '${entry['category'] ?? 'activity'} · '
                    '${timestamp.replaceFirst('T', ' ').replaceFirst('Z', ' UTC')}',
                  ),
                );
              }),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: _recordUpdate,
                icon: const Icon(Icons.add, size: 18),
                label: const Text('Record software update'),
              ),
            ),
          ],
        ),
      );
    }

    return AlertDialog(
      title: Text(
        'Diya owner status',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      content: SizedBox(
        width: screenWidth < 560 ? screenWidth - 80 : 480,
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * 0.72,
          ),
          child: content,
        ),
      ),
      actions: [
        TextButton(onPressed: _load, child: const Text('Refresh status')),
        FilledButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Done'),
        ),
      ],
    );
  }
}

class _StatusCard extends StatelessWidget {
  const _StatusCard({required this.label, required this.value});

  final String label;
  final dynamic value;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return SizedBox(
      width: 205,
      child: Container(
        padding: const EdgeInsets.all(DiyaSpacing.s3),
        decoration: BoxDecoration(
          color: c.surfaceHigh,
          border: Border.all(color: c.border),
          borderRadius: BorderRadius.circular(DiyaSpacing.rSm + 1),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              style: Theme.of(context).textTheme.bodySmall
                  ?.copyWith(fontSize: 11),
            ),
            const SizedBox(height: 5),
            Text(
              value?.toString() ?? 'Unknown',
              style: TextStyle(
                color: c.text,
                fontWeight: FontWeight.w600,
                fontSize: 13,
              ),
              overflow: TextOverflow.ellipsis,
              maxLines: 2,
            ),
          ],
        ),
      ),
    );
  }
}
