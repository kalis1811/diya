import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api_client.dart';
import '../theme/diya_tokens.dart';
import 'error_note.dart';
import 'sheet_scaffold.dart';

/// Gmail search/draft tools and user-confirmed WhatsApp handoff.
class IntegrationsSheet extends StatefulWidget {
  const IntegrationsSheet({required this.api, super.key});

  final DiyaApiClient api;

  @override
  State<IntegrationsSheet> createState() => _IntegrationsSheetState();
}

class _IntegrationsSheetState extends State<IntegrationsSheet> {
  final _query = TextEditingController();
  final _to = TextEditingController();
  final _subject = TextEditingController();
  final _emailBody = TextEditingController();
  final _phone = TextEditingController();
  final _whatsAppBody = TextEditingController();
  Map<String, dynamic> _gmail = const {};
  Map<String, dynamic> _calendar = const {};
  List<Map<String, dynamic>> _messages = [];
  List<Map<String, dynamic>> _events = [];
  final Map<String, String> _explanations = {};
  final Set<String> _explaining = {};
  bool _loading = true;
  bool _busy = false;
  String? _error;
  String? _notice;

  bool get _connected => _gmail['connected'] == true;
  bool get _configured => _gmail['configured'] == true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _query.dispose();
    _to.dispose();
    _subject.dispose();
    _emailBody.dispose();
    _phone.dispose();
    _whatsAppBody.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final result = await widget.api.get('/integrations');
      if (!mounted) return;
      setState(() {
        _gmail = Map<String, dynamic>.from(result['gmail'] as Map? ?? {});
        _calendar = Map<String, dynamic>.from(
          (_gmail['calendar'] as Map?) ?? {},
        );
        final whatsapp = Map<String, dynamic>.from(
          result['whatsapp'] as Map? ?? {},
        );
        final defaultPhone = whatsapp['default_phone']?.toString() ?? '';
        if (_phone.text.isEmpty && defaultPhone.isNotEmpty) {
          _phone.text = defaultPhone;
        }
        _loading = false;
        _error = null;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = '$error';
        });
      }
    }
  }

  Future<void> _connectGmail() async {
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final result = await widget.api.get('/integrations/gmail/authorize');
      final url = Uri.parse(result['authorization_url']?.toString() ?? '');
      if (!url.hasScheme ||
          !await launchUrl(url, mode: LaunchMode.externalApplication)) {
        throw const DiyaApiException(
          'Could not open Google sign-in in your browser.',
        );
      }
      if (mounted) {
        setState(
          () => _notice = 'Finish Google sign-in, then tap Refresh connection.',
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _loadEvents() async {
    if (_busy || _calendar['authorized'] != true) return;
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final result = await widget.api.get(
        '/integrations/calendar/events?days=7',
      );
      if (mounted) {
        setState(
          () => _events = (result['events'] as List? ?? [])
              .whereType<Map>()
              .map((event) => Map<String, dynamic>.from(event))
              .toList(),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _explainMessage(String id) async {
    if (_busy || _explaining.contains(id)) return;
    setState(() {
      _explaining.add(id);
      _error = null;
    });
    try {
      final path =
          '/integrations/gmail/messages/${Uri.encodeComponent(id)}/explain';
      final result = await widget.api.get(path);
      if (mounted) {
        setState(
          () => _explanations[id] =
              result['explanation']?.toString() ?? 'No explanation returned.',
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _explaining.remove(id));
    }
  }

  String _eventTime(String? value) {
    if (value == null || value.isEmpty) return 'Time not listed';
    final date = DateTime.tryParse(value);
    if (date == null) return value;
    if (!value.contains('T')) {
      return '${date.month}/${date.day}/${date.year} · All day';
    }
    final local = date.toLocal();
    final hour = local.hour % 12 == 0 ? 12 : local.hour % 12;
    final minute = local.minute.toString().padLeft(2, '0');
    return '${local.month}/${local.day} · $hour:$minute ${local.hour < 12 ? 'AM' : 'PM'}';
  }

  Future<void> _disconnectGmail() async {
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      await widget.api.delete('/integrations/gmail');
      _messages = [];
      await _load();
      if (mounted) setState(() => _notice = 'Gmail disconnected.');
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _searchMail() async {
    final query = _query.text.trim();
    if (query.isEmpty || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final path = Uri(
        path: '/integrations/gmail/search',
        queryParameters: {'q': query},
      ).toString();
      final result = await widget.api.get(path);
      if (mounted) {
        setState(
          () => _messages = (result['messages'] as List? ?? [])
              .whereType<Map>()
              .map((item) => Map<String, dynamic>.from(item))
              .toList(),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _saveDraft() async {
    if (_busy) return;
    if (_to.text.trim().isEmpty ||
        _subject.text.trim().isEmpty ||
        _emailBody.text.trim().isEmpty) {
      setState(() {
        _error =
            'Enter a recipient, subject, and message before saving the draft.';
        _notice = null;
      });
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final result = await widget.api.post('/integrations/gmail/drafts', {
        'to': _to.text.trim(),
        'subject': _subject.text.trim(),
        'body': _emailBody.text.trim(),
      });
      _to.clear();
      _subject.clear();
      _emailBody.clear();
      if (mounted) {
        setState(
          () => _notice =
              result['message']?.toString() ?? 'Draft saved in Gmail.',
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openWhatsApp() async {
    if (_busy) return;
    if (_phone.text.trim().isEmpty || _whatsAppBody.text.trim().isEmpty) {
      setState(() {
        _error = _phone.text.trim().isEmpty
            ? 'Enter a phone number before opening WhatsApp.'
            : 'Enter a message before opening WhatsApp.';
        _notice = null;
      });
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final result = await widget.api.post('/integrations/whatsapp/link', {
        'phone': _phone.text.trim(),
        'message': _whatsAppBody.text.trim(),
      });
      final url = Uri.parse(result['url']?.toString() ?? '');
      if (!await launchUrl(url, mode: LaunchMode.externalApplication)) {
        throw const DiyaApiException('Could not open WhatsApp.');
      }
      if (mounted) {
        setState(
          () => _notice = 'Review the message in WhatsApp and tap Send there.',
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = '$error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return DraggableScrollableSheet(
      initialChildSize: .9,
      minChildSize: .55,
      maxChildSize: .98,
      expand: false,
      builder: (context, scrollController) => SheetScaffold(
        title: 'Connections',
        subtitle: 'Google Calendar, Gmail, and WhatsApp connections.',
        actions: [
          IconButton(
            tooltip: 'Refresh connection',
            onPressed: _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
          IconButton(
            tooltip: 'Close connections',
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.close_rounded),
          ),
        ],
        child: Column(
          children: [
            if (_error != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(
                  DiyaSpacing.s5,
                  0,
                  DiyaSpacing.s5,
                  DiyaSpacing.s2,
                ),
                child: ErrorNote(message: _error!),
              ),
            if (_notice != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(
                  DiyaSpacing.s5,
                  0,
                  DiyaSpacing.s5,
                  DiyaSpacing.s2,
                ),
                child: NoticeNote(message: _notice!),
              ),
            Expanded(
              child: ListView(
                controller: scrollController,
                padding: const EdgeInsets.fromLTRB(
                  DiyaSpacing.s5,
                  0,
                  DiyaSpacing.s5,
                  DiyaSpacing.s7,
                ),
                children: [
                  _sectionTitle(context, Icons.mail_outline_rounded, 'Gmail'),
                  Text(
                    _loading
                        ? 'Checking Gmail setup…'
                        : _connected
                        ? 'Connected as ${_gmail['email'] ?? 'your Google account'}'
                        : (_gmail['setup']?.toString() ?? 'Not connected'),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  Wrap(
                    spacing: DiyaSpacing.s2,
                    runSpacing: DiyaSpacing.s2,
                    children: [
                      if (!_connected)
                        FilledButton.icon(
                          onPressed: _busy || !_configured
                              ? null
                              : _connectGmail,
                          icon: const Icon(Icons.link_rounded),
                          label: const Text('Connect Gmail'),
                        )
                      else ...[
                        OutlinedButton.icon(
                          onPressed: _busy ? null : _load,
                          icon: const Icon(Icons.refresh_rounded),
                          label: const Text('Refresh connection'),
                        ),
                        TextButton(
                          onPressed: _busy ? null : _disconnectGmail,
                          child: const Text('Disconnect'),
                        ),
                      ],
                    ],
                  ),
                  if (!_configured)
                    const Padding(
                      padding: EdgeInsets.only(top: DiyaSpacing.s2),
                      child: Text(
                        'Set BRAIN_GOOGLE_CLIENT_ID in Diya’s .env file and restart the API to enable Google sign-in.',
                      ),
                    ),
                  if (_connected) ...[
                    const SizedBox(height: DiyaSpacing.s5),
                    Text(
                      'Search your mailbox',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _query,
                            decoration: const InputDecoration(
                              labelText: 'Gmail search',
                              hintText: 'from:someone@example.com is:unread',
                            ),
                            onSubmitted: (_) => _searchMail(),
                          ),
                        ),
                        const SizedBox(width: DiyaSpacing.s2),
                        IconButton.filled(
                          onPressed: _busy ? null : _searchMail,
                          tooltip: 'Search Gmail',
                          icon: const Icon(Icons.search_rounded),
                        ),
                      ],
                    ),
                    for (final message in _messages)
                      _mailResult(context, message),
                    const SizedBox(height: DiyaSpacing.s5),
                    Text(
                      'Create a Gmail draft',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    TextField(
                      controller: _to,
                      keyboardType: TextInputType.emailAddress,
                      decoration: const InputDecoration(
                        labelText: 'To',
                        hintText: 'name@example.com',
                      ),
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    TextField(
                      controller: _subject,
                      decoration: const InputDecoration(labelText: 'Subject'),
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    TextField(
                      controller: _emailBody,
                      minLines: 3,
                      maxLines: 7,
                      decoration: const InputDecoration(labelText: 'Message'),
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    Align(
                      alignment: Alignment.centerRight,
                      child: FilledButton.icon(
                        onPressed: _busy ? null : _saveDraft,
                        icon: const Icon(Icons.save_outlined),
                        label: const Text('Save draft'),
                      ),
                    ),
                    Text(
                      'Diya saves this in Gmail Drafts. It does not send email.',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                  const Divider(height: DiyaSpacing.s7),
                  _sectionTitle(
                    context,
                    Icons.calendar_month_rounded,
                    'Google Calendar',
                  ),
                  Text(
                    _calendar['authorized'] == true
                        ? 'Read-only access is authorized. Diya can show events from the next 7 days.'
                        : (_calendar['setup']?.toString() ??
                              'Calendar access is not enabled.'),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  if (_calendar['authorized'] == true) ...[
                    Align(
                      alignment: Alignment.centerLeft,
                      child: OutlinedButton.icon(
                        onPressed: _busy ? null : _loadEvents,
                        icon: const Icon(Icons.refresh_rounded),
                        label: const Text('Load next 7 days'),
                      ),
                    ),
                    for (final event in _events) _calendarEvent(context, event),
                    if (_events.isEmpty)
                      Text(
                        'No events loaded yet.',
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                  ] else if (_connected) ...[
                    Align(
                      alignment: Alignment.centerLeft,
                      child: FilledButton.icon(
                        onPressed: _busy ? null : _connectGmail,
                        icon: const Icon(Icons.link_rounded),
                        label: const Text('Enable Calendar access'),
                      ),
                    ),
                    Text(
                      'Google will ask you to approve read-only calendar access. Gmail will remain connected.',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                  const Divider(height: DiyaSpacing.s7),
                  _sectionTitle(
                    context,
                    Icons.chat_outlined,
                    'Personal WhatsApp',
                  ),
                  Text(
                    'Diya can prepare a message and open WhatsApp for you to review. It cannot read personal chats or send the message for you.',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  TextField(
                    controller: _phone,
                    keyboardType: TextInputType.phone,
                    decoration: const InputDecoration(
                      labelText: 'Phone number',
                      hintText: '+14155550123',
                      helperText: 'Use country code; digits only, with optional leading +.',
                    ),
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  TextField(
                    controller: _whatsAppBody,
                    minLines: 3,
                    maxLines: 6,
                    decoration: const InputDecoration(labelText: 'Message'),
                  ),
                  const SizedBox(height: DiyaSpacing.s2),
                  Align(
                    alignment: Alignment.centerRight,
                    child: FilledButton.icon(
                      onPressed: _busy ? null : _openWhatsApp,
                      icon: const Icon(Icons.open_in_new_rounded),
                      label: const Text('Review in WhatsApp'),
                    ),
                  ),
                  const SizedBox(height: DiyaSpacing.s4),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _sectionTitle(BuildContext context, IconData icon, String title) =>
      Padding(
        padding: const EdgeInsets.only(
          top: DiyaSpacing.s3,
          bottom: DiyaSpacing.s2,
        ),
        child: Row(
          children: [
            Icon(icon, size: 19),
            const SizedBox(width: DiyaSpacing.s2),
            Text(title, style: Theme.of(context).textTheme.titleLarge),
          ],
        ),
      );

  Widget _mailResult(BuildContext context, Map<String, dynamic> message) {
    final id = message['id']?.toString() ?? '';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(DiyaSpacing.s3),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              message['subject']?.toString() ?? '(no subject)',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: DiyaSpacing.s1),
            Text(
              '${message['from'] ?? ''} · ${message['date'] ?? ''}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: DiyaSpacing.s1),
            Text(
              message['snippet']?.toString() ?? '',
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
            ),
            const SizedBox(height: DiyaSpacing.s2),
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton.icon(
                onPressed: id.isEmpty || _explaining.contains(id)
                    ? null
                    : () => _explainMessage(id),
                icon: const Icon(Icons.auto_awesome_rounded),
                label: Text(
                  _explaining.contains(id) ? 'Explaining…' : 'Explain briefly',
                ),
              ),
            ),
            if (_explanations[id] != null) ...[
              const SizedBox(height: DiyaSpacing.s1),
              Text(
                _explanations[id]!,
                style: Theme.of(context).textTheme.bodyMedium,
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _calendarEvent(BuildContext context, Map<String, dynamic> event) =>
      Card(
        child: ListTile(
          leading: const Icon(Icons.event_outlined),
          title: Text(event['title']?.toString() ?? '(untitled event)'),
          subtitle: Text(
            [
              _eventTime(event['start']?.toString()),
              if ((event['location']?.toString() ?? '').isNotEmpty)
                event['location'].toString(),
            ].join(' · '),
          ),
        ),
      );
}
