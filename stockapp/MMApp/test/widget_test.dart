import "package:flutter_test/flutter_test.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";
import "package:mm_app/app.dart";
import "package:shared_preferences/shared_preferences.dart";

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets("空监测列表显示入口", (tester) async {
    SharedPreferences.setMockInitialValues({});
    await tester.pumpWidget(const ProviderScope(child: MmApp()));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.text("析绩"), findsOneWidget);
    expect(find.text("先加入要跟踪的公司"), findsOneWidget);
  });
}
