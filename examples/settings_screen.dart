import 'package:flutter/material.dart';

// شاشة إعدادات الحساب - مثال لمسح النصوص من الكود المصدري
class SettingsScreen extends StatelessWidget {
  final String userName;
  final int unreadCount;

  const SettingsScreen({
    super.key,
    required this.userName,
    required this.unreadCount,
  });

  @override
  Widget build(BuildContext context) {
    debugPrint('Rendering SettingsScreen for $userName');
    return Scaffold(
      appBar: AppBar(
        title: const Text('إعدادات الحساب'),
      ),
      body: Column(
        children: [
          Text('مرحباً $userName، لديك ${unreadCount} تنبيهات'),
          const TextField(
            decoration: InputDecoration(
              labelText: 'اسم العرض',
              hintText: 'أدخل اسمك',
            ),
          ),
          Tooltip(
            message: 'حِفْظ التغييرات',
            child: ElevatedButton(
              onPressed: () {},
              child: const Text('حِفْظ'),
            ),
          ),
        ],
      ),
    );
  }
}
