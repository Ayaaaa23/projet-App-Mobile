import 'package:flutter_test/flutter_test.dart';

import 'package:admuse/main.dart';

void main() {
  testWidgets('shows the login form and validates required fields', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const MyApp());

    expect(find.text('Connexion'), findsOneWidget);
    expect(find.text('Adresse e-mail'), findsOneWidget);

    await tester.ensureVisible(find.text('Se connecter'));
    await tester.tap(find.text('Se connecter'));
    await tester.pumpAndSettle();

    expect(find.text('Veuillez entrer votre e-mail.'), findsOneWidget);
    expect(find.text('Veuillez entrer votre mot de passe.'), findsOneWidget);
  });
}
