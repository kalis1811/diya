import 'package:diya_frontend/src/state/chat_controller.dart';
import 'package:diya_frontend/src/theme/diya_theme.dart';
import 'package:diya_frontend/src/theme/diya_tokens.dart';
import 'package:diya_frontend/src/widgets/boot_screen.dart';
import 'package:diya_frontend/src/widgets/chat_header.dart';
import 'package:diya_frontend/src/widgets/connect_screen.dart';
import 'package:diya_frontend/src/widgets/message_bubble.dart';
import 'package:diya_frontend/src/widgets/thinking_indicator.dart';
import 'package:diya_frontend/src/widgets/welcome_view.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(Widget child, {Brightness brightness = Brightness.dark}) {
  return DiyaTokens(
    brightness: brightness,
    child: MaterialApp(
      theme: buildDiyaTheme(brightness),
      home: Scaffold(body: child),
    ),
  );
}

void _size(WidgetTester tester, Size size) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets('connect screen lays out on desktop and compact widths', (
    tester,
  ) async {
    for (final size in [const Size(1280, 800), const Size(460, 820)]) {
      _size(tester, size);
      await tester.pumpWidget(
        _host(
          ConnectScreen(
            connecting: false,
            error: null,
            onConnect: (_, _, _) {},
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Connect'), findsOneWidget);
      expect(find.text('Diya'), findsOneWidget);
    }
  });

  testWidgets('connect screen shows the connecting state', (tester) async {
    _size(tester, const Size(1280, 800));
    await tester.pumpWidget(
      _host(
        ConnectScreen(connecting: true, error: null, onConnect: (_, _, _) {}),
      ),
    );
    await tester.pump();
    expect(find.text('Connecting to your local server'), findsOneWidget);
  });

  testWidgets('boot screen opens the workspace without backend detail', (
    tester,
  ) async {
    for (final size in [const Size(1280, 800), const Size(460, 820)]) {
      _size(tester, size);
      await tester.pumpWidget(_host(const BootScreen()));
      await tester.pump(const Duration(milliseconds: 120));
      expect(find.text('Diya'), findsOneWidget);
      expect(
        find.text('Sanctuary of Thought · Local Intelligence Workspace'),
        findsOneWidget,
      );
      expect(find.text('Opening your workspace'), findsOneWidget);
      expect(find.textContaining('Ollama'), findsNothing);
      expect(find.textContaining('Vector'), findsNothing);
      expect(find.textContaining('embeddings'), findsNothing);
      expect(find.textContaining('%'), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('header shows the full model name at desktop width', (
    tester,
  ) async {
    _size(tester, const Size(1000, 400));
    await tester.pumpWidget(
      _host(
        SizedBox(
          width: 1000,
          height: 64,
          child: ChatHeader(
            model: 'qwen2.5:3b',
            provider: 'ollama',
            mongoReady: true,
            ttsReady: true,
            sttReady: true,
            thinkMode: false,
            thinkModeAvailable: true,
            onThinkModeChanged: (_) {},
            themeModeIcon: Icons.light_mode_outlined,
            onToggleTheme: () {},
            onShowAdmin: () {},
            onShowConnections: () {},
            onVoice: () {},
            onRefresh: () {},
          ),
        ),
      ),
    );
    await tester.pump();
    final model = tester.renderObject<RenderParagraph>(find.text('qwen2.5'));
    expect(model.didExceedMaxLines, isFalse);
    expect(tester.takeException(), isNull);
  });

  testWidgets('welcome hero lays out wide and compact', (tester) async {
    for (final size in [const Size(1280, 800), const Size(460, 820)]) {
      _size(tester, size);
      await tester.pumpWidget(
        _host(
          WelcomeView(
            onPrompt: (_) {},
            voiceReady: true,
            indexedChunks: 42,
            onAttach: () {},
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Where would you like to begin?'), findsOneWidget);
      expect(find.textContaining('42 indexed chunks'), findsOneWidget);
    }
  });

  testWidgets('user and assistant message cards render', (tester) async {
    _size(tester, const Size(1280, 900));
    await tester.pumpWidget(
      _host(
        SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            children: [
              MessageBubble(
                message: ChatMessage(
                  role: 'user',
                  content: 'Summarize my notes',
                ),
                speakId: 'm0',
              ),
              MessageBubble(
                message: ChatMessage(
                  role: 'assistant',
                  content:
                      '## Key points\n\n- First item\n- Second item\n\n'
                      '```dart\nfinal answer = 42;\n```',
                  sources: [
                    {
                      'file': 'notes.pdf',
                      'snippet': 'A short excerpt.',
                      'score': .82,
                    },
                  ],
                  timing: {'generate_ms': 2400, 'tokens': 180},
                ),
                speakId: 'm1',
                modelLabel: 'qwen2.5:3b',
                ttsReady: true,
                onSpeak: () {},
                onHelpful: () {},
                onImprove: () {},
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('YOU'), findsOneWidget);
    expect(find.text('REFERENCED CONTEXT'), findsOneWidget);
    expect(find.text('Read aloud'), findsOneWidget);
    expect(find.text('2.4s · 180 tokens'), findsOneWidget);
  });

  testWidgets('activity pipeline tracks real statuses and marks skips', (
    tester,
  ) async {
    _size(tester, const Size(1280, 900));
    await tester.pumpWidget(
      _host(const ThinkingIndicator(status: 'Understanding your question')),
    );
    await tester.pump(const Duration(milliseconds: 100));

    await tester.pumpWidget(
      _host(const ThinkingIndicator(status: 'Checking your saved knowledge')),
    );
    await tester.pump(const Duration(milliseconds: 100));

    await tester.pumpWidget(
      _host(const ThinkingIndicator(status: 'Preparing a clear answer')),
    );
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Preparing a clear answer'), findsOneWidget);
    expect(find.text('Skipped'), findsOneWidget);
    expect(find.text('Done'), findsNWidgets(2));
  });

  testWidgets('activity pipeline stacks on compact widths', (tester) async {
    _size(tester, const Size(420, 800));
    await tester.pumpWidget(
      _host(const ThinkingIndicator(status: 'Searching reliable web sources')),
    );
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Web research'), findsOneWidget);
    expect(find.text('Searching reliable web sources'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
