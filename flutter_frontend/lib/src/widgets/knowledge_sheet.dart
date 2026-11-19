import 'package:flutter/material.dart';

import '../../api_client.dart';
import 'diya_primitives.dart';
import 'knowledge_page.dart';
import 'sheet_scaffold.dart';

/// Mobile presentation of the knowledge base; shares its body with the
/// full-page desktop surface.
class KnowledgeSheet extends StatelessWidget {
  const KnowledgeSheet({required this.api, required this.onChanged, super.key});

  final DiyaApiClient api;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    return DraggableScrollableSheet(
      initialChildSize: .92,
      minChildSize: .6,
      maxChildSize: .97,
      expand: false,
      builder: (context, scrollController) => SheetScaffold(
        title: 'Saved knowledge',
        subtitle: 'Your indexed files, ready to search in future chats.',
        actions: [
          SoftIconButton(
            icon: Icons.close_rounded,
            tooltip: 'Close knowledge base',
            onPressed: () => Navigator.pop(context),
            diameter: 38,
          ),
        ],
        child: KnowledgeBrowser(
          api: api,
          onChanged: onChanged,
          showHeader: false,
          scrollController: scrollController,
        ),
      ),
    );
  }
}
