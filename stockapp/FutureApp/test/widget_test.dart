import "package:flutter_test/flutter_test.dart";
import "package:future_app/analysis/framework.dart";

void main() {
  test("免责声明固定出现在框架文案里", () {
    expect(disclaimer, contains("不构成投资建议"));
    expect(passIsNotBuy, contains("不代表值得买入"));
  });
}
