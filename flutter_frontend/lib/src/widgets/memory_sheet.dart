import 'package:flutter/material.dart';

import '../../api_client.dart';
import '../theme/diya_tokens.dart';
import 'error_note.dart';
import 'sheet_scaffold.dart';

/// Bottom sheet for reviewing and curating what Diya remembers.
class MemorySheet extends StatefulWidget {
  const MemorySheet({required this.api, super.key});

  final DiyaApiClient api;

  @override
  State<MemorySheet> createState() => _MemorySheetState();
}

class _MemorySheetState extends State<MemorySheet> {
  final _text = TextEditingController();
  List<Map<String, dynamic>> _memories = [];
  bool _loading = true;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final result = await widget.api.get('/memory');
      if (mounted) {
        setState(() {
          _memories = (result['memories'] as List? ?? [])
              .cast<Map<String, dynamic>>();
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = e.toString();
        });
      }
    }
  }

  Future<void> _save() async {
    final value = _text.text.trim();
    if (value.isEmpty || _saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.api.post('/memory', {'text': value, 'kind': 'fact'});
      _text.clear();
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _forget(String id) async {
    try {
      await widget.api.delete('/memory/${Uri.encodeComponent(id)}');
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  Future<void> _edit(Map<String, dynamic> item) async {
    final controller = TextEditingController(
      text: item['text']?.toString() ?? '',
    );
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Edit saved memory'),
        content: TextField(
          controller: controller,
          autofocus: true,
          maxLength: 2000,
          minLines: 2,
          maxLines: 5,
          decoration: const InputDecoration(labelText: 'Memory text'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save changes'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value.isEmpty || value == item['text'] || !mounted) {
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.api.put(
        '/memory/${Uri.encodeComponent(item['id'].toString())}',
        {'text': value, 'kind': item['kind']?.toString() ?? 'fact'},
      );
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return DraggableScrollableSheet(
      initialChildSize: .75,
      minChildSize: .45,
      maxChildSize: .94,
      expand: false,
      builder: (context, scrollController) => SheetScaffold(
        title: 'Things Diya remembers',
        subtitle:
            'Review or remove facts, preferences, corrections, and answer '
            'examples Diya uses to adapt.',
        actions: [
          IconButton(
            tooltip: 'Close memories',
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.close_rounded),
          ),
        ],
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s5),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _text,
                      maxLength: 2000,
                      decoration: const InputDecoration(
                        hintText: 'Add a fact or preference',
                        counterText: '',
                      ),
                    ),
                  ),
                  const SizedBox(width: DiyaSpacing.s2),
                  IconButton.filled(
                    onPressed: _saving ? null : _save,
                    tooltip: 'Save memory',
                    icon: _saving
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.add_rounded),
                  ),
                ],
              ),
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s5),
                child: ErrorNote(message: _error!),
              ),
            const SizedBox(height: DiyaSpacing.s3),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _memories.isEmpty
                  ? Center(
                      child: Padding(
                        padding: const EdgeInsets.all(DiyaSpacing.s6),
                        child: Text(
                          'Nothing saved yet. Tell Diya "Remember that…" or say '
                          '"I prefer…" to save a lasting response preference.',
                          textAlign: TextAlign.center,
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                      ),
                    )
                  : ListView.separated(
                      controller: scrollController,
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s5,
                        0,
                        DiyaSpacing.s5,
                        DiyaSpacing.s6,
                      ),
                      itemCount: _memories.length,
                      separatorBuilder: (_, _) =>
                          Divider(height: 1, color: c.border),
                      itemBuilder: (context, index) {
                        final item = _memories[index];
                        final kind = item['kind']?.toString() ?? 'fact';
                        final baseLabel = kind == 'example'
                            ? 'liked answer example'
                            : kind;
                        final scope = item['scope']?.toString() ?? '';
                        final scopeLabel = scope.startsWith('topic:')
                            ? 'topic: ${scope.substring('topic:'.length)}'
                            : scope == 'global'
                            ? 'all answers'
                            : scope == 'question'
                            ? 'this question'
                            : '';
                        final kindLabel = scopeLabel.isEmpty || kind == 'fact'
                            ? baseLabel
                            : '$baseLabel · $scopeLabel';
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 10),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      item['text']?.toString() ?? '',
                                      style: TextStyle(
                                        color: c.text,
                                        fontSize: 13,
                                        height: 1.45,
                                      ),
                                    ),
                                    const SizedBox(height: 5),
                                    Text(
                                      kindLabel,
                                      style: TextStyle(
                                        color: c.teal,
                                        fontSize: 11,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              Column(
                                children: [
                                  TextButton(
                                    onPressed: _saving
                                        ? null
                                        : () => _edit(item),
                                    child: const Text('Edit'),
                                  ),
                                  TextButton(
                                    onPressed: _saving
                                        ? null
                                        : () => _forget(
                                            item['id']?.toString() ?? '',
                                          ),
                                    child: Text(
                                      'Forget',
                                      style: TextStyle(color: c.danger),
                                    ),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
