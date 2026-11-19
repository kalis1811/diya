import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'src/state/chat_controller.dart';
import 'src/state/voice_controller.dart';
import 'src/theme/diya_theme.dart';
import 'src/theme/diya_tokens.dart';
import 'src/widgets/admin_dialog.dart';
import 'src/widgets/app_shell.dart';
import 'src/widgets/boot_screen.dart';
import 'src/widgets/connect_screen.dart';
import 'src/widgets/memory_sheet.dart';
import 'src/widgets/knowledge_sheet.dart';
import 'src/widgets/reminder_sheet.dart';
import 'src/widgets/integrations_sheet.dart';
import 'src/notifications/reminder_notifications.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const DiyaApp());
}

class DiyaApp extends StatefulWidget {
  const DiyaApp({super.key});

  @override
  State<DiyaApp> createState() => _DiyaAppState();
}

class _DiyaAppState extends State<DiyaApp> {
  bool _dark = true;
  bool _booted = false;

  @override
  void initState() {
    super.initState();
    _prepare();
  }

  Future<void> _prepare() async {
    final minimum = Future<void>.delayed(const Duration(milliseconds: 1000));
    try {
      await ReminderNotifications.instance.initialize();
    } catch (error, stack) {
      FlutterError.reportError(
        FlutterErrorDetails(
          exception: error,
          stack: stack,
          library: 'diya',
          context: ErrorDescription('preparing reminder notifications'),
        ),
      );
    }
    await minimum;
    if (mounted) setState(() => _booted = true);
  }

  void _toggleTheme() => setState(() => _dark = !_dark);

  IconData get _themeIcon =>
      _dark ? Icons.light_mode_outlined : Icons.dark_mode_outlined;

  @override
  Widget build(BuildContext context) {
    final mode = _dark ? Brightness.dark : Brightness.light;
    return DiyaTokens(
      brightness: mode,
      child: MaterialApp(
        title: 'Diya',
        debugShowCheckedModeBanner: false,
        builder: (context, child) => DefaultTextStyle.merge(
          style: const TextStyle(decoration: TextDecoration.none),
          child: child ?? const SizedBox.shrink(),
        ),
        theme: buildDiyaTheme(Brightness.light),
        darkTheme: buildDiyaTheme(Brightness.dark),
        themeMode: _dark ? ThemeMode.dark : ThemeMode.light,
        home: _booted
            ? DiyaHome(themeModeIcon: _themeIcon, onToggleTheme: _toggleTheme)
            : const BootScreen(),
      ),
    );
  }
}

/// Root switch: connect screen until a server session exists, then the
/// chat shell.
class DiyaHome extends StatefulWidget {
  const DiyaHome({
    required this.themeModeIcon,
    required this.onToggleTheme,
    super.key,
  });

  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;

  @override
  State<DiyaHome> createState() => _DiyaHomeState();
}

class _DiyaHomeState extends State<DiyaHome> {
  late final ChatController _chat = ChatController();
  late final VoiceController _voice = VoiceController(
    () => _chat.api,
    onLiveEvent: _chat.handleVoiceEvent,
  );
  Timer? _reminderSyncTimer;
  Timer? _chatSyncDebounce;
  StreamSubscription<Uint8List>? _voiceAudioSub;
  bool _syncingReminders = false;

  @override
  void initState() {
    super.initState();
    _voiceAudioSub = _chat.voiceAudio.listen(_voice.enqueueSegment);
    _chat.addListener(_scheduleReminderSync);
    _scheduleReminderSync();
    _reminderSyncTimer = Timer.periodic(
      const Duration(seconds: 30),
      (_) => _syncReminders(),
    );
  }

  @override
  void dispose() {
    _reminderSyncTimer?.cancel();
    _chatSyncDebounce?.cancel();
    _chat.removeListener(_scheduleReminderSync);
    _voiceAudioSub?.cancel();
    _voice.dispose();
    _chat.dispose();
    super.dispose();
  }

  Future<void> _syncReminders() async {
    final api = _chat.api;
    if (api == null || _syncingReminders) return;
    _syncingReminders = true;
    try {
      final response = await api.get('/tasks');
      final tasks = (response['tasks'] as List? ?? [])
          .whereType<Map>()
          .map((task) => Map<String, dynamic>.from(task))
          .toList();
      await ReminderNotifications.instance.synchronize(tasks);
    } catch (_) {
      // Reminder polling must not interrupt chat if the API is unavailable.
    } finally {
      _syncingReminders = false;
    }
  }

  void _scheduleReminderSync() {
    if (_chatSyncDebounce?.isActive == true) return;
    _chatSyncDebounce = Timer(
      const Duration(milliseconds: 350),
      _syncReminders,
    );
  }

  Future<void> _showMemories() async {
    final api = _chat.api;
    if (api == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => MemorySheet(api: api),
    );
  }

  Future<void> _showAdmin() async {
    final api = _chat.api;
    if (api == null) return;
    await showDialog<void>(
      context: context,
      builder: (context) => AdminDialog(api: api),
    );
  }

  Future<void> _showKnowledge() async {
    final api = _chat.api;
    if (api == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) =>
          KnowledgeSheet(api: api, onChanged: () => _chat.refreshHealth()),
    );
  }

  Future<void> _showReminders() async {
    final api = _chat.api;
    if (api == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => ReminderSheet(api: api),
    );
  }

  Future<void> _showConnections() async {
    final api = _chat.api;
    if (api == null) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => IntegrationsSheet(api: api),
    );
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _chat,
    builder: (context, child) {
      if (!_chat.connected) {
        return ConnectScreen(
          connecting: _chat.connecting,
          error: _chat.error,
          onConnect: _chat.connect,
        );
      }
      return AppShell(
        chat: _chat,
        voice: _voice,
        themeModeIcon: widget.themeModeIcon,
        onToggleTheme: widget.onToggleTheme,
        onShowMemories: _showMemories,
        onShowKnowledge: _showKnowledge,
        onShowReminders: _showReminders,
        onShowConnections: _showConnections,
        onShowAdmin: _showAdmin,
      );
    },
  );
}
