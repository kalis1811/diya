import 'dart:ui';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'error_note.dart';
import 'sanctuary_backdrop.dart';

/// First screen: point the app at a local Diya server and sign in. A frosted
/// card sits over an ambient glow, matching the workspace's calm dark surface.
class ConnectScreen extends StatefulWidget {
  const ConnectScreen({
    required this.connecting,
    required this.error,
    required this.onConnect,
    super.key,
  });

  final bool connecting;
  final String? error;
  final void Function(String baseUrl, String username, String password)
  onConnect;

  @override
  State<ConnectScreen> createState() => _ConnectScreenState();
}

class _ConnectScreenState extends State<ConnectScreen> {
  final _url = TextEditingController();
  final _user = TextEditingController();
  final _password = TextEditingController();
  bool _obscure = true;

  @override
  void initState() {
    super.initState();
    _url.text = _defaultUrl();
    _user.text = 'admin';
  }

  @override
  void dispose() {
    _url.dispose();
    _user.dispose();
    _password.dispose();
    super.dispose();
  }

  String _defaultUrl() {
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8400';
    }
    return 'http://127.0.0.1:8400';
  }

  void _submit() => widget.onConnect(_url.text, _user.text, _password.text);

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Scaffold(
      body: Stack(
        children: [
          const Positioned.fill(child: SanctuaryBackdrop()),
          SafeArea(
            child: LayoutBuilder(
              builder: (context, constraints) {
                final compact = constraints.maxWidth < 700;
                return Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s5,
                        DiyaSpacing.s4,
                        DiyaSpacing.s5,
                        0,
                      ),
                      child: Row(
                        children: [
                          StatusDot(color: c.teal, size: 5),
                          const SizedBox(width: 8),
                          MonoLabel('Local workspace // sign in'),
                          const Spacer(),
                          if (!compact) ...[
                            MonoLabel('Private by design', color: c.muted),
                            const SizedBox(width: 6),
                            Icon(
                              Icons.shield_outlined,
                              size: 14,
                              color: c.muted,
                            ),
                          ],
                        ],
                      ),
                    ),
                    Expanded(
                      child: Center(
                        child: SingleChildScrollView(
                          padding: EdgeInsets.symmetric(
                            horizontal: DiyaSpacing.s5,
                            vertical: DiyaSpacing.s5,
                          ),
                          child: _GlassCard(child: _form(context)),
                        ),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.only(bottom: DiyaSpacing.s4),
                      child: MonoLabel(
                        'Nothing leaves this machine unless you ask for the web',
                        color: c.faint,
                        size: 9.5,
                        letterSpacing: .8,
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  Widget _form(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(child: LampOrb(size: 96, active: widget.connecting)),
        const SizedBox(height: DiyaSpacing.s4),
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.baseline,
          textBaseline: TextBaseline.alphabetic,
          children: [
            Text('Diya', style: Theme.of(context).textTheme.displaySmall),
            const SizedBox(width: DiyaSpacing.s2),
            MonoLabel(DiyaType.version, color: c.faint, size: 10),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s2),
        Text(
          'Your assistant, running on this computer.',
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: DiyaSpacing.s3),
        Center(
          child: DiyaPill(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            background: Colors.transparent,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.shield_outlined, color: c.teal, size: 14),
                const SizedBox(width: 7),
                Flexible(
                  child: MonoLabel(
                    'Local model · saved data first',
                    color: c.teal,
                    size: 10,
                    letterSpacing: .6,
                    uppercase: false,
                    maxLines: 1,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: DiyaSpacing.s5),
        TextField(
          controller: _url,
          enabled: !widget.connecting,
          decoration: const InputDecoration(
            labelText: 'Server address',
            hintText: 'http://127.0.0.1:8400',
          ),
        ),
        const SizedBox(height: DiyaSpacing.s3),
        TextField(
          controller: _user,
          enabled: !widget.connecting,
          decoration: const InputDecoration(labelText: 'Username'),
        ),
        const SizedBox(height: DiyaSpacing.s3),
        TextField(
          controller: _password,
          enabled: !widget.connecting,
          obscureText: _obscure,
          onSubmitted: (_) => _submit(),
          decoration: InputDecoration(
            labelText: 'Password',
            suffixIcon: IconButton(
              tooltip: _obscure ? 'Show password' : 'Hide password',
              onPressed: () => setState(() => _obscure = !_obscure),
              icon: Icon(
                _obscure
                    ? Icons.visibility_outlined
                    : Icons.visibility_off_outlined,
                size: 18,
              ),
            ),
          ),
        ),
        if (widget.error != null) ...[
          const SizedBox(height: DiyaSpacing.s4),
          ErrorNote(message: widget.error!),
        ],
        const SizedBox(height: DiyaSpacing.s5),
        FilledButton(
          onPressed: widget.connecting ? null : _submit,
          child: widget.connecting
              ? const SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Text('Connect'),
        ),
        if (widget.connecting) ...[
          const SizedBox(height: DiyaSpacing.s4),
          ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: const LinearProgressIndicator(minHeight: 3),
          ),
          const SizedBox(height: DiyaSpacing.s2),
          Center(
            child: MonoLabel(
              'Connecting to your local server',
              color: c.muted,
              size: 10,
              uppercase: false,
            ),
          ),
        ],
        const SizedBox(height: DiyaSpacing.s4),
        Center(
          child: MonoLabel(
            'Credentials stay in memory for this session',
            size: 9.5,
            letterSpacing: .5,
            uppercase: false,
          ),
        ),
      ],
    );
  }
}

class _GlassCard extends StatelessWidget {
  const _GlassCard({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 440),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(DiyaSpacing.rXl),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 22, sigmaY: 22),
          child: Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(28, 28, 28, 24),
            decoration: BoxDecoration(
              color: c.surface.withValues(alpha: .74),
              borderRadius: BorderRadius.circular(DiyaSpacing.rXl),
              border: Border.all(color: c.hairlineStrong),
              boxShadow: [
                BoxShadow(
                  color: c.shadow.withValues(alpha: .32),
                  blurRadius: 60,
                  offset: const Offset(0, 26),
                ),
              ],
            ),
            child: child,
          ),
        ),
      ),
    );
  }
}
