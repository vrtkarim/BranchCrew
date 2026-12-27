public final class HeldOutTest {
    public static void main(String[] args) {
        ShippingQuoteTest.check(0, 1, 499);
        ShippingQuoteTest.check(4999, 5000, 499);
        ShippingQuoteTest.check(5000, 5000, 0);
        ShippingQuoteTest.check(5000, 5001, 299);
        ShippingQuoteTest.check(15000, 5000, 0);
        rejects(-1, 500);
        rejects(2500, 0);
    }

    private static void rejects(int subtotal, int weight) {
        try {
            ShippingQuote.feeCents(subtotal, weight);
        } catch (IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError("Accepted invalid subtotal or weight");
    }
}
