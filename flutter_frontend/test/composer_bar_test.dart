import 'package:diya_frontend/src/theme/diya_tokens.dart';
import 'package:diya_frontend/src/widgets/composer_bar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(
  Size size, {
  bool savage = false,
  bool hacking = false,
  ValueChanged<bool>? onSavage,
  ValueChanged<bool>? onHacking,
}) {
  return MaterialApp(
    home: Scaffold(
      body: DiyaTokens(
        brightness: Brightness.dark,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1000),
            child: ComposerBar(
              controller: TextEditingController(),
              focusNode: FocusNode(),
              busy: false,
              recording: false,
              recordingSeconds: 0,
              deepThink: false,
              deepThinkAvailable: true,
              savage: savage,
              hacking: hacking,
              sttReady: true,
              ttsReady: true,
              voiceConversation: false,
              voiceLanguage: 'auto',
              supportedVoiceLanguages: const ['en'],
              voiceAutoDetect: true,
              defaultVoiceLanguage: 'en',
              onSend: () {},
              onStop: () {},
              onAttach: () {},
              onMicPressed: (_) async => null,
              onVoiceConversationChanged: (_) {},
              onVoiceLanguageChanged: (_) {},
              onDeepThinkChanged: (_) {},
              onSavageChanged: onSavage ?? (_) {},
              onHackingChanged: onHacking ?? (_) {},
            ),
          ),
        ),
      ),
    ),
  );
}

void _size(WidgetTester tester, Size size) {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  testWidgets('both mode switches stay visible without clipping', (
    tester,
  ) async {
    for (final size in [
      const Size(1280, 800),
      const Size(600, 800),
      const Size(560, 800),
      const Size(460, 800),
      const Size(430, 800),
    ]) {
      _size(tester, size);
      await tester.pumpWidget(_host(size));
      await tester.pump();
      final showLabels = size.width >= 552;
      expect(
        find.text('Savage'),
        showLabels ? findsOneWidget : findsNothing,
      );
      expect(
        find.text('Hacking'),
        showLabels ? findsOneWidget : findsNothing,
      );
      expect(
        find.text('Think'),
        size.width >= 1280 ? findsOneWidget : findsNothing,
      );
      expect(find.byIcon(Icons.local_fire_department_rounded), findsOneWidget);
      expect(find.byIcon(Icons.bug_report_rounded), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    }
  });

  testWidgets('tapping the mode switches reports the flipped value', (
    tester,
  ) async {
    _size(tester, const Size(1280, 800));
    final savageCalls = <bool>[];
    final hackingCalls = <bool>[];
    await tester.pumpWidget(
      _host(
        const Size(1280, 800),
        onSavage: savageCalls.add,
        onHacking: hackingCalls.add,
      ),
    );
    await tester.pump();

    await tester.tap(find.byIcon(Icons.local_fire_department_rounded));
    await tester.tap(find.byIcon(Icons.bug_report_rounded));
    await tester.pump();

    expect(savageCalls, [true]);
    expect(hackingCalls, [true]);

    await tester.pumpWidget(
      _host(
        const Size(1280, 800),
        savage: true,
        hacking: true,
        onSavage: savageCalls.add,
        onHacking: hackingCalls.add,
      ),
    );
    await tester.pump();
    await tester.tap(find.byIcon(Icons.local_fire_department_rounded));
    await tester.tap(find.byIcon(Icons.bug_report_rounded));
    await tester.pump();

    expect(savageCalls, [true, false]);
    expect(hackingCalls, [true, false]);
  });
}
