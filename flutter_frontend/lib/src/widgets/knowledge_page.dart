import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../api_client.dart';
import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'error_note.dart';

const _supportedExtensions = [
  'pdf',
  'txt',
  'md',
  'csv',
  'docx',
  'html',
  'htm',
  'json',
];

/// Shared knowledge-base browser used by the full page and the mobile sheet.
class KnowledgeBrowser extends StatefulWidget {
  const KnowledgeBrowser({
    required this.api,
    required this.onChanged,
    this.showHeader = true,
    this.scrollController,
    super.key,
  });

  final DiyaApiClient api;
  final VoidCallback onChanged;
  final bool showHeader;
  final ScrollController? scrollController;

  @override
  State<KnowledgeBrowser> createState() => _KnowledgeBrowserState();
}

class _KnowledgeBrowserState extends State<KnowledgeBrowser> {
  final _search = TextEditingController();
  List<Map<String, dynamic>> _files = [];
  bool _loading = true;
  bool _busy = false;
  int _chunks = 0;
  String _filter = 'All';
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  static const _noteExtensions = {'txt', 'md', 'csv', 'json', 'docx', 'html', 'htm'};

  List<Map<String, dynamic>> get _visibleFiles {
    final query = _search.text.trim().toLowerCase();
    return _files.where((file) {
      final name = file['name']?.toString() ?? '';
      if (query.isNotEmpty && !name.toLowerCase().contains(query)) return false;
      return _matchesFilter(name, _filter);
    }).toList();
  }

  static bool _matchesFilter(String name, String filter) {
    final extension = _extension(name);
    return switch (filter) {
      'PDFs' => extension == 'pdf',
      'Notes' => _noteExtensions.contains(extension),
      'Other' => extension != 'pdf' && !_noteExtensions.contains(extension),
      _ => true,
    };
  }

  static String _extension(String name) =>
      name.contains('.') ? name.split('.').last.toLowerCase() : '';

  Future<void> _load() async {
    try {
      final result = await widget.api.listKnowledge();
      if (!mounted) return;
      setState(() {
        _files = (result['files'] as List? ?? [])
            .whereType<Map>()
            .map((file) => Map<String, dynamic>.from(file))
            .toList();
        _chunks = result['indexed_chunks'] as int? ?? 0;
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = e.toString();
        });
      }
    }
  }

  Future<void> _add() async {
    if (_busy) return;
    final picked = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: _supportedExtensions,
    );
    if (picked.isEmpty || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.uploadKnowledge(picked.single);
      widget.onChanged();
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _remove(String filename) async {
    if (_busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Remove this document?'),
        content: Text(
          '“$filename” will be removed from Diya’s local knowledge base.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.removeKnowledge(filename);
      widget.onChanged();
      await _load();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final width = MediaQuery.sizeOf(context).width;
    final page = width >= 760;
    return CustomScrollView(
      controller: widget.scrollController,
      slivers: [
        SliverPadding(
          padding: EdgeInsets.fromLTRB(
            page ? DiyaSpacing.s6 : DiyaSpacing.s5,
            page ? DiyaSpacing.s5 : DiyaSpacing.s2,
            page ? DiyaSpacing.s6 : DiyaSpacing.s5,
            0,
          ),
          sliver: SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (widget.showHeader) ...[
                  _PageHeading(
                    files: _files.length,
                    chunks: _chunks,
                    busy: _busy,
                    onAdd: _add,
                  ),
                  const SizedBox(height: DiyaSpacing.s5),
                  _StatsRow(
                    files: _files.length,
                    chunks: _chunks,
                    loading: _loading,
                  ),
                  const SizedBox(height: DiyaSpacing.s4),
                ],
                _UploadCard(busy: _busy, onAdd: _add),
                const SizedBox(height: DiyaSpacing.s4),
                _SearchRow(
                  controller: _search,
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: DiyaSpacing.s3),
                _FilterRow(
                  active: _filter,
                  counts: {
                    for (final filter in const ['All', 'PDFs', 'Notes', 'Other'])
                      filter: _files
                          .where(
                            (f) => _matchesFilter(
                              f['name']?.toString() ?? '',
                              filter,
                            ),
                          )
                          .length,
                  },
                  onSelected: (value) => setState(() => _filter = value),
                ),
                if (_error != null) ...[
                  const SizedBox(height: DiyaSpacing.s3),
                  ErrorNote(message: _error!),
                ],
                const SizedBox(height: DiyaSpacing.s4),
              ],
            ),
          ),
        ),
        if (_loading)
          const SliverToBoxAdapter(
            child: Padding(
              padding: EdgeInsets.all(DiyaSpacing.s6),
              child: Center(child: CircularProgressIndicator()),
            ),
          )
        else if (_visibleFiles.isEmpty)
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(
              DiyaSpacing.s5,
              0,
              DiyaSpacing.s5,
              DiyaSpacing.s6,
            ),
            sliver: SliverToBoxAdapter(
              child: Container(
                padding: const EdgeInsets.all(DiyaSpacing.s5),
                decoration: BoxDecoration(
                  color: c.surface,
                  borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
                  border: Border.all(color: c.hairline),
                ),
                child: Row(
                  children: [
                    Icon(
                      _files.isEmpty
                          ? Icons.folder_open_rounded
                          : Icons.search_off_rounded,
                      color: c.faint,
                      size: 22,
                    ),
                    const SizedBox(width: DiyaSpacing.s3),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _files.isEmpty
                                ? 'No documents yet'
                                : 'No matches',
                            style: TextStyle(
                              color: c.text,
                              fontSize: 15,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            _files.isEmpty
                                ? 'Add a PDF, text, Markdown, CSV, DOCX, HTML, or JSON file to make it searchable in chats.'
                                : 'Nothing matches this search or filter.',
                            style: TextStyle(color: c.muted, fontSize: 13),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: DiyaSpacing.s3),
                    FilledButton.icon(
                      onPressed: _busy ? null : _add,
                      icon: const Icon(Icons.upload_file_rounded, size: 18),
                      label: const Text('Add files'),
                    ),
                  ],
                ),
              ),
            ),
          )
        else
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(
              DiyaSpacing.s5,
              0,
              DiyaSpacing.s5,
              DiyaSpacing.s6,
            ),
            sliver: SliverLayoutBuilder(
              builder: (context, constraints) {
                final available = constraints.crossAxisExtent;
                final columns = available >= 980
                    ? 3
                    : available >= 620
                    ? 2
                    : 1;
                return SliverGrid(
                  gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: columns,
                    crossAxisSpacing: DiyaSpacing.s3,
                    mainAxisSpacing: DiyaSpacing.s3,
                    mainAxisExtent: 168,
                  ),
                  delegate: SliverChildBuilderDelegate(
                    (context, index) => _DocumentCard(
                      file: _visibleFiles[index],
                      onRemove: _remove,
                    ),
                    childCount: _visibleFiles.length,
                  ),
                );
              },
            ),
          ),
      ],
    );
  }
}

class _PageHeading extends StatelessWidget {
  const _PageHeading({
    required this.files,
    required this.chunks,
    required this.busy,
    required this.onAdd,
  });

  final int files;
  final int chunks;
  final bool busy;
  final VoidCallback onAdd;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final ready = chunks > 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Icon(Icons.library_books_outlined, size: 14, color: c.faint),
            const SizedBox(width: 6),
            MonoLabel(
              'Local knowledge storage',
              color: c.muted,
              letterSpacing: 1.1,
            ),
            const SizedBox(width: DiyaSpacing.s3),
            StatusDot(color: ready ? c.teal : c.accentBright, size: 6, glow: ready),
            const SizedBox(width: 6),
            MonoLabel(
              ready ? 'Index ready' : 'Awaiting data',
              color: ready ? c.teal : c.accentBright,
              size: 10,
            ),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s3),
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Saved knowledge',
                    style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                      fontSize: 34,
                      letterSpacing: -.9,
                    ),
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  Text(
                    'Local model and saved data are used first; web research '
                    'can access the internet when requested or needed.',
                    style: TextStyle(color: c.muted, fontSize: 14, height: 1.5),
                  ),
                ],
              ),
            ),
            const SizedBox(width: DiyaSpacing.s4),
            FilledButton.icon(
              onPressed: busy ? null : onAdd,
              icon: busy
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.upload_file_rounded, size: 18),
              label: Text(busy ? 'Indexing…' : 'Upload document'),
            ),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s1),
        MonoLabel(
          '$files files · $chunks indexed pieces',
          color: c.faint,
          size: 10,
          letterSpacing: .8,
        ),
      ],
    );
  }
}

class _StatsRow extends StatelessWidget {
  const _StatsRow({
    required this.files,
    required this.chunks,
    required this.loading,
  });

  final int files;
  final int chunks;
  final bool loading;

  @override
  Widget build(BuildContext context) {
    final ready = chunks > 0;
    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 720;
        final itemWidth = wide
            ? (constraints.maxWidth - DiyaSpacing.s3 * 3) / 4
            : (constraints.maxWidth - DiyaSpacing.s3) / 2;
        return Wrap(
          spacing: DiyaSpacing.s3,
          runSpacing: DiyaSpacing.s3,
          children: [
            SizedBox(
              width: itemWidth,
              child: _StatCard(
                label: 'Local files',
                value: loading ? '—' : '$files',
                hint: files == 0 ? 'None yet' : 'On this machine',
                icon: Icons.folder_copy_outlined,
              ),
            ),
            SizedBox(
              width: itemWidth,
              child: _StatCard(
                label: 'Vector index',
                value: loading ? '—' : ready ? 'Ready' : 'Empty',
                hint: ready ? '$chunks chunks' : 'Awaiting data',
                icon: Icons.hub_outlined,
              ),
            ),
            SizedBox(
              width: itemWidth,
              child: _StatCard(
                label: 'Indexed chunks',
                value: loading ? '—' : '$chunks',
                hint: 'Searchable passages',
                icon: Icons.auto_awesome_motion_outlined,
              ),
            ),
            SizedBox(
              width: itemWidth,
              child: _StatCard(
                label: 'Search backend',
                value: loading ? '—' : 'Local',
                hint: 'No cloud calls',
                icon: Icons.shield_outlined,
              ),
            ),
          ],
        );
      },
    );
  }
}

class _StatCard extends StatelessWidget {
  const _StatCard({
    required this.label,
    required this.value,
    required this.hint,
    required this.icon,
  });

  final String label;
  final String value;
  final String hint;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Container(
      padding: const EdgeInsets.all(DiyaSpacing.s4),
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
                child: MonoLabel(label, color: c.faint, letterSpacing: 1),
              ),
              Icon(icon, size: 15, color: c.faint),
            ],
          ),
          const SizedBox(height: DiyaSpacing.s3),
          Text(
            value,
            style: TextStyle(
              color: c.text,
              fontSize: 22,
              fontWeight: FontWeight.w700,
              letterSpacing: -.4,
            ),
          ),
          const SizedBox(height: 2),
          Text(hint, style: TextStyle(color: c.faint, fontSize: 11.5)),
        ],
      ),
    );
  }
}

class _UploadCard extends StatelessWidget {
  const _UploadCard({required this.busy, required this.onAdd});

  final bool busy;
  final VoidCallback onAdd;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Container(
      padding: const EdgeInsets.all(DiyaSpacing.s4),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
        border: Border.all(color: c.hairline),
      ),
      child: Row(
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: c.accentSoft,
              borderRadius: BorderRadius.circular(DiyaSpacing.rSm + 2),
            ),
            child: Icon(Icons.note_add_outlined, color: c.accent, size: 21),
          ),
          const SizedBox(width: DiyaSpacing.s3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Add files to Diya’s local memory',
                  style: TextStyle(
                    color: c.text,
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 3),
                Text(
                  'Markdown, plain text, CSV, DOCX, HTML, JSON or research PDFs. '
                  'Files stay on this machine.',
                  style: TextStyle(color: c.muted, fontSize: 12.5, height: 1.4),
                ),
              ],
            ),
          ),
          const SizedBox(width: DiyaSpacing.s3),
          OutlinedButton.icon(
            onPressed: busy ? null : onAdd,
            icon: const Icon(Icons.folder_open_rounded, size: 17),
            label: const Text('Browse'),
          ),
        ],
      ),
    );
  }
}

class _SearchRow extends StatelessWidget {
  const _SearchRow({required this.controller, required this.onChanged});

  final TextEditingController controller;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: controller,
      builder: (context, value, child) => TextField(
        controller: controller,
        onChanged: onChanged,
        style: TextStyle(color: c.text, fontSize: 14),
        decoration: InputDecoration(
          hintText: 'Search saved documents or concepts…',
          hintStyle: TextStyle(color: c.faint, fontSize: 13.5),
          prefixIcon: Icon(Icons.search_rounded, color: c.faint, size: 20),
          suffixIcon: value.text.isEmpty
              ? Padding(
                  padding: const EdgeInsets.only(right: 12),
                  child: Center(
                    widthFactor: 1,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 7,
                        vertical: 3,
                      ),
                      decoration: BoxDecoration(
                        color: c.surfaceHigh,
                        borderRadius: BorderRadius.circular(6),
                        border: Border.all(color: c.hairline),
                      ),
                      child: MonoLabel(
                        'Ctrl F',
                        size: 9,
                        letterSpacing: .4,
                        color: c.faint,
                      ),
                    ),
                  ),
                )
              : IconButton(
                  tooltip: 'Clear search',
                  onPressed: () {
                    controller.clear();
                    onChanged('');
                  },
                  icon: Icon(Icons.close_rounded, size: 18, color: c.faint),
                ),
          filled: true,
          fillColor: c.surface,
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
            borderSide: BorderSide(color: c.hairline),
          ),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
            borderSide: BorderSide(color: c.hairline),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
            borderSide: BorderSide(color: c.accent),
          ),
        ),
      ),
    );
  }
}

class _FilterRow extends StatelessWidget {
  const _FilterRow({
    required this.active,
    required this.counts,
    required this.onSelected,
  });

  final String active;
  final Map<String, int> counts;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Wrap(
      spacing: DiyaSpacing.s2,
      runSpacing: DiyaSpacing.s2,
      children: [
        for (final filter in const ['All', 'PDFs', 'Notes', 'Other'])
          DiyaPill(
            onTap: () => onSelected(filter),
            background: active == filter ? c.tealSoft : c.surface,
            borderColor: active == filter
                ? c.teal.withValues(alpha: .35)
                : c.hairline,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  filter,
                  style: TextStyle(
                    color: active == filter ? c.teal : c.muted,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(width: 6),
                MonoLabel(
                  '${counts[filter] ?? 0}',
                  size: 10,
                  letterSpacing: .2,
                  color: active == filter ? c.teal : c.faint,
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _DocumentCard extends StatelessWidget {
  const _DocumentCard({required this.file, required this.onRemove});

  final Map<String, dynamic> file;
  final ValueChanged<String> onRemove;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final name = file['name']?.toString() ?? 'Unknown file';
    final bytes = file['size'] as int? ?? 0;
    final extension = name.contains('.')
        ? name.split('.').last.toUpperCase()
        : 'FILE';
    return Container(
      padding: const EdgeInsets.all(DiyaSpacing.s4),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
        border: Border.all(color: c.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 38,
                height: 38,
                decoration: BoxDecoration(
                  color: c.tealSoft,
                  borderRadius: BorderRadius.circular(DiyaSpacing.rSm + 2),
                ),
                child: Icon(
                  extension == 'PDF'
                      ? Icons.picture_as_pdf_outlined
                      : Icons.description_outlined,
                  color: c.teal,
                  size: 19,
                ),
              ),
              const Spacer(),
              PopupMenuButton<String>(
                tooltip: 'Document actions',
                onSelected: (action) {
                  if (action == 'remove') onRemove(name);
                },
                itemBuilder: (_) => const [
                  PopupMenuItem(
                    value: 'remove',
                    child: Text('Remove document'),
                  ),
                ],
                icon: Icon(Icons.more_horiz_rounded, color: c.muted, size: 18),
              ),
            ],
          ),
          const SizedBox(height: DiyaSpacing.s3),
          Text(
            name,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: c.text,
              fontSize: 14.5,
              height: 1.25,
              fontWeight: FontWeight.w600,
            ),
          ),
          const Spacer(),
          Row(
            children: [
              DiyaPill(
                padding: const EdgeInsets.symmetric(
                  horizontal: 8,
                  vertical: 3,
                ),
                background: c.surfaceHigh,
                child: MonoLabel(extension, size: 9, letterSpacing: .6),
              ),
              const SizedBox(width: 6),
              DiyaPill(
                padding: const EdgeInsets.symmetric(
                  horizontal: 8,
                  vertical: 3,
                ),
                background: c.tealSoft,
                borderColor: c.teal.withValues(alpha: .25),
                child: MonoLabel(
                  'In library',
                  size: 9,
                  letterSpacing: .6,
                  color: c.teal,
                ),
              ),
              const Spacer(),
              Text(
                _formatBytes(bytes),
                style: TextStyle(color: c.faint, fontSize: 11),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

String _formatBytes(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).ceil()} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

/// Full-surface knowledge view shown in the shell on wide layouts.
class KnowledgePage extends StatelessWidget {
  const KnowledgePage({
    required this.api,
    required this.onChanged,
    required this.onBack,
    super.key,
  });

  final DiyaApiClient api;
  final VoidCallback onChanged;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Container(
          height: 62,
          padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s5),
          decoration: BoxDecoration(
            color: DiyaTokens.of(context).canvas,
            border: Border(
              bottom: BorderSide(color: DiyaTokens.of(context).hairline),
            ),
          ),
          child: Row(
            children: [
              SoftIconButton(
                icon: Icons.arrow_back_rounded,
                tooltip: 'Back to chat',
                onPressed: onBack,
                diameter: 34,
              ),
              const SizedBox(width: DiyaSpacing.s2),
              MonoLabel('Saved knowledge', color: DiyaTokens.of(context).muted),
            ],
          ),
        ),
        Expanded(
          child: KnowledgeBrowser(api: api, onChanged: onChanged),
        ),
      ],
    );
  }
}
